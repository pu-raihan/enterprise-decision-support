from datetime import datetime, timezone
from decimal import Decimal, ROUND_HALF_EVEN, ROUND_UP, getcontext
from uuid import uuid4

import pytest
from pydantic_core import ValidationError as PydanticFrozenInstanceError

from backend.calculations.mcda_engine import (
    CALCULATION_VERSION,
    DECIMAL_PRECISION,
    ROUNDING_MODE,
    create_decimal_context,
    ApprovedMCDASnapshotNotFound,
    ApprovedMCDAStatusError,
    DeterministicMCDAEngine,
    InMemoryApprovedMCDAResolver,
    InvalidApprovedMCDASnapshot,
    UnsupportedCalculationMethodError,
    UnsupportedNormalizationMethodError,
    normalize_fixed_scale,
)
from backend.domain.mcda import (
    ApprovedAlternativeScore,
    ApprovedMCDACriterion,
    ApprovedMCDA,
    ApprovedMCDAStatus,
    ApprovedNormalizationMethod,
    AlternativeScoreStatus,
    MCDABlockingReasonCode,
    MCDACalculationMethod,
    MCDACriterionDirection,
    MCDAItemStatus,
    MCDARankingStatus,
)


APPROVED_HASH = "c" * 64


def snapshot_data() -> dict:
    alternative_one = uuid4()
    alternative_two = uuid4()
    return {
        "id": uuid4(),
        "decision_request_id": uuid4(),
        "source_proposal_id": uuid4(),
        "revision_id": None,
        "approval_record_id": uuid4(),
        "calculation_method": "WeightedSum",
        "normalization_method": "ApprovedFixedScale0To1",
        "approved_at_utc": "2026-12-06T10:00:00Z",
        "reviewer_id": "reviewer-001",
        "reviewer_role": "DecisionReviewer",
        "input_hash": APPROVED_HASH,
        "status": "Approved",
        "alternative_ids": (alternative_one, alternative_two),
        "criteria": (
            {
                "criterion_key": "benefit",
                "name": "Benefit",
                "description": "Approved benefit criterion",
                "direction": "Maximize",
                "weight": "0.5",
                "fixed_minimum": "0",
                "fixed_maximum": "100",
                "scale_validity_status": "Valid",
            },
            {
                "criterion_key": "cost",
                "name": "Cost",
                "description": "Approved cost criterion",
                "direction": "Minimize",
                "weight": "0.5",
                "fixed_minimum": "0",
                "fixed_maximum": "100",
                "scale_validity_status": "Valid",
            },
        ),
        "alternative_scores": (
            {
                "alternative_id": alternative_one,
                "criterion_key": "benefit",
                "approved_score": "75",
                "score_status": "Provided",
                "evidence_ids": (),
                "rationale": "Benefit score",
            },
            {
                "alternative_id": alternative_one,
                "criterion_key": "cost",
                "approved_score": "25",
                "score_status": "Provided",
                "evidence_ids": (),
                "rationale": "Cost score",
            },
            {
                "alternative_id": alternative_two,
                "criterion_key": "benefit",
                "approved_score": "75",
                "score_status": "Provided",
                "evidence_ids": (),
                "rationale": "Benefit score",
            },
            {
                "alternative_id": alternative_two,
                "criterion_key": "cost",
                "approved_score": "25",
                "score_status": "Provided",
                "evidence_ids": (),
                "rationale": "Cost score",
            },
        ),
    }


def approved_snapshot() -> ApprovedMCDA:
    return ApprovedMCDA.model_validate(snapshot_data())


def engine_for(snapshot: ApprovedMCDA, *, timestamp: datetime | None = None):
    resolver = InMemoryApprovedMCDAResolver()
    resolver.add(snapshot)
    fixed_timestamp = timestamp or datetime(2026, 12, 7, 12, 0, 0, tzinfo=timezone.utc)
    return DeterministicMCDAEngine(
        resolver,
        id_factory=lambda: uuid4(),
        timestamp_factory=lambda: fixed_timestamp,
    )


@pytest.fixture
def snapshot():
    return approved_snapshot()


