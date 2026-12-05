import { describe, expect, it } from 'vitest'
import { parseScanOutput } from './scan'

const item = { id: 'i1', type: 'deadline', text: 'HW 1', date: '2026-09-04', sources: ['a.txt'] }
const record = {
  id: 'f1', path: 'a.txt', class: 'CSCI498', proposed_name: null, proposed_folder: null,
  confidence: 0.9, needs_user: false, items: [item]
}

describe('parseScanOutput', () => {
  it('uses the picked folder as root and keeps records', () => {
    const res = parseScanOutput({ root: 'relative\\path', records: [record] }, 'C:/Semester', 'extractor, rules mode')
    expect(res.root).toBe('C:/Semester')
    expect(res.records[0].items[0].id).toBe('i1')
    expect(res.source).toBe('extractor, rules mode')
    expect(res.report).toBeUndefined()
  })

  it('maps the _extractor key to report', () => {
    const res = parseScanOutput(
      { records: [], _extractor: { mode: 'rules', warnings: ['w'], unscheduled: ['u'] } },
      '/x',
      's'
    )
    expect(res.report).toEqual({
      mode: 'rules', warnings: ['w'], unscheduled: ['u'], dropped_ungrounded: [], claude_calls: [], local_calls: [], escalated: []
    })
  })

  it('reads which files went to which model, deduplicated', () => {
    const res = parseScanOutput(
      {
        records: [],
        _extractor: {
          mode: 'auto',
          claude_calls: ['a.pdf', 'a.pdf', 'b.txt'],
          local_calls: ['b.txt', 'c.txt', 'b.txt'],
          escalated: [{ file: 'b.txt', reason: 'local model failed (timeout)' }, 'junk']
        },
        _organizer: { mode: 'hybrid', claude_calls: 2, warnings: [] }
      },
      '/x',
      's'
    )
    expect(res.report?.claude_calls).toEqual(['a.pdf', 'b.txt'])
    expect(res.report?.local_calls).toEqual(['b.txt', 'c.txt'])
    expect(res.report?.escalated).toEqual([{ file: 'b.txt', reason: 'local model failed (timeout)' }])
    expect(res.organizerReport).toEqual({
      mode: 'hybrid', warnings: [], claude_calls: 2, claude_files: [], local_files: [], escalated: []
    })
  })

  it("reads the organizer's file lists, deduplicated", () => {
    const res = parseScanOutput(
      {
        records: [],
        _organizer: {
          mode: 'auto',
          claude_calls: 2,
          claude_files: ['x.pdf', 'x.pdf', 'y.docx'],
          local_files: ['y.docx', 'z.txt'],
          escalated: [{ file: 'y.docx', reason: 'local answer unusable' }, 7],
          warnings: []
        }
      },
      '/x',
      's'
    )
    expect(res.organizerReport).toEqual({
      mode: 'auto',
      warnings: [],
      claude_calls: 2,
      claude_files: ['x.pdf', 'y.docx'],
      local_files: ['y.docx', 'z.txt'],
      escalated: [{ file: 'y.docx', reason: 'local answer unusable' }]
    })
  })

  it('rejects output without records', () => {
    expect(() => parseScanOutput({ root: '/x' }, '/x', 's')).toThrow(/records/)
    expect(() => parseScanOutput(null, '/x', 's')).toThrow(/records/)
  })

  it('rejects a record missing items', () => {
    expect(() => parseScanOutput({ records: [{ id: 'f1', path: 'a.txt' }] }, '/x', 's')).toThrow(/record 0/)
  })

  it('rejects an item with a non-ISO date', () => {
    const bad = { ...record, items: [{ ...item, date: 'Nov 12' }] }
    expect(() => parseScanOutput({ records: [bad] }, '/x', 's')).toThrow(/a.txt/)
  })
})
