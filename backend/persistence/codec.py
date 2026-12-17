"""Versioned, type-preserving JSON snapshots for decision-request aggregates.

Every value is tagged, including values inside arbitrary evidence payloads. The
wire format is deliberately independent of Pydantic's JSON coercion rules.
"""

from __future__ import annotations

import json
import math
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal, InvalidOperation
from enum import StrEnum
from uuid import UUID

from pydantic import ValidationError

from backend.application.validation_service import DecisionRequestAggregateInput
from backend.domain.common import DataQualityDimension


SCHEMA_VERSION = 1


class SnapshotFormatError(ValueError):
    """A snapshot has an unsupported version or invalid representation."""


def _invalid() -> SnapshotFormatError:
    # Never include snapshot contents in errors or their exception chains.
    return SnapshotFormatError("Invalid or unsupported aggregate snapshot.")


def _json(value: object) -> str:
    return json.dumps(value, ensure_ascii=True, allow_nan=False, sort_keys=True, separators=(",", ":"))


def _encode(value: object) -> dict:
    if value is None:
        return {"type": "null"}
    if type(value) is bool:
        return {"type": "bool", "value": value}
    if type(value) is int:
        return {"type": "int", "value": str(value)}
    if type(value) is float:
        if not math.isfinite(value):
            raise _invalid()
        return {"type": "float", "value": value.hex()}
    if isinstance(value, StrEnum):
        return {"type": "str", "value": str(value)}
    if type(value) is str:
        return {"type": "str", "value": value}
    if type(value) is UUID:
        return {"type": "uuid", "value": str(value)}
    if type(value) is Decimal:
        if not value.is_finite():
            raise _invalid()
        return {"type": "decimal", "value": str(value)}
    if type(value) is datetime:
        if value.tzinfo is None or value.utcoffset() != timedelta(0):
            raise _invalid()
        return {"type": "datetime", "value": value.isoformat(), "fold": value.fold}
    if type(value) is date:
        return {"type": "date", "value": value.isoformat()}
    if type(value) in (list, tuple, set, frozenset):
        items = [_encode(item) for item in value]
        if type(value) in (set, frozenset):
            items.sort(key=_json)
        return {"type": type(value).__name__, "value": items}
    if type(value) is dict:
        if any(type(key) is not str for key in value):
            raise _invalid()
        return {"type": "dict", "value": {key: _encode(item) for key, item in value.items()}}
    raise _invalid()


def _unique_object(pairs: list[tuple[str, object]]) -> dict:
    result = {}
    for key, value in pairs:
        if key in result:
            raise _invalid()
        result[key] = value
    return result


def _reject_constant(_value: str) -> object:
    raise _invalid()


def _decode(node: object) -> object:
    if type(node) is not dict or type(node.get("type")) is not str:
        raise _invalid()
    tag = node["type"]
    if tag == "null":
        if set(node) != {"type"}:
            raise _invalid()
        return None
    if set(node) != ({"type", "value", "fold"} if tag == "datetime" else {"type", "value"}):
        raise _invalid()
    value = node["value"]
    if tag == "bool" and type(value) is bool:
        return value
    if tag == "str" and type(value) is str:
        return value
    if tag in {"int", "float", "uuid", "decimal", "datetime", "date"} and type(value) is str:
        try:
            if tag == "int":
                result = int(value)
                if str(result) != value:
                    raise _invalid()
                return result
            if tag == "float":
                result = float.fromhex(value)
                if not math.isfinite(result) or result.hex() != value:
                    raise _invalid()
                return result
            if tag == "uuid":
                result = UUID(value)
                if str(result) != value:
                    raise _invalid()
                return result
            if tag == "decimal":
                result = Decimal(value)
                if not result.is_finite() or str(result) != value:
                    raise _invalid()
                return result
            if tag == "datetime":
                fold = node["fold"]
                result = datetime.fromisoformat(value)
                if (type(fold) is not int or fold not in (0, 1) or result.tzinfo is None
                        or result.utcoffset() != timedelta(0) or result.isoformat() != value):
                    raise _invalid()
                return result.astimezone(timezone.utc).replace(fold=fold)
            result = date.fromisoformat(value)
            if result.isoformat() != value:
                raise _invalid()
            return result
        except (ValueError, OverflowError, InvalidOperation):
            raise _invalid() from None
    if tag in {"list", "tuple", "set", "frozenset"} and type(value) is list:
        items = [_decode(item) for item in value]
        if tag == "list":
            return items
        if tag == "tuple":
            return tuple(items)
        try:
            result = set(items) if tag == "set" else frozenset(items)
        except TypeError:
            raise _invalid() from None
        if len(result) != len(items):
            raise _invalid()
        return result
    if tag == "dict" and type(value) is dict:
        return {key: _decode(item) for key, item in value.items()}
    raise _invalid()


def _restore_collection_enums(data: object) -> None:
    """Restore the one enum collection not handled by base model validators.

    Scalar StrEnums are normalized by the domain models themselves. The strict
    DataQualityAssessment frozenset requires actual enum members instead.
    """
    if not isinstance(data, dict) or not isinstance(data.get("evidence_records"), tuple):
        return
    for evidence in data["evidence_records"]:
        if not isinstance(evidence, dict) or not isinstance(evidence.get("data_quality"), dict):
            continue
        quality = evidence["data_quality"]
        dimensions = quality.get("assessed_dimensions")
        if type(dimensions) is frozenset:
            try:
                quality["assessed_dimensions"] = frozenset(DataQualityDimension(item) for item in dimensions)
            except (ValueError, TypeError):
                raise _invalid() from None


def encode_snapshot(aggregate: DecisionRequestAggregateInput) -> str:
    """Encode all fields of an aggregate as a versioned tagged JSON document."""
    try:
        data = aggregate.model_dump(mode="python", warnings="error")
        runtime_data = aggregate.model_dump(mode="python", warnings="error", serialize_as_any=True)
        if _encode(data) != _encode(runtime_data):
            raise _invalid()
        validated = DecisionRequestAggregateInput.model_validate(data)
        if _encode(data) != _encode(validated.model_dump(mode="python", warnings="error")):
            raise _invalid()
        return _json({"schema_version": SCHEMA_VERSION, "data": _encode(data)})
    except (ValueError, TypeError, RecursionError, OverflowError, ValidationError):
        raise _invalid() from None


def decode_snapshot(payload: str) -> DecisionRequestAggregateInput:
    """Decode and strictly revalidate a snapshot without exposing its contents."""
    try:
        if type(payload) is not str:
            raise _invalid()
        document = json.loads(payload, object_pairs_hook=_unique_object, parse_constant=_reject_constant)
        if (type(document) is not dict or set(document) != {"schema_version", "data"}
                or type(document["schema_version"]) is not int
                or document["schema_version"] != SCHEMA_VERSION):
            raise _invalid()
        data = _decode(document["data"])
        _restore_collection_enums(data)
        aggregate = DecisionRequestAggregateInput.model_validate(data)
        # Reject omitted default fields and coercions by domain pre-validators.
        # This also prevents a syntactically valid but differently typed node
        # from being silently laundered into a valid aggregate.
        if _encode(aggregate.model_dump(mode="python", warnings="error")) != document["data"]:
            raise _invalid()
        return aggregate
    except (ValueError, TypeError, RecursionError, OverflowError, ValidationError):
        raise _invalid() from None