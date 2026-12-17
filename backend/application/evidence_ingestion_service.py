"""Validated ingestion of retrieved source items into decision aggregates."""

from __future__ import annotations

import hashlib
import json
import math
import unicodedata
from collections.abc import Callable, Iterable
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal
from enum import Enum
from uuid import NAMESPACE_URL, UUID, uuid5

from pydantic import BaseModel, ValidationError

from backend.application.application_facade import ApplicationFacade
from backend.application.decision_request_service import AggregateValidationFailure
from backend.application.validation_service import DecisionRequestAggregateInput
from backend.domain.common import FrozenBaseModel
from backend.domain.evidence import EvidenceRecord
from backend.sources.contracts import (
    EvidenceSourceAdapter,
    EvidenceSourceError,
    EvidenceSourceItem,
    EvidenceSourceQuery,
    SourceAdapterContract,
    UnknownEvidenceSourceError,
)


class EvidenceIngestionError(ValueError):
    """Base error for a rejected or failed evidence ingestion operation."""


class SourceRetrievalFailure(EvidenceIngestionError):
    def __init__(self, source_id: str) -> None:
        self.source_id = source_id
        super().__init__(f"Evidence source {source_id!r} failed during retrieval.")


class InvalidEvidenceMetadataError(EvidenceIngestionError):
    def __init__(self, source_id: str, item_reference: str) -> None:
        self.source_id = source_id
        self.item_reference = item_reference
        super().__init__(f"Evidence metadata is invalid for source {source_id!r}, item {item_reference!r}.")


class DuplicateEvidenceConflictError(EvidenceIngestionError):
    def __init__(self, source_id: str, item_reference: str) -> None:
        self.source_id = source_id
        self.item_reference = item_reference
        super().__init__(f"Source item {item_reference!r} from {source_id!r} conflicts with previously ingested evidence.")


class EvidenceIngestionResult(FrozenBaseModel):
    """Counts and records returned after a validated aggregate replacement."""

    request_id: UUID
    source_id: str
    ingested_records: tuple[EvidenceRecord, ...] = ()
    duplicate_records: tuple[EvidenceRecord, ...] = ()


def _decimal_text(value: Decimal) -> str:
    if not value.is_finite():
        raise ValueError("Evidence payload contains a non-finite number")
    if value == 0:
        return "0"
    return format(value.normalize(), "f")


def _canonical(value: object) -> str:
    """Canonical JSON serializer matching the documented evidence hash policy."""
    if value is None:
        return "null"
    if type(value) is bool:
        return "true" if value else "false"
    if type(value) is int:
        return str(value)
    if isinstance(value, Decimal):
        return _decimal_text(value)
    if type(value) is float:
        if not math.isfinite(value):
            raise ValueError("Evidence payload contains a non-finite number")
        return _decimal_text(Decimal(str(value)))
    if isinstance(value, datetime):
        if value.tzinfo is None or value.utcoffset() != timedelta(0):
            raise ValueError("Evidence hash timestamps must be timezone-aware UTC")
        return json.dumps(value.astimezone(timezone.utc).isoformat(timespec="milliseconds").replace("+00:00", "Z"), ensure_ascii=False)
    if isinstance(value, date):
        return json.dumps(value.isoformat(), ensure_ascii=False)
    if isinstance(value, Enum):
        return _canonical(value.value)
    if isinstance(value, BaseModel):
        return _canonical(value.model_dump(mode="python"))
    if isinstance(value, UUID):
        return json.dumps(str(value), ensure_ascii=False)
    if isinstance(value, str):
        return json.dumps(unicodedata.normalize("NFC", value), ensure_ascii=False, separators=(",", ":"))
    if isinstance(value, dict):
        normalized: dict[str, object] = {}
        for key, item in value.items():
            if not isinstance(key, str):
                raise ValueError("Evidence payload object keys must be strings")
            canonical_key = unicodedata.normalize("NFC", key)
            if canonical_key in normalized:
                raise ValueError("Evidence payload has colliding Unicode-normalized keys")
            normalized[canonical_key] = item
        return "{" + ",".join(
            _canonical(key) + ":" + _canonical(normalized[key]) for key in sorted(normalized)
        ) + "}"
    if isinstance(value, (tuple, list)):
        return "[" + ",".join(_canonical(item) for item in value) + "]"
    if isinstance(value, (set, frozenset)):
        return _canonical(sorted(value, key=lambda item: _canonical(item)))
    raise ValueError(f"Unsupported evidence hash value: {type(value).__name__}")


def _evidence_hash_payload(record: EvidenceRecord, *, include_retrieval_times: bool) -> dict[str, object]:
    payload: dict[str, object] = {
        "schema_name": "EvidenceRecord",
        "schema_version": "1",
        "evidence_type": record.evidence_type,
        "source_type": record.source_type,
        "source_reference": record.source_reference,
        "source_name": record.source_name,
        "source_owner": record.source_owner,
        "is_authorised": record.is_authorised,
        "authorisation_reference": record.authorisation_reference,
        "observed_at_utc": record.observed_at_utc,
        "reporting_period_start": record.reporting_period_start,
        "reporting_period_end": record.reporting_period_end,
        "payload": record.payload,
        "data_quality": {
            "assessed_dimensions": tuple(sorted(item.value for item in record.data_quality.assessed_dimensions)),
            "assessment_basis": record.data_quality.assessment_basis,
            "notes": record.data_quality.notes,
        },
        "confidence": record.confidence,
        "sensitivity": record.sensitivity,
        "created_by": record.created_by,
        "synthetic_provenance": record.synthetic_provenance,
        "user_assumption_provenance": record.user_assumption_provenance,
        "calculated_provenance": record.calculated_provenance,
        "interpretation_provenance": record.interpretation_provenance,
    }
    if include_retrieval_times:
        payload["retrieved_at_utc"] = record.retrieved_at_utc
    return payload


def _content_hash(record: EvidenceRecord) -> str:
    serialized = _canonical(_evidence_hash_payload(record, include_retrieval_times=True))
    return hashlib.sha256(serialized.encode("utf-8")).hexdigest()


def _duplicate_fingerprint(record: EvidenceRecord) -> str:
    # Retrieval/creation timestamps describe this ingestion event. Stable item
    # identity and source content/metadata govern duplicate recognition.
    serialized = _canonical(_evidence_hash_payload(record, include_retrieval_times=False))
    return hashlib.sha256(serialized.encode("utf-8")).hexdigest()


class EvidenceIngestionService:
    """Ingest through configured source adapters and the M2 aggregate boundary."""

    def __init__(
        self,
        facade: ApplicationFacade,
        sources: Iterable[EvidenceSourceAdapter],
        *,
        clock: Callable[[], datetime] | None = None,
    ) -> None:
        self._facade = facade
        self._clock = clock or (lambda: datetime.now(timezone.utc))
        source_map: dict[str, EvidenceSourceAdapter] = {}
        for source in sources:
            contract = SourceAdapterContract.model_validate(source.contract.model_dump())
            source_id = contract.source_id
            if not source_id or source_id in source_map:
                raise ValueError("Evidence source IDs must be nonblank and unique")
            source_map[source_id] = source
        self._sources = source_map

    def ingest(
        self,
        request_id: UUID,
        source_id: str,
        query: EvidenceSourceQuery,
    ) -> EvidenceIngestionResult:
        source = self._sources.get(source_id)
        if source is None:
            raise UnknownEvidenceSourceError(source_id)
        query = EvidenceSourceQuery.model_validate(query.model_dump())
        aggregate, report = self._facade.get_current_aggregate(request_id)
        if not report.is_valid:
            raise AggregateValidationFailure(report)
        # Revalidate the complete nested input before using values supplied via
        # model_copy(update=...) or another bypass path.
        aggregate = DecisionRequestAggregateInput.model_validate(aggregate.model_dump())
        try:
            items = source.retrieve(aggregate.request, query)
        except EvidenceSourceError:
            raise
        except Exception:
            # Never include adapter exception text; it may contain source content.
            raise SourceRetrievalFailure(source_id) from None
        if not isinstance(items, tuple):
            raise SourceRetrievalFailure(source_id)
        items = tuple(self._validated_item(item, source_id) for item in items)
        if query.item_references and any(item.item_id not in query.item_references for item in items):
            raise SourceRetrievalFailure(source_id)

        contract = source.contract
        timestamp = self._clock()
        if timestamp.tzinfo is None or timestamp.utcoffset() != timedelta(0):
            raise ValueError("Ingestion clock must return a timezone-aware UTC timestamp")
        timestamp = timestamp.astimezone(timezone.utc)
        existing_by_id = {record.id: record for record in aggregate.evidence_records}
        fingerprints_by_reference: dict[tuple[str, str], list[EvidenceRecord]] = {}
        for record in aggregate.evidence_records:
            fingerprints_by_reference.setdefault((record.source_type, record.source_reference), []).append(record)

        staged: dict[UUID, EvidenceRecord] = {}
        duplicates: dict[UUID, EvidenceRecord] = {}
        item_fingerprints: dict[UUID, str] = {}
        for item in items:
            metadata = item.metadata
            if metadata.source_type not in contract.supported_source_types:
                raise InvalidEvidenceMetadataError(source_id, item.source_reference)
            candidate = self._record(request_id, source_id, item, timestamp)
            fingerprint = _duplicate_fingerprint(candidate)
            existing = existing_by_id.get(candidate.id) or staged.get(candidate.id)
            if existing is not None:
                prior_fingerprint = item_fingerprints.get(candidate.id, _duplicate_fingerprint(existing))
                if prior_fingerprint != fingerprint:
                    raise DuplicateEvidenceConflictError(source_id, item.source_reference)
                duplicates[candidate.id] = existing
                continue
            same_reference = list(fingerprints_by_reference.get((candidate.source_type, candidate.source_reference), []))
            same_reference.extend(
                record for record in staged.values()
                if record.source_type == candidate.source_type and record.source_reference == candidate.source_reference
            )
            if same_reference:
                if any(_duplicate_fingerprint(record) == fingerprint for record in same_reference):
                    duplicates[candidate.id] = same_reference[0]
                    continue
                raise DuplicateEvidenceConflictError(source_id, item.source_reference)
            staged[candidate.id] = candidate
            item_fingerprints[candidate.id] = fingerprint

        if not staged:
            return EvidenceIngestionResult(
                request_id=request_id,
                source_id=source_id,
                duplicate_records=tuple(duplicates[key] for key in sorted(duplicates, key=str)),
            )
        updated = DecisionRequestAggregateInput.model_validate({
            **aggregate.model_dump(),
            "evidence_records": aggregate.evidence_records + tuple(staged[key] for key in sorted(staged, key=str)),
        })
        stored = self._facade.decision_requests.replace_aggregate(request_id, updated)
        stored_by_id = {record.id: record for record in stored.evidence_records}
        return EvidenceIngestionResult(
            request_id=request_id,
            source_id=source_id,
            ingested_records=tuple(stored_by_id[key].model_copy(deep=True) for key in sorted(staged, key=str)),
            duplicate_records=tuple(duplicates[key].model_copy(deep=True) for key in sorted(duplicates, key=str)),
        )

    @staticmethod
    def _validated_item(item: EvidenceSourceItem, source_id: str) -> EvidenceSourceItem:
        try:
            if not isinstance(item, EvidenceSourceItem):
                raise TypeError
            return EvidenceSourceItem.model_validate(item.model_dump())
        except (ValidationError, TypeError, ValueError):
            reference = getattr(item, "source_reference", "<invalid-item>")
            raise InvalidEvidenceMetadataError(source_id, str(reference)) from None

    @staticmethod
    def _record(request_id: UUID, source_id: str, item: EvidenceSourceItem, timestamp: datetime) -> EvidenceRecord:
        metadata = item.metadata
        record_id = uuid5(NAMESPACE_URL, f"m4.2-evidence:{request_id}:{source_id}:{item.item_id}")
        data: dict[str, object] = {
            "id": record_id,
            "decision_request_id": request_id,
            "evidence_type": metadata.evidence_type,
            "source_type": metadata.source_type,
            "source_reference": item.source_reference,
            "source_name": metadata.source_name,
            "source_owner": metadata.source_owner,
            "is_authorised": metadata.is_authorised,
            "authorisation_reference": metadata.authorisation_reference,
            "content_hash": "0" * 64,
            "observed_at_utc": metadata.observed_at_utc,
            "retrieved_at_utc": timestamp,
            "reporting_period_start": metadata.reporting_period_start,
            "reporting_period_end": metadata.reporting_period_end,
            "payload": item.payload,
            "data_quality": metadata.data_quality,
            "confidence": metadata.confidence,
            "sensitivity": metadata.sensitivity,
            "created_by": metadata.created_by,
            "created_at_utc": timestamp,
            "supersedes_id": None,
            "status": "Current",
            "synthetic_provenance": metadata.synthetic_provenance,
            "user_assumption_provenance": metadata.user_assumption_provenance,
            "calculated_provenance": metadata.calculated_provenance,
            "interpretation_provenance": metadata.interpretation_provenance,
        }
        try:
            candidate = EvidenceRecord.model_validate(data)
            data["content_hash"] = _content_hash(candidate)
            return EvidenceRecord.model_validate(data)
        except (ValidationError, ValueError, TypeError, OverflowError):
            raise InvalidEvidenceMetadataError(source_id, item.source_reference) from None
