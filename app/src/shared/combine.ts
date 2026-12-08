import type { FileRecord, ScanResult } from './types'

/**
 * Combine the organizer's and the extractor's scans of one folder into the records the UI shows
 * (team decision 2026-12-01). Both tools give a file the same id ("f" + sha1(relative path)[:8]), so:
 *
 * - file fields (class, proposed_name, proposed_folder, confidence, needs_user, question, summary)
 *   come from the organizer;
 * - items (deadlines, exams, to-dos) come from the extractor;
 * - a record only one tool produced is kept as is (e.g. Canvas feed records exist only in the extractor;
 *   images exist only in the organizer).
 *
 * Exception: when the organizer found no class but the extractor did, the extractor's class is kept, so that
 * file's deadlines still show their course in the weekly view and calendar. The organizer's question stays,
 * and a file with no organizer class is never moved (proposedPath returns null when needs_user is set).
 *
 * Either side may be null when that tool failed or isn't installed; pass the reason in `warnings`.
 */
export function combineScans(
  folder: string,
  organizer: ScanResult | null,
  extractor: ScanResult | null,
  warnings: string[] = []
): ScanResult {
  if (!organizer && !extractor) throw new Error('Neither the organizer nor the extractor produced results.')
  const notes = [...warnings, ...(organizer?.warnings ?? []), ...(extractor?.warnings ?? [])]

  const fromExtractor = new Map<string, FileRecord>()
  for (const r of extractor?.records ?? []) fromExtractor.set(r.id, r)

  const records: FileRecord[] = []
  for (const o of organizer?.records ?? []) {
    const e = fromExtractor.get(o.id)
    if (!e) {
      records.push(o)
      continue
    }
    fromExtractor.delete(o.id)
    if (e.path !== o.path) {
      notes.push(`Organizer and extractor disagree on the path of record ${o.id} ("${o.path}" vs "${e.path}"); combined anyway.`)
    }
    records.push({
      ...o,
      class: o.class ?? e.class,
      summary: o.summary ?? e.summary,
      items: e.items
    })
  }
  // Extractor-only records (Canvas feed courses, files the organizer skipped), in the extractor's order.
  records.push(...fromExtractor.values())

  return {
    root: folder,
    scanned_at: latest(organizer?.scanned_at, extractor?.scanned_at),
    records,
    source: [organizer?.source, extractor?.source].filter(Boolean).join(' + '),
    report: extractor?.report,
    organizerReport: organizer?.organizerReport,
    warnings: notes.length ? notes : undefined
  }
}

function latest(a?: string, b?: string): string | undefined {
  if (!a || !b) return a ?? b
  return a > b ? a : b
}