def test_valid_approved_snapshot_calculates_complete_ranking(snapshot) -> None:
    result = engine_for(snapshot).calculate(snapshot.id)
    assert result.ranking_status == MCDARankingStatus.COMPLETE
    assert len(result.alternative_ranking) == 2
    assert all(item.status == MCDAItemStatus.VALID for item in result.alternative_ranking)
    assert result.input_hash == snapshot.input_hash


def test_snapshot_not_found() -> None:
    engine = DeterministicMCDAEngine(InMemoryApprovedMCDAResolver())
    with pytest.raises(ApprovedMCDASnapshotNotFound):
        engine.calculate(uuid4())


@pytest.mark.parametrize("status", ["Superseded", "Invalidated"])
def test_snapshot_status_must_be_approved(status: str) -> None:
    data = snapshot_data()
    data["status"] = status
    snapshot = ApprovedMCDA.model_validate(data)
    with pytest.raises(ApprovedMCDAStatusError):
        engine_for(snapshot).calculate(snapshot.id)


def test_rejects_unsupported_calculation_method() -> None:
    snapshot = ApprovedMCDA.model_construct(
        **{**snapshot_data(), "calculation_method": object()}
    )
    with pytest.raises(UnsupportedCalculationMethodError):
        engine_for(snapshot).calculate(snapshot.id)


def test_rejects_unsupported_normalization_method() -> None:
    snapshot = ApprovedMCDA.model_construct(
        **{**snapshot_data(), "normalization_method": object()}
    )
    with pytest.raises(UnsupportedNormalizationMethodError):
        engine_for(snapshot).calculate(snapshot.id)


def test_maximize_normalization() -> None:
    criterion = ApprovedMCDACriterion.model_validate({
        "criterion_key": "benefit",
        "name": "Benefit",
        "description": "Benefit",
        "direction": "Maximize",
        "weight": "0.5",
        "fixed_minimum": "0",
        "fixed_maximum": "100",
        "scale_validity_status": "Valid",
    })
    assert normalize_fixed_scale(Decimal("75"), criterion) == Decimal("0.75")


def test_minimize_normalization() -> None:
    criterion = ApprovedMCDACriterion.model_validate({
        "criterion_key": "cost",
        "name": "Cost",
        "description": "Cost",
        "direction": "Minimize",
        "weight": "0.5",
        "fixed_minimum": "0",
        "fixed_maximum": "100",
        "scale_validity_status": "Valid",
    })
    assert normalize_fixed_scale(Decimal("25"), criterion) == Decimal("0.75")


@pytest.mark.parametrize(
    ("score", "expected"),
    [("0", "0"), ("100", "1"), ("25.5", "0.255")],
)
def test_normalization_minimum_maximum_and_intermediate(score: str, expected: str) -> None:
    criterion = ApprovedMCDACriterion.model_validate({
        "criterion_key": "benefit",
        "name": "Benefit",
        "description": "Benefit",
        "direction": "Maximize",
        "weight": "1",
        "fixed_minimum": "0",
        "fixed_maximum": "100",
        "scale_validity_status": "Valid",
    })
    assert normalize_fixed_scale(Decimal(score), criterion) == Decimal(expected)


@pytest.mark.parametrize("score", ["-1", "101"])
def test_out_of_range_score_blocks_alternative(score: str) -> None:
    data = snapshot_data()
    data["alternative_scores"] = (
        {**data["alternative_scores"][0], "approved_score": score},
        *data["alternative_scores"][1:],
    )
    snapshot = ApprovedMCDA.model_validate(data)
    result = engine_for(snapshot).calculate(snapshot.id)
    blocked = next(item for item in result.alternative_ranking if item.status == MCDAItemStatus.BLOCKED_OR_INVALID)
    assert MCDABlockingReasonCode.SCORE_OUT_OF_FIXED_SCALE in {
        reason.reason_code for reason in blocked.blocking_reasons
    }


