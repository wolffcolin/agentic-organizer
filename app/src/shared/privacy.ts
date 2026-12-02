import type { ScanResult } from './types'

export interface PrivacySummary {
  /** Extractor: files sent to Claude, with the reason when mode auto escalated them. */
  sentToClaude: { file: string; reason?: string }[]
  /** Organizer hybrid mode reports a count, not file names. */
  organizerClaudeFiles: number
  /** Files read by the local model; their text stayed on this computer. */
  readLocally: string[]
  /** True when nothing was sent off the machine by either tool. */
  stayedLocal: boolean
}

/** What left the machine during a scan, from the tools' own reports. Null for scans without reports (mock data). */
export function privacySummary(scan: ScanResult): PrivacySummary | null {
  const ext = scan.report
  const org = scan.organizerReport
  if (!ext && !org) return null

  const reasons = new Map<string, string>()
  for (const e of ext?.escalated ?? []) {
    if (!reasons.has(e.file)) reasons.set(e.file, e.reason)
  }
  // An escalated file counts as sent even if the Claude call then failed: the text may already have gone out.
  const files = [...new Set([...(ext?.claude_calls ?? []), ...reasons.keys()])]
  const sentToClaude = files.map((file) => {
    const reason = reasons.get(file)
    return reason ? { file, reason } : { file }
  })
  const organizerClaudeFiles = org?.claude_calls ?? 0

  return {
    sentToClaude,
    organizerClaudeFiles,
    readLocally: ext?.local_calls ?? [],
    stayedLocal: sentToClaude.length === 0 && organizerClaudeFiles === 0
  }
}
