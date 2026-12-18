import type { ActivityEntry } from '../types/domain'

export type AuditCollection = ActivityEntry[]

// No durable event-log endpoint exists; demo activity is explicitly synthetic.