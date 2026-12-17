"""Controlled evidence source adapters and their application contracts."""

from backend.sources.contracts import (
    EvidenceSourceAdapter,
    EvidenceSourceError,
    EvidenceSourceItem,
    EvidenceSourceMetadata,
    EvidenceSourceQuery,
    SourceAdapterContract,
    SourceItemErrorCode,
    UnknownEvidenceSourceError,
)
from backend.sources.local import LocalEvidenceSource

__all__ = [
    "EvidenceSourceAdapter",
    "EvidenceSourceError",
    "EvidenceSourceItem",
    "EvidenceSourceMetadata",
    "EvidenceSourceQuery",
    "LocalEvidenceSource",
    "SourceAdapterContract",
    "SourceItemErrorCode",
    "UnknownEvidenceSourceError",
]
