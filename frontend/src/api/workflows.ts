import type { WorkflowExecution, PendingReview } from '../types/domain'

export interface WorkflowSummary {
  workflows: WorkflowExecution[]
  pendingReviews: PendingReview[]
}

// Workflow execution and checkpoint APIs remain in-process Python interfaces.