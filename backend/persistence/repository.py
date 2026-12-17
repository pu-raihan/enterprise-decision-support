"""Independent SQLAlchemy transactions for decision-request snapshots."""

from __future__ import annotations

import sqlite3
from uuid import UUID

from pydantic import ValidationError
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, sessionmaker

from backend.application.decision_request_service import (
    AggregateValidationFailure,
    DuplicateDecisionRequestError,
)
from backend.application.validation_service import AggregateValidationService, DecisionRequestAggregateInput
from backend.persistence.codec import SCHEMA_VERSION, SnapshotFormatError, _encode, decode_snapshot, encode_snapshot
from backend.persistence.database import session_scope
from backend.persistence.models import DecisionRequestAggregate


def _is_duplicate_primary_key(error: IntegrityError) -> bool:
    original = error.orig
    if isinstance(original, sqlite3.IntegrityError):
        return (
            getattr(original, "sqlite_errorcode", None)
            in (sqlite3.SQLITE_CONSTRAINT_PRIMARYKEY, sqlite3.SQLITE_CONSTRAINT_UNIQUE)
            and str(original) in (
                "UNIQUE constraint failed: decision_request_aggregates.request_id",
                "PRIMARY KEY constraint failed: decision_request_aggregates.request_id",
            )
        )
    if getattr(original, "sqlstate", None) == "23505":
        diagnostics = getattr(original, "diag", None)
        return (
            getattr(diagnostics, "constraint_name", None) == "decision_request_aggregates_pkey"
            and getattr(diagnostics, "table_name", None) in (None, "decision_request_aggregates")
        )
    return False


class SQLAlchemyDecisionRequestRepository:
    """Snapshot repository. Replace is an upsert, not a race-safe atomic upsert."""

    def __init__(
        self,
        session_factory: sessionmaker[Session],
        validation_service: AggregateValidationService | None = None,
    ) -> None:
        self._session_factory = session_factory
        self._validation_service = validation_service if validation_service is not None else AggregateValidationService()

    def _validate(self, aggregate: DecisionRequestAggregateInput) -> DecisionRequestAggregateInput:
        try:
            # Dump first: validating an existing Pydantic instance can skip nested
            # validation, especially after model_copy(update=...).
            data = aggregate.model_dump(mode="python", warnings="error")
            runtime_data = aggregate.model_dump(mode="python", warnings="error", serialize_as_any=True)
            if _encode(data) != _encode(runtime_data):
                raise ValueError("Polymorphic model fields would lose data.")
            validated = DecisionRequestAggregateInput.model_validate(data)
            if _encode(data) != _encode(validated.model_dump(mode="python", warnings="error")):
                raise ValueError("Validation would change the aggregate's types or fields.")
        except (ValidationError, ValueError, TypeError):
            raise ValueError("The decision-request aggregate failed strict model validation.") from None
        report = self._validation_service.validate(validated)
        if not report.is_valid:
            raise AggregateValidationFailure(report)
        return validated

    def contains(self, request_id: UUID) -> bool:
        with session_scope(self._session_factory) as session:
            return session.get(DecisionRequestAggregate, request_id) is not None

    def add(self, aggregate: DecisionRequestAggregateInput) -> DecisionRequestAggregateInput:
        validated = self._validate(aggregate)
        request_id = validated.request.id
        payload = encode_snapshot(validated)
        try:
            with session_scope(self._session_factory) as session:
                session.add(DecisionRequestAggregate(request_id=request_id, schema_version=SCHEMA_VERSION, payload=payload))
        except IntegrityError as exc:
            if _is_duplicate_primary_key(exc):
                raise DuplicateDecisionRequestError(request_id) from None
            raise
        return validated.model_copy(deep=True)

    def get(self, request_id: UUID) -> DecisionRequestAggregateInput | None:
        with session_scope(self._session_factory) as session:
            row = session.get(DecisionRequestAggregate, request_id)
            if row is None:
                return None
            if type(row.schema_version) is not int or row.schema_version != SCHEMA_VERSION:
                raise SnapshotFormatError("Invalid or unsupported aggregate snapshot.")
            aggregate = decode_snapshot(row.payload)
            if aggregate.request.id != row.request_id:
                raise SnapshotFormatError("Invalid or unsupported aggregate snapshot.")
            validated = self._validate(aggregate)
            return validated.model_copy(deep=True)

    def replace(self, aggregate: DecisionRequestAggregateInput) -> DecisionRequestAggregateInput:
        validated = self._validate(aggregate)
        payload = encode_snapshot(validated)
        with session_scope(self._session_factory) as session:
            row = session.get(DecisionRequestAggregate, validated.request.id)
            if row is None:
                session.add(DecisionRequestAggregate(request_id=validated.request.id, schema_version=SCHEMA_VERSION, payload=payload))
            else:
                row.schema_version = SCHEMA_VERSION
                row.payload = payload
        return validated.model_copy(deep=True)