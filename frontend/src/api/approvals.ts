import type { ApprovalRecord, PendingReview } from '../types/domain'

export interface ApprovalWorkspaceData {
  approvals: ApprovalRecord[]
  pending: PendingReview[]
}