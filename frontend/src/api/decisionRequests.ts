import type { DecisionRequest } from '../types/domain'

export type DecisionRequestCollection = Pick<DecisionRequest, 'id' | 'title' | 'category_id' | 'status' | 'created_at_utc'>[]

// Request list/detail HTTP routes are not implemented by the backend yet.