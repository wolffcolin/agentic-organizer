import { describe, expect, it } from 'vitest'
import { privacySummary } from './privacy'
import type { ExtractorReport, OrganizerReport, ScanResult } from './types'

const report = (over: Partial<ExtractorReport> = {}): ExtractorReport => ({
  mode: 'rules', warnings: [], unscheduled: [], dropped_ungrounded: [], claude_calls: [], local_calls: [], escalated: [], ...over
})
const orgReport = (over: Partial<OrganizerReport> = {}): OrganizerReport => ({
  mode: 'hybrid', warnings: [], claude_calls: 0, claude_files: [], local_files: [], escalated: [], ...over
})
const scan = (over: Partial<ScanResult> = {}): ScanResult => ({ root: '/x', records: [], ...over })

describe('privacySummary', () => {
  it('is null for scans without reports (mock data)', () => {
    expect(privacySummary(scan())).toBeNull()
  })

  it('stays local in rules mode and with the local model', () => {
    const p = privacySummary(scan({ report: report({ local_calls: ['a.txt', 'b.txt'] }) }))!
    expect(p.stayedLocal).toBe(true)
    expect(p.readLocally).toEqual(['a.txt', 'b.txt'])
    expect(p.sentToClaude).toEqual([])
  })

  it('lists files sent to Claude with the escalation reason', () => {
    const p = privacySummary(
      scan({
        report: report({
          claude_calls: ['grid.pdf', 'notes.txt'],
          escalated: [{ file: 'notes.txt', reason: '2 local item(s) failed the ground check' }]
        })
      })
    )!
    expect(p.stayedLocal).toBe(false)
    expect(p.sentToClaude).toEqual([
      { file: 'grid.pdf' },
      { file: 'notes.txt', reason: '2 local item(s) failed the ground check' }
    ])
  })

  it('counts an escalated file as sent even if the Claude call failed', () => {
    const p = privacySummary(scan({ report: report({ escalated: [{ file: 'a.txt', reason: 'local model failed' }] }) }))!
    expect(p.stayedLocal).toBe(false)
    expect(p.sentToClaude).toEqual([{ file: 'a.txt', reason: 'local model failed' }])
  })

  it("lists the organizer's files sent to Claude, with the escalation reason", () => {
    const p = privacySummary(
      scan({
        organizerReport: orgReport({
          claude_calls: 2,
          claude_files: ['x.pdf', 'y.docx'],
          escalated: [{ file: 'y.docx', reason: 'local answer unusable' }]
        })
      })
    )!
    expect(p.stayedLocal).toBe(false)
    expect(p.organizerSentToClaude).toEqual([{ file: 'x.pdf' }, { file: 'y.docx', reason: 'local answer unusable' }])
    expect(p.organizerUnnamed).toBe(0)
    expect(p.sentToClaude).toEqual([])
  })

  it('falls back to the count when the organizer gives no file names', () => {
    const p = privacySummary(scan({ organizerReport: orgReport({ claude_calls: 3 }) }))!
    expect(p.stayedLocal).toBe(false)
    expect(p.organizerSentToClaude).toEqual([])
    expect(p.organizerUnnamed).toBe(3)
  })

  it('merges local-model files from both tools', () => {
    const p = privacySummary(
      scan({ report: report({ local_calls: ['a.txt', 'b.txt'] }), organizerReport: orgReport({ local_files: ['b.txt', 'c.pdf'] }) })
    )!
    expect(p.stayedLocal).toBe(true)
    expect(p.readLocally).toEqual(['a.txt', 'b.txt', 'c.pdf'])
  })
})
