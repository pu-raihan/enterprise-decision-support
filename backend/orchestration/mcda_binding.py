"""Canonical value binding for human-reviewed approved MCDA snapshots.

This binds records and detects accidental or post-review changes. It does not
authenticate reviewer identity; that remains an application deployment boundary.
"""

from __future__ import annotations

import hashlib
import json
import unicodedata
from datetime import date, datetime, timezone
from decimal import Decimal
from enum import Enum
from typing import Any
from uuid import UUID

from backend.calculations.mcda_engine import CALCULATION_VERSION, ENGINE_VERSION
from backend.domain.mcda import ApprovedMCDA
from backend.domain.workflow import (
    ApprovalAction,
    ApprovalCheckpoint,
    ApprovalRecord,
    ApprovedSnapshot,
    ApprovalSnapshotEntry,
)


SNAPSHOT_VALUE_KEY = "approved_mcda_snapshot_v1"


def _decimal(value: Decimal) -> str:
    if not value.is_finite():
        raise ValueError("Canonical MCDA values must be finite decimals")
    if value == 0:
        return "0"
    return format(value.normalize(), "f")


def _canonical(value: Any) -> Any:
    if isinstance(value, Decimal):
        return _decimal(value)
    if isinstance(value, datetime):
        if value.tzinfo is None or value.utcoffset() != timezone.utc.utcoffset(value):
            raise ValueError("Canonical timestamp must be timezone-aware UTC")
        return value.astimezone(timezone.utc).isoformat(timespec="milliseconds").replace("+00:00", "Z")
    if isinstance(value, date):
        return value.isoformat()
    if isinstance(value, UUID):
        return str(value)
    if isinstance(value, Enum):
        return value.value
    if hasattr(value, "model_dump"):
        return _canonical(value.model_dump(mode="python"))
    if isinstance(value, dict):
        return {
            unicodedata.normalize("NFC", str(key)): _canonical(item)
            for key, item in sorted(value.items(), key=lambda pair: str(pair[0]))
        }
    if isinstance(value, (tuple, list)):
        return [_canonical(item) for item in value]
    if isinstance(value, (set, frozenset)):
        return sorted((_canonical(item) for item in value), key=lambda item: json.dumps(item, sort_keys=True))
    if isinstance(value, str):
        return unicodedata.normalize("NFC", value)
    if value is None or isinstance(value, (int, bool)):
        return value
    raise TypeError(f"Unsupported canonical value type: {type(value).__name__}")


def canonical_json(value: Any) -> str:
    return json.dumps(_canonical(value), ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def approved_input_payload(snapshot: ApprovedMCDA) -> dict[str, Any]:
    return {
        "schema_name": "ApprovedMCDAInput",
        "schema_version": "1",
        "calculation_method": snapshot.calculation_method,
        "normalization_method": snapshot.normalization_method,
        "engine_version": ENGINE_VERSION,
        "calculation_version": CALCULATION_VERSION,
        "alternative_ids": snapshot.alternative_ids,
        "criteria": snapshot.criteria,
        "alternative_scores": snapshot.alternative_scores,
    }


def approved_input_hash(snapshot: ApprovedMCDA) -> str:
    return hashlib.sha256(canonical_json(approved_input_payload(snapshot)).encode("utf-8")).hexdigest()


def approval_envelope_payload(snapshot: ApprovedMCDA, approval: ApprovalRecord) -> dict[str, Any]:
    if approval.action != ApprovalAction.APPROVE or approval.checkpoint != ApprovalCheckpoint.MCDA_APPROVAL:
        raise ValueError("Canonical snapshot binding requires an Approve MCDAApproval record")
    if approval.target_entity_type != "ApprovedMCDA" or approval.target_entity_id != snapshot.id:
        raise ValueError("Approval must target the exact ApprovedMCDA snapshot")
    return {
        "schema_name": "MCDAApprovalEnvelope",
        "schema_version": "1",
        "request_id": snapshot.decision_request_id,
        "workflow_execution_id": approval.workflow_execution_id,
        "target_entity_type": approval.target_entity_type,
        "target_entity_id": approval.target_entity_id,
        "action": approval.action,
        "checkpoint": approval.checkpoint,
        "reviewer_id": approval.reviewer_id,
        "reviewer_role": approval.reviewer_role,
        "timestamp_utc": approval.timestamp_utc,
        "approved_mcda_input": approved_input_payload(snapshot),
    }


def bound_approved_values(snapshot: ApprovedMCDA) -> ApprovedSnapshot:
    return ApprovedSnapshot(entries=(ApprovalSnapshotEntry(
        key=SNAPSHOT_VALUE_KEY,
        value=canonical_json(approved_input_payload(snapshot)),
    ),))


def approval_snapshot_hash(snapshot: ApprovedMCDA, approval: ApprovalRecord) -> str:
    payload = approval_envelope_payload(snapshot, approval)
    return hashlib.sha256(canonical_json(payload).encode("utf-8")).hexdigest()
