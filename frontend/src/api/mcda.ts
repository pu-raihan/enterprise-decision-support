import type { ApprovedMCDA, MCDAProposal, MCDAResult } from '../types/domain'

export interface McdaWorkspaceData {
  proposals: MCDAProposal[]
  approved: ApprovedMCDA[]
  results: MCDAResult[]
}

// Approval and calculation must remain server-side; this UI never calculates a ranking.