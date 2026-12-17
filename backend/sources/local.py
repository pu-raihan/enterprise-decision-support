"""Bounded local-file adapter for explicitly selected evidence items."""

from __future__ import annotations

import csv
import io
import json
import os
import stat
from pathlib import Path, PurePosixPath, PureWindowsPath
from typing import Final

from pydantic import ValidationError

from backend.domain.decision import DecisionRequest
from backend.sources.contracts import (
    EvidenceSourceError,
    EvidenceSourceItem,
    EvidenceSourceMetadata,
    EvidenceSourceQuery,
    SourceAdapterContract,
    SourceItemErrorCode,
)


_SUPPORTED_FORMATS: Final[frozenset[str]] = frozenset({".txt", ".md", ".json", ".csv"})


class LocalEvidenceSource:
    """Read explicit, relative file references beneath one configured directory.

    This adapter never walks directories, follows symlinks, executes content,
    fetches links, or infers authorization. Metadata is supplied explicitly by
    the caller and validated again when the ingestion service builds a domain
    EvidenceRecord.
    """

    def __init__(
        self,
        source_id: str,
        permitted_root: str | Path,
        metadata: EvidenceSourceMetadata,
        *,
        max_file_size_bytes: int = 1_048_576,
    ) -> None:
        if not source_id or not source_id.strip():
            raise ValueError("source_id must not be blank")
        if max_file_size_bytes < 1:
            raise ValueError("max_file_size_bytes must be positive")
        try:
            root = Path(permitted_root).expanduser().resolve(strict=True)
        except (OSError, RuntimeError) as exc:
            raise ValueError("permitted_root must be an existing directory") from exc
        if not root.is_dir():
            raise ValueError("permitted_root must be an existing directory")
        self._source_id = source_id
        self._root = root
        self._metadata = EvidenceSourceMetadata.model_validate(metadata.model_dump())
        self._max_file_size_bytes = max_file_size_bytes

    @property
    def contract(self) -> SourceAdapterContract:
        return SourceAdapterContract(
            source_id=self._source_id,
            supported_source_types=(self._metadata.source_type,),
            capabilities=tuple(sorted(_SUPPORTED_FORMATS)),
        )

    def retrieve(
        self,
        request: DecisionRequest,
        query: EvidenceSourceQuery,
    ) -> tuple[EvidenceSourceItem, ...]:
        # Request is part of the adapter contract even though local files are
        # not filtered by request content; scope is enforced by ingestion.
        if not isinstance(request, DecisionRequest):
            raise EvidenceSourceError(self._source_id, SourceItemErrorCode.INVALID_QUERY)
        query = EvidenceSourceQuery.model_validate(query.model_dump())
        items = [self._read_item(reference) for reference in sorted(query.item_references)]
        return tuple(items)

    def _read_item(self, item_reference: str) -> EvidenceSourceItem:
        path = self._resolve_item(item_reference)
        extension = path.suffix.lower()
        if extension not in _SUPPORTED_FORMATS:
            raise EvidenceSourceError(self._source_id, SourceItemErrorCode.UNSUPPORTED_FORMAT, item_reference)
        try:
            file_stat = path.stat()
            if not stat.S_ISREG(file_stat.st_mode):
                raise EvidenceSourceError(self._source_id, SourceItemErrorCode.MISSING_ITEM, item_reference)
            if file_stat.st_size > self._max_file_size_bytes:
                raise EvidenceSourceError(self._source_id, SourceItemErrorCode.SIZE_LIMIT, item_reference)
            with path.open("rb") as stream:
                raw = stream.read(self._max_file_size_bytes + 1)
        except EvidenceSourceError:
            raise
        except FileNotFoundError:
            raise EvidenceSourceError(self._source_id, SourceItemErrorCode.MISSING_ITEM, item_reference) from None
        except OSError:
            raise EvidenceSourceError(self._source_id, SourceItemErrorCode.SOURCE_IO, item_reference) from None
        if len(raw) > self._max_file_size_bytes:
            raise EvidenceSourceError(self._source_id, SourceItemErrorCode.SIZE_LIMIT, item_reference)
        if not raw:
            raise EvidenceSourceError(self._source_id, SourceItemErrorCode.EMPTY_CONTENT, item_reference)
        try:
            text = raw.decode("utf-8", errors="strict")
        except UnicodeDecodeError:
            raise EvidenceSourceError(self._source_id, SourceItemErrorCode.INVALID_ENCODING, item_reference) from None
        try:
            payload = self._parse(extension, text)
        except (json.JSONDecodeError, csv.Error, ValueError, RecursionError):
            raise EvidenceSourceError(self._source_id, SourceItemErrorCode.MALFORMED_CONTENT, item_reference) from None

        relative_reference = path.relative_to(self._root).as_posix()
        try:
            return EvidenceSourceItem(
                item_id=relative_reference,
                source_reference=f"local://{self._source_id}/{relative_reference}",
                payload=payload,
                metadata=self._metadata,
            )
        except ValidationError:
            raise EvidenceSourceError(self._source_id, SourceItemErrorCode.MALFORMED_CONTENT, item_reference) from None

    def _resolve_item(self, item_reference: str) -> Path:
        # Reject both native and Windows-style traversal/absolute/drive paths,
        # independent of the host platform's path parser.
        windows = PureWindowsPath(item_reference)
        posix = PurePosixPath(item_reference.replace("\\", "/"))
        if (
            not item_reference
            or "\x00" in item_reference
            or windows.is_absolute()
            or bool(windows.drive)
            or posix.is_absolute()
            or any(part in {"..", ""} for part in posix.parts)
        ):
            raise EvidenceSourceError(self._source_id, SourceItemErrorCode.PATH_NOT_PERMITTED, item_reference)

        candidate = self._root.joinpath(*posix.parts)
        # Reject symlinks in every existing component instead of accepting an
        # in-root link to arbitrary content (or an external target).
        current = self._root
        try:
            for part in posix.parts:
                current = current / part
                if current.is_symlink():
                    raise EvidenceSourceError(self._source_id, SourceItemErrorCode.PATH_NOT_PERMITTED, item_reference)
            resolved = candidate.resolve(strict=True)
            if not resolved.is_relative_to(self._root) or not resolved.is_file():
                raise EvidenceSourceError(self._source_id, SourceItemErrorCode.PATH_NOT_PERMITTED, item_reference)
        except EvidenceSourceError:
            raise
        except FileNotFoundError:
            raise EvidenceSourceError(self._source_id, SourceItemErrorCode.MISSING_ITEM, item_reference) from None
        except (OSError, RuntimeError):
            raise EvidenceSourceError(self._source_id, SourceItemErrorCode.PATH_NOT_PERMITTED, item_reference) from None
        return resolved

    @staticmethod
    def _parse(extension: str, content: str) -> dict[str, object]:
        if extension in {".txt", ".md"}:
            return {"content": content, "format": "text/markdown" if extension == ".md" else "text/plain"}
        if extension == ".json":
            def object_without_duplicate_keys(pairs: list[tuple[str, object]]) -> dict[str, object]:
                result: dict[str, object] = {}
                for key, value in pairs:
                    if key in result:
                        raise ValueError("JSON object keys must be unique")
                    result[key] = value
                return result

            value = json.loads(
                content,
                object_pairs_hook=object_without_duplicate_keys,
                parse_constant=lambda _value: (_ for _ in ()).throw(ValueError()),
            )
            if not isinstance(value, dict) or any(not isinstance(key, str) for key in value):
                raise ValueError("JSON evidence must have an object at the top level")
            return value

        reader = csv.DictReader(io.StringIO(content, newline=""), strict=True)
        headers = reader.fieldnames
        if not headers or any(not header or not header.strip() for header in headers):
            raise ValueError("CSV requires nonblank headers")
        if len(set(headers)) != len(headers):
            raise ValueError("CSV headers must be unique")
        rows = []
        for row in reader:
            if None in row or any(value is None for value in row.values()):
                raise ValueError("CSV rows must match the header width")
            rows.append(dict(row))
        return {"columns": list(headers), "rows": rows, "format": "text/csv"}
