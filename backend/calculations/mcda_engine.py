from __future__ import annotations

from datetime import datetime, timezone
from decimal import Context, Decimal, ROUND_HALF_EVEN
from typing import Callable, Protocol
from uuid import UUID, uuid4

from backend.domain.common import UTCDateTime, UUIDValue
from backend.domain.mcda import (
    ApprovedMCDACriterion,
    ApprovedMCDA,
    ApprovedMCDAStatus,
    ApprovedNormalizationMethod,
    AlternativeScoreStatus,
    MCDABlockingReason,
    MCDABlockingReasonCode,
    MCDAAlternativeRankingItem,
    MCDACalculationMethod,
    MCDACriterionDirection,
    MCDAItemStatus,
    MCDARankingStatus,
    MCDAResult,
    MCDAResultStatus,
    MCDATieHandling,
)


DECIMAL_PRECISION = 28
ROUNDING_MODE = ROUND_HALF_EVEN
CALCULATION_VERSION = "weighted-sum-fixed-scale-v1"
ENGINE_VERSION = "deterministic-mcda-engine-v1"
VALID_SCALE_VALIDITY_STATUS = "Valid"


class MCDAEngineError(Exception):
    """Base exception for deterministic MCDA engine failures."""


class ApprovedMCDASnapshotNotFound(MCDAEngineError):
    pass


class ApprovedMCDAStatusError(MCDAEngineError):
    pass


class UnsupportedCalculationMethodError(MCDAEngineError):
    pass


class UnsupportedNormalizationMethodError(MCDAEngineError):
    pass


class InvalidApprovedMCDASnapshot(MCDAEngineError):
    pass


class ApprovedMCDAResolver(Protocol):
    def get(self, approved_mcda_id: UUIDValue) -> ApprovedMCDA | None:
        """Resolve exactly one immutable approved snapshot by identifier."""


class InMemoryApprovedMCDAResolver:
    """Simple test/prototype resolver; no persistence is involved."""

    def __init__(self, snapshots: dict[UUID, ApprovedMCDA] | None = None) -> None:
        self._snapshots = dict(snapshots or {})

    def get(self, approved_mcda_id: UUIDValue) -> ApprovedMCDA | None:
        if not isinstance(approved_mcda_id, UUID):
            return None
        return self._snapshots.get(approved_mcda_id)

    def add(self, snapshot: ApprovedMCDA) -> None:
        self._snapshots[snapshot.id] = snapshot


def create_decimal_context() -> Context:
    """Create an isolated context for one engine calculation policy."""
    return Context(prec=DECIMAL_PRECISION, rounding=ROUNDING_MODE)


def normalize_fixed_scale(
    score: Decimal,
    criterion: ApprovedMCDACriterion,
    decimal_context: Context | None = None,
) -> Decimal:
    """Normalize with the explicitly configured Decimal context."""
    minimum = criterion.fixed_minimum
    maximum = criterion.fixed_maximum

    if maximum <= minimum:
        raise InvalidApprovedMCDASnapshot("approved criterion fixed scale is invalid")

    if decimal_context is None:
        decimal_context = create_decimal_context()
    scale = decimal_context.subtract(maximum, minimum)
    if criterion.direction == MCDACriterionDirection.MAXIMIZE:
        numerator = decimal_context.subtract(score, minimum)
    elif criterion.direction == MCDACriterionDirection.MINIMIZE:
        numerator = decimal_context.subtract(maximum, score)
    else:
        raise InvalidApprovedMCDASnapshot("approved criterion direction is unsupported")

    normalized = decimal_context.divide(numerator, scale)
    if normalized < Decimal("0") or normalized > Decimal("1"):
        raise InvalidApprovedMCDASnapshot("normalized score is outside 0 to 1")
    return normalized


class DeterministicMCDAEngine:
    def __init__(
        self,
        resolver: ApprovedMCDAResolver,
        *,
        id_factory: Callable[[], UUID] = uuid4,
        timestamp_factory: Callable[[], datetime] | None = None,
    ) -> None:
        self._resolver = resolver
        self._id_factory = id_factory
        self._timestamp_factory = timestamp_factory or (
            lambda: datetime.now(timezone.utc)
        )

    def calculate(self, approved_mcda_id: UUIDValue) -> MCDAResult:
        if not isinstance(approved_mcda_id, UUID):
            raise TypeError("approved_mcda_id must be a UUID")

        snapshot = self._resolver.get(approved_mcda_id)
        if snapshot is None:
            raise ApprovedMCDASnapshotNotFound(
                f"approved MCDA snapshot not found: {approved_mcda_id}"
            )
        if snapshot.id != approved_mcda_id:
            raise InvalidApprovedMCDASnapshot(
                "resolver returned a snapshot whose id does not match approved_mcda_id"
            )
        if snapshot.status != ApprovedMCDAStatus.APPROVED:
            raise ApprovedMCDAStatusError(
                f"approved MCDA snapshot is not Approved: {snapshot.status.value}"
            )
        if snapshot.calculation_method != MCDACalculationMethod.WEIGHTED_SUM:
            raise UnsupportedCalculationMethodError(
                "only the WeightedSum calculation method is supported"
            )
        if snapshot.normalization_method != ApprovedNormalizationMethod.FIXED_SCALE_0_TO_1:
            raise UnsupportedNormalizationMethodError(
                "only ApprovedFixedScale0To1 normalization is supported"
            )

        decimal_context = create_decimal_context()
        self._validate_snapshot_snapshot(snapshot, decimal_context)

        score_by_key: dict[tuple[UUID, str], object] = {}
        for score in snapshot.alternative_scores:
            if isinstance(score, dict):
                score_alternative_id = score.get("alternative_id")
                score_criterion_key = score.get("criterion_key")
            else:
                score_alternative_id = score.alternative_id
                score_criterion_key = score.criterion_key
            if isinstance(score_alternative_id, UUID) and isinstance(score_criterion_key, str):
                score_by_key[(score_alternative_id, score_criterion_key)] = score

        ranked: list[tuple[UUID, Decimal]] = []
        blocked_items: list[MCDAAlternativeRankingItem] = []

        for alternative_id in sorted(snapshot.alternative_ids, key=lambda value: str(value)):
            reasons: tuple[MCDABlockingReason, ...] = ()
            normalized_weighted_parts: list[Decimal] = []

            for criterion in sorted(
                snapshot.criteria,
                key=lambda value: value.criterion_key,
            ):
                criterion_reasons: list[MCDABlockingReason] = []

                if criterion.scale_validity_status != VALID_SCALE_VALIDITY_STATUS:
                    criterion_reasons.append(
                        MCDABlockingReason(
                            alternative_id=alternative_id,
                            criterion_key=criterion.criterion_key,
                            reason_code=MCDABlockingReasonCode.INVALID_SCALE_VALIDITY_STATUS,
                            explanation="The approved criterion scale validity status is not Valid.",
                        )
                    )

                if criterion.fixed_maximum <= criterion.fixed_minimum:
                    criterion_reasons.append(
                        MCDABlockingReason(
                            alternative_id=alternative_id,
                            criterion_key=criterion.criterion_key,
                            reason_code=MCDABlockingReasonCode.INVALID_FIXED_SCALE,
                            explanation="The approved fixed scale must have maximum greater than minimum.",
                        )
                    )

                if criterion.direction not in (
                    MCDACriterionDirection.MAXIMIZE,
                    MCDACriterionDirection.MINIMIZE,
                ):
                    criterion_reasons.append(
                        MCDABlockingReason(
                            alternative_id=alternative_id,
                            criterion_key=criterion.criterion_key,
                            reason_code=MCDABlockingReasonCode.UNSUPPORTED_DIRECTION,
                            explanation="The approved criterion direction is unsupported.",
                        )
                    )

                score = score_by_key.get((alternative_id, criterion.criterion_key))
                if score is None:
                    criterion_reasons.append(
                        MCDABlockingReason(
                            alternative_id=alternative_id,
                            criterion_key=criterion.criterion_key,
                            reason_code=MCDABlockingReasonCode.MISSING_SCORE_RECORD,
                            explanation="No approved score record exists for this alternative and criterion.",
                        )
                    )
                else:
                    if isinstance(score, dict):
                        score_status_value = score.get("score_status")
                        approved_score_value = score.get("approved_score")
                        try:
                            score_status = AlternativeScoreStatus(score_status_value)
                        except (TypeError, ValueError):
                            score_status = None
                        if isinstance(approved_score_value, Decimal):
                            approved_score = approved_score_value
                        elif isinstance(approved_score_value, str):
                            approved_score = Decimal(approved_score_value)
                        else:
                            approved_score = None
                    else:
                        score_status = score.score_status
                        approved_score = score.approved_score

                    if score_status == AlternativeScoreStatus.MISSING:
                        criterion_reasons.append(
                            MCDABlockingReason(
                                alternative_id=alternative_id,
                                criterion_key=criterion.criterion_key,
                                reason_code=MCDABlockingReasonCode.MISSING_SCORE,
                                explanation="The approved score is explicitly Missing.",
                            )
                        )
                    elif score_status == AlternativeScoreStatus.PROVIDED:
                        if approved_score is not None:
                            if approved_score < criterion.fixed_minimum or approved_score > criterion.fixed_maximum:
                                criterion_reasons.append(
                                    MCDABlockingReason(
                                        alternative_id=alternative_id,
                                        criterion_key=criterion.criterion_key,
                                        reason_code=MCDABlockingReasonCode.SCORE_OUT_OF_FIXED_SCALE,
                                        explanation="The approved score is outside the criterion fixed scale.",
                                    )
                                )
                    else:
                        raise InvalidApprovedMCDASnapshot("approved score status is unsupported")

                if criterion_reasons:
                    reasons = reasons + tuple(criterion_reasons)
                else:
                    if approved_score is None:
                        raise InvalidApprovedMCDASnapshot("provided approved score is missing")
                    normalized = normalize_fixed_scale(approved_score, criterion, decimal_context)
                    normalized_weighted_parts.append(
                        decimal_context.multiply(normalized, criterion.weight)
                    )

            if reasons:
                blocked_items.append(
                    MCDAAlternativeRankingItem(
                        alternative_id=alternative_id,
                        weighted_score=None,
                        rank=None,
                        status=MCDAItemStatus.BLOCKED_OR_INVALID,
                        blocking_reasons=reasons,
                        tie_handling=MCDATieHandling.COMPETITION,
                    )
                )
            else:
                weighted_score = Decimal("0")
                for weighted_part in normalized_weighted_parts:
                    weighted_score = decimal_context.add(
                        weighted_score,
                        weighted_part,
                    )
                ranked.append((alternative_id, weighted_score))

        ranked.sort(key=lambda item: str(item[0]))
        ranked.sort(key=lambda item: item[1], reverse=True)

        valid_items: list[MCDAAlternativeRankingItem] = []
        previous_score: Decimal | None = None
        previous_rank = 0
        for position, (alternative_id, weighted_score) in enumerate(ranked, start=1):
            if previous_score is None or weighted_score != previous_score:
                previous_rank = position
                previous_score = weighted_score

            valid_items.append(
                MCDAAlternativeRankingItem(
                    alternative_id=alternative_id,
                    weighted_score=weighted_score,
                    rank=previous_rank,
                    status=MCDAItemStatus.VALID,
                    blocking_reasons=(),
                    tie_handling=MCDATieHandling.COMPETITION,
                )
            )

        alternative_ranking = tuple(valid_items + blocked_items)
        if not blocked_items:
            ranking_status = MCDARankingStatus.COMPLETE
        elif ranked:
            ranking_status = MCDARankingStatus.PARTIAL
        else:
            ranking_status = MCDARankingStatus.NO_FORMAL_RANKING

        timestamp = self._timestamp_factory()
        if timestamp.tzinfo is None or timestamp.utcoffset() != timezone.utc.utcoffset(timestamp):
            raise ValueError("calculation timestamp must be timezone-aware UTC")

        return MCDAResult(
            id=self._id_factory(),
            approved_mcda_id=snapshot.id,
            engine_version=ENGINE_VERSION,
            calculation_method=MCDACalculationMethod.WEIGHTED_SUM,
            calculation_version=CALCULATION_VERSION,
            calculation_timestamp_utc=timestamp,
            input_hash=snapshot.input_hash,
            status=MCDAResultStatus.CALCULATED,
            ranking_status=ranking_status,
            alternative_ranking=alternative_ranking,
        )

    @staticmethod
    def _validate_snapshot_snapshot(snapshot: ApprovedMCDA, decimal_context: Context) -> None:
        weight_total = decimal_context.add(Decimal("0"), Decimal("0"))
        for criterion in snapshot.criteria:
            weight_total = decimal_context.add(weight_total, criterion.weight)
        if weight_total != Decimal("1.0"):
            raise InvalidApprovedMCDASnapshot(
                "approved criterion weights must sum to exactly 1.0"
            )

        criterion_keys: set[str] = set()
        for criterion in snapshot.criteria:
            if criterion.criterion_key in criterion_keys:
                raise InvalidApprovedMCDASnapshot(
                    "approved criterion keys must be unique"
                )
            criterion_keys.add(criterion.criterion_key)

        alternative_ids = set(snapshot.alternative_ids)
        if len(alternative_ids) != len(snapshot.alternative_ids):
            raise InvalidApprovedMCDASnapshot("approved alternative_ids must be unique")
        if not alternative_ids:
            raise InvalidApprovedMCDASnapshot("approved alternative_ids is required")

        score_keys: set[tuple[UUID, str]] = set()
        for score in snapshot.alternative_scores:
            if isinstance(score, dict):
                score_alternative_id = score.get("alternative_id")
                score_criterion_key = score.get("criterion_key")
            else:
                score_alternative_id = score.alternative_id
                score_criterion_key = score.criterion_key

            if score_alternative_id not in alternative_ids:
                raise InvalidApprovedMCDASnapshot(
                    "approved score alternative_id is outside alternative_ids"
                )
            if score_criterion_key not in criterion_keys:
                raise InvalidApprovedMCDASnapshot(
                    "approved score criterion_key is unknown"
                )
            key = (score_alternative_id, score_criterion_key)
            if key in score_keys:
                raise InvalidApprovedMCDASnapshot(
                    "duplicate approved alternative/criterion score key"
                )
            score_keys.add(key)
