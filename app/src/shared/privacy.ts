import type { ScanResult } from './types'

export interface SentFile {
  file: string
  /** Set when mode auto escalated the file because the local model's answer couldn't be trusted. */
  reason?: string
}

export interface PrivacySummary {
  /** Extractor: files whose text (or, for calendar grids, the file) was sent to Claude. */
  sentToClaude: SentFile[]
  /** Organizer: unsure files whose title and start of page one were sent to Claude. */
  organizerSentToClaude: SentFile[]
  /** Organizer Claude calls without file names (organizers that only report a count). 0 when the files are listed. */
  organizerUnnamed: number
  /** Files read by the local model, by either tool; their text stayed on this computer. */
  readLocally: string[]
  /** True when nothing was sent off the machine by either tool. */
  stayedLocal: boolean
}

/** What left the machine during a scan, from the tools' own reports. Null for scans without reports (mock data). */
export function privacySummary(scan: ScanResult): PrivacySummary | null {
  const ext = scan.report
  const org = scan.organizerReport
  if (!ext && !org) return null

  const sentToClaude = sentFiles(ext?.claude_calls ?? [], ext?.escalated ?? [])
  const organizerSentToClaude = sentFiles(org?.claude_files ?? [], org?.escalated ?? [])
  const organizerUnnamed = organizerSentToClaude.length === 0 ? (org?.claude_calls ?? 0) : 0

  return {
    sentToClaude,
    organizerSentToClaude,
    organizerUnnamed,
    readLocally: [...new Set([...(ext?.local_calls ?? []), ...(org?.local_files ?? [])])],
    stayedLocal: sentToClaude.length === 0 && organizerSentToClaude.length === 0 && organizerUnnamed === 0
  }
}

/** Files sent to Claude, with the escalation reason where there is one. */
function sentFiles(calls: string[], escalated: { file: string; reason: string }[]): SentFile[] {
  const reasons = new Map<string, string>()
  for (const e of escalated) {
    if (!reasons.has(e.file)) reasons.set(e.file, e.reason)
  }
  // An escalated file counts as sent even if the Claude call then failed: the text may already have gone out.
  const files = [...new Set([...calls, ...reasons.keys()])]
  return files.map((file) => {
    const reason = reasons.get(file)
    return reason ? { file, reason } : { file }
  })
}