def test_invalid_fixed_scale_is_blocked_defensively() -> None:
    snapshot = approved_snapshot()
    criterion = ApprovedMCDACriterion.model_construct(
        **{**snapshot.criteria[0].model_dump(), "fixed_minimum": Decimal("100"), "fixed_maximum": Decimal("100")}
    )
    snapshot = ApprovedMCDA.model_construct(
        **{**snapshot.model_dump(), "criteria": (criterion, snapshot.criteria[1])}
    )
    result = engine_for(snapshot).calculate(snapshot.id)
    blocked_reasons = {
        reason.reason_code
        for item in result.alternative_ranking
        if item.status == MCDAItemStatus.BLOCKED_OR_INVALID
        for reason in item.blocking_reasons
    }
    assert MCDABlockingReasonCode.INVALID_FIXED_SCALE in blocked_reasons


def test_unknown_scale_validity_status_is_blocked() -> None:
    snapshot = approved_snapshot()
    criterion = snapshot.criteria[0].model_copy(update={"scale_validity_status": "Unknown"})
    snapshot = snapshot.model_copy(update={"criteria": (criterion, snapshot.criteria[1])})
    result = engine_for(snapshot).calculate(snapshot.id)
    blocked_reasons = {
        reason.reason_code
        for item in result.alternative_ranking
        if item.status == MCDAItemStatus.BLOCKED_OR_INVALID
        for reason in item.blocking_reasons
    }
    assert MCDABlockingReasonCode.INVALID_SCALE_VALIDITY_STATUS in blocked_reasons


def test_explicit_missing_score_blocks_alternative() -> None:
    data = snapshot_data()
    first = dict(data["alternative_scores"][0])
    first["score_status"] = "Missing"
    first["approved_score"] = None
    data["alternative_scores"] = (first, *data["alternative_scores"][1:])
    snapshot = ApprovedMCDA.model_validate(data)
    result = engine_for(snapshot).calculate(snapshot.id)
    alternative_id = snapshot.alternative_ids[0]
    item = next(item for item in result.alternative_ranking if item.alternative_id == alternative_id)
    assert item.status == MCDAItemStatus.BLOCKED_OR_INVALID
    assert MCDABlockingReasonCode.MISSING_SCORE in {
        reason.reason_code for reason in item.blocking_reasons
    }


def test_absent_score_record_blocks_alternative() -> None:
    data = snapshot_data()
    data["alternative_scores"] = data["alternative_scores"][1:] 
    snapshot = ApprovedMCDA.model_validate(data)
    result = engine_for(snapshot).calculate(snapshot.id)
    item = next(item for item in result.alternative_ranking if item.alternative_id == snapshot.alternative_ids[0])
    assert MCDABlockingReasonCode.MISSING_SCORE_RECORD in {
        reason.reason_code for reason in item.blocking_reasons
    }


def test_alternative_with_no_score_records_is_blocked() -> None:
    data = snapshot_data()
    blocked_alternative = uuid4()
    data["alternative_ids"] = (*data["alternative_ids"], blocked_alternative)
    snapshot = ApprovedMCDA.model_validate(data)
    result = engine_for(snapshot).calculate(snapshot.id)
    item = next(item for item in result.alternative_ranking if item.alternative_id == blocked_alternative)
    assert item.status == MCDAItemStatus.BLOCKED_OR_INVALID
    assert item.weighted_score is None
    assert item.rank is None
    assert len(item.blocking_reasons) == 2


def test_alternative_with_some_criteria_scored_is_partial_block() -> None:
    data = snapshot_data()
    data["alternative_scores"] = (data["alternative_scores"][0],)
    snapshot = ApprovedMCDA.model_validate(data)
    result = engine_for(snapshot).calculate(snapshot.id)
    first = next(item for item in result.alternative_ranking if item.alternative_id == snapshot.alternative_ids[0])
    assert first.status == MCDAItemStatus.BLOCKED_OR_INVALID
    assert MCDABlockingReasonCode.MISSING_SCORE_RECORD in {
        reason.reason_code for reason in first.blocking_reasons
    }


