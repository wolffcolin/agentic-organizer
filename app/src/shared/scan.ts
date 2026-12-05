import type { ExtractorReport, FileRecord, OrganizerReport, ScanResult } from './types'

/**
 * Turn the JSON an external tool wrote (extractor or organizer) into a ScanResult.
 * Checks only what the UI relies on, so a malformed file fails here with a clear message
 * instead of crashing a React component later.
 */
export function parseScanOutput(raw: unknown, folder: string, source: string): ScanResult {
  if (!isObj(raw) || !Array.isArray(raw.records)) throw new Error('Scan output has no "records" array.')

  const records = raw.records.map((r, i): FileRecord => {
    if (!isObj(r) || typeof r.id !== 'string' || typeof r.path !== 'string' || !Array.isArray(r.items)) {
      throw new Error(`Scan output record ${i} is missing id, path or items.`)
    }
    for (const it of r.items) {
      if (!isObj(it) || typeof it.id !== 'string' || !/^\d{4}-\d{2}-\d{2}$/.test(String(it.date)) || !Array.isArray(it.sources)) {
        throw new Error(`Scan output record ${r.path} has an item without id, YYYY-MM-DD date or sources.`)
      }
    }
    return r as unknown as FileRecord
  })

  return {
    // The tool reports the root as it was passed on its command line; the UI wants the folder the user picked.
    root: folder,
    scanned_at: typeof raw.scanned_at === 'string' ? raw.scanned_at : undefined,
    records,
    source,
    report: parseReport(raw._extractor),
    organizerReport: parseOrganizerReport(raw._organizer)
  }
}

const strings = (v: unknown) => (Array.isArray(v) ? v.map(String) : [])
const unique = (v: unknown) => [...new Set(strings(v))]

function parseOrganizerReport(r: unknown): OrganizerReport | undefined {
  if (!isObj(r)) return undefined
  return {
    mode: typeof r.mode === 'string' ? r.mode : undefined,
    warnings: strings(r.warnings),
    // Unlike the extractor, the organizer reports a count here and the file names in claude_files.
    claude_calls: typeof r.claude_calls === 'number' ? r.claude_calls : 0,
    claude_files: unique(r.claude_files),
    local_files: unique(r.local_files),
    escalated: escalations(r.escalated)
  }
}

function escalations(v: unknown): { file: string; reason: string }[] {
  return Array.isArray(v) ? v.filter(isObj).map((e) => ({ file: String(e.file ?? ''), reason: String(e.reason ?? '') })) : []
}

function parseReport(r: unknown): ExtractorReport | undefined {
  if (!isObj(r)) return undefined
  const escalated = escalations(r.escalated)
  return {
    mode: typeof r.mode === 'string' ? r.mode : undefined,
    warnings: strings(r.warnings),
    unscheduled: strings(r.unscheduled),
    dropped_ungrounded: strings(r.dropped_ungrounded),
    // The extractor appends a path once per model call, so one file can appear several times.
    claude_calls: unique(r.claude_calls),
    local_calls: unique(r.local_calls),
    escalated
  }
}

function isObj(v: unknown): v is Record<string, unknown> {
  return typeof v === 'object' && v !== null && !Array.isArray(v)
}
