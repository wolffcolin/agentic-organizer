import { describe, expect, it } from 'vitest'
import { privacySummary } from './privacy'
import type { ExtractorReport, ScanResult } from './types'

const report = (over: Partial<ExtractorReport> = {}): ExtractorReport => ({
  mode: 'rules', warnings: [], unscheduled: [], dropped_ungrounded: [], claude_calls: [], local_calls: [], escalated: [], ...over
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

  it("includes the organizer's Claude calls", () => {
    const p = privacySummary(scan({ organizerReport: { mode: 'hybrid', warnings: [], claude_calls: 3 } }))!
    expect(p.stayedLocal).toBe(false)
    expect(p.organizerClaudeFiles).toBe(3)
  })
})