def test_multiple_blocking_reasons_preserved() -> None:
    data = snapshot_data()
    data["alternative_scores"] = ()
    data["criteria"] = (
        {**data["criteria"][0], "scale_validity_status": "Unknown"},
        data["criteria"][1],
    )
    snapshot = ApprovedMCDA.model_validate(data)
    result = engine_for(snapshot).calculate(snapshot.id)
    blocked = result.alternative_ranking[0]
    codes = {reason.reason_code for reason in blocked.blocking_reasons}
    assert MCDABlockingReasonCode.MISSING_SCORE_RECORD in codes
    assert MCDABlockingReasonCode.INVALID_SCALE_VALIDITY_STATUS in codes


def test_weighted_sum_and_no_weight_redistribution() -> None:
    snapshot = approved_snapshot()
    result = engine_for(snapshot).calculate(snapshot.id)
    for item in result.alternative_ranking:
        if item.status == MCDAItemStatus.VALID:
            assert item.weighted_score == Decimal("0.750") or item.weighted_score == Decimal("0.75")


def test_decimal_precision_is_explicit() -> None:
    assert DECIMAL_PRECISION == 28


def test_repeating_decimal_uses_28_digit_precision() -> None:
    criterion = ApprovedMCDACriterion.model_validate({
        "criterion_key": "benefit",
        "name": "Benefit",
        "description": "Benefit",
        "direction": "Maximize",
        "weight": "1",
        "fixed_minimum": "0",
        "fixed_maximum": "3",
        "scale_validity_status": "Valid",
    })
    assert normalize_fixed_scale(Decimal("1"), criterion) == Decimal("0.3333333333333333333333333333")


def test_floats_are_never_used_as_score_data() -> None:
    snapshot = approved_snapshot()
    first_score = snapshot.alternative_scores[0]
    assert isinstance(first_score.approved_score, Decimal)


def test_competition_ranking_and_exact_ties() -> None:
    data = snapshot_data()
    alt_ids = data["alternative_ids"]
    data["alternative_scores"] = (
        {**data["alternative_scores"][0], "approved_score": "90"},
        {**data["alternative_scores"][1], "approved_score": "20"},
        {**data["alternative_scores"][2], "approved_score": "90"},
        {**data["alternative_scores"][3], "approved_score": "20"},
    )
    snapshot = ApprovedMCDA.model_validate(data)
    result = engine_for(snapshot).calculate(snapshot.id)
    valid = [item for item in result.alternative_ranking if item.status == MCDAItemStatus.VALID]
    assert [item.rank for item in valid] == [1, 1]


def test_descending_weighted_score_order() -> None:
    data = snapshot_data()
    alt_ids = data["alternative_ids"]
    data["alternative_scores"] = (
        {**data["alternative_scores"][0], "approved_score": "100"},
        {**data["alternative_scores"][1], "approved_score": "0"},
        {**data["alternative_scores"][2], "approved_score": "50"},
        {**data["alternative_scores"][3], "approved_score": "50"},
    )
    snapshot = ApprovedMCDA.model_validate(data)
    result = engine_for(snapshot).calculate(snapshot.id)
    valid = [item for item in result.alternative_ranking if item.status == MCDAItemStatus.VALID]
    assert valid[0].alternative_id == alt_ids[0]
    assert valid[0].weighted_score > valid[1].weighted_score


def test_partial_and_no_formal_ranking_statuses() -> None:
    data = snapshot_data()
    blocked_alternative = data["alternative_ids"][1]
    data["alternative_scores"] = tuple(
        score for score in data["alternative_scores"]
        if score["alternative_id"] != blocked_alternative
    )
    partial_snapshot = ApprovedMCDA.model_validate(data)
    partial_result = engine_for(partial_snapshot).calculate(partial_snapshot.id)
    assert partial_result.ranking_status == MCDARankingStatus.PARTIAL

    data = snapshot_data()
    data["alternative_scores"] = ()
    none_snapshot = ApprovedMCDA.model_validate(data)
    none_result = engine_for(none_snapshot).calculate(none_snapshot.id)
    assert none_result.ranking_status == MCDARankingStatus.NO_FORMAL_RANKING


def test_blocked_alternatives_remain_in_result_without_score_or_rank() -> None:
    data = snapshot_data()
    data["alternative_scores"] = ()
    snapshot = ApprovedMCDA.model_validate(data)
    result = engine_for(snapshot).calculate(snapshot.id)
    assert len(result.alternative_ranking) == len(snapshot.alternative_ids)
    assert all(item.weighted_score is None and item.rank is None for item in result.alternative_ranking)


def test_deterministic_numerical_scores_and_ranking() -> None:
    snapshot = approved_snapshot()
    engine = engine_for(snapshot)
    first = engine.calculate(snapshot.id)
    second = engine.calculate(snapshot.id)
    first_numbers = [(item.alternative_id, item.weighted_score, item.rank) for item in first.alternative_ranking]
    second_numbers = [(item.alternative_id, item.weighted_score, item.rank) for item in second.alternative_ranking]
    assert first_numbers == second_numbers


def test_calculation_version_and_input_hash() -> None:
    snapshot = approved_snapshot()
    result = engine_for(snapshot).calculate(snapshot.id)
    assert result.calculation_version == CALCULATION_VERSION
    assert result.input_hash == snapshot.input_hash


def test_valid_and_blocked_item_invariants() -> None:
    snapshot = approved_snapshot()
    result = engine_for(snapshot).calculate(snapshot.id)
    for item in result.alternative_ranking:
        if item.status == MCDAItemStatus.VALID:
            assert item.weighted_score is not None
            assert item.rank is not None
            assert not item.blocking_reasons
        else:
            assert item.weighted_score is None
            assert item.rank is None
            assert item.blocking_reasons


def test_every_declared_alternative_appears_exactly_once() -> None:
    snapshot = approved_snapshot()
    result = engine_for(snapshot).calculate(snapshot.id)
    result_ids = [item.alternative_id for item in result.alternative_ranking]
    assert len(result_ids) == len(set(result_ids))
    assert set(result_ids) == set(snapshot.alternative_ids)


def test_result_items_and_result_are_frozen() -> None:
    snapshot = approved_snapshot()
    result = engine_for(snapshot).calculate(snapshot.id)
    with pytest.raises(PydanticFrozenInstanceError):
        result.status = "Changed"
    with pytest.raises(PydanticFrozenInstanceError):
        result.alternative_ranking[0].rank = 99


def test_resolver_mismatched_snapshot_id_is_rejected() -> None:
    requested_id = uuid4()
    resolved = approved_snapshot()

    class MismatchedResolver:
        def get(self, approved_mcda_id):
            assert approved_mcda_id == requested_id
            return resolved

    engine = DeterministicMCDAEngine(
        MismatchedResolver(),
        id_factory=lambda: uuid4(),
        timestamp_factory=lambda: datetime(2026, 12, 7, 12, 0, tzinfo=timezone.utc),
    )
    with pytest.raises(InvalidApprovedMCDASnapshot):
        engine.calculate(requested_id)


def test_round_half_even_genuine_tie() -> None:
    assert ROUNDING_MODE == ROUND_HALF_EVEN
    context = create_decimal_context()

    midpoint = Decimal("1.0000000000000000000000000005")
    assert context.divide(midpoint, Decimal("1")) == Decimal("1.000000000000000000000000000")


def test_global_decimal_context_mutation_does_not_affect_engine() -> None:
    snapshot = approved_snapshot()
    engine = engine_for(snapshot)

    baseline = engine.calculate(snapshot.id)
    global_context = getcontext()
    original_precision = global_context.prec
    original_rounding = global_context.rounding
    try:
        global_context.prec = 3
        global_context.rounding = ROUND_UP
        changed = engine.calculate(snapshot.id)
    finally:
        global_context.prec = original_precision
        global_context.rounding = original_rounding

    baseline_numbers = [(item.alternative_id, item.weighted_score, item.rank) for item in baseline.alternative_ranking]
    changed_numbers = [(item.alternative_id, item.weighted_score, item.rank) for item in changed.alternative_ranking]
    assert changed_numbers == baseline_numbers
