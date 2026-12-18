import type { EvidenceRecord } from '../types/domain'

export type EvidenceCollection = EvidenceRecord[]

// Evidence ingestion currently requires server-side configured local paths; no upload API exists.