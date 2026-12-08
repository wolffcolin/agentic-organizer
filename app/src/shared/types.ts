// Mirrors shared/handoff.schema.json. Keep the two in sync.

export type ItemType = 'deadline' | 'exam' | 'todo'

export interface Item {
  id: string
  type: ItemType
  text: string
  /** ISO date, YYYY-MM-DD */
  date: string
  /** Optional 24h local time, HH:MM */
  time?: string
  /** Every file this item was found in, relative to the scanned root. */
  sources: string[]
  note?: string
  /** What produced the item: rule-based parser, local model, Claude, or a Canvas calendar feed. */
  origin?: 'rules' | 'local' | 'claude' | 'ical'
}

export interface FileRecord {
  id: string
  /** Current path, relative to the scanned root, forward slashes. */
  path: string
  class: string | null
  proposed_name: string | null
  proposed_folder: string | null
  confidence: number
  needs_user: boolean
  question?: string
  summary?: string
  items: Item[]
}

export interface ScanResult {
  root: string
  scanned_at?: string
  records: FileRecord[]
  /** Where the records came from, shown in the status line (e.g. "sample data", "extractor, rules mode"). */
  source?: string
  /** Things the extractor could not place. Comes from its `_extractor` key. */
  report?: ExtractorReport
  /** The organizer's own report. Comes from its `_organizer` key. */
  organizerReport?: OrganizerReport
  /** Problems with the scan as a whole, e.g. one of the two tools failed and only the other's results are shown. */
  warnings?: string[]
}

export interface OrganizerReport {
  mode?: string
  /** e.g. renamed collisions, Claude failures, dropped answers. */
  warnings: string[]
  /** Hybrid mode: how many files had their title and up to 2,500 characters of page one sent to `claude -p`. */
  claude_calls: number
  /** The files behind claude_calls. Empty from organizers that only report the count. Deduplicated. */
  claude_files: string[]
  /** Files read by the local model. Their text stayed on this computer. Deduplicated. */
  local_files: string[]
  /** Mode auto: files sent on to Claude because the local answer was unusable, and why. */
  escalated: { file: string; reason: string }[]
}

export interface ExtractorReport {
  mode?: string
  /** e.g. date conflicts it resolved, calendar grids it skipped, Claude unavailable. */
  warnings: string[]
  /** To-dos with no date and no exam to anchor them to. */
  unscheduled: string[]
  /** Items dropped because their date was not found in the source file. */
  dropped_ungrounded: string[]
  /** Files whose text (or, for calendar grids, the file itself) was sent to `claude -p`. Deduplicated. */
  claude_calls: string[]
  /** Files read by the local model. Their text stayed on this computer. Deduplicated. */
  local_calls: string[]
  /** Mode auto: files sent on to Claude because the local model's answer couldn't be trusted, and why. */
  escalated: { file: string; reason: string }[]
}

/** Status of the local model from `python -m orgllm --json up` (shared/orgllm). */
export interface LocalModelStatus {
  ready: boolean
  /** "started", "already running" or "ollama not installed". */
  action?: string
  /** What the user should do, e.g. "ollama pull qwen3.5:4b". */
  hint?: string
  model?: string
}

export interface Move {
  id: string
  from: string
  to: string
}

export interface ApprovedPlan {
  root: string
  approved_moves: Move[]
  rejected_ids: string[]
  approved_item_ids: string[]
}

export interface ApplyResult {
  ok: boolean
  moved: number
  message: string
}

/** An item flattened with the class of the record it came from (used by the planner and .ics export). */
export interface PlannedItem extends Item {
  class: string | null
}
