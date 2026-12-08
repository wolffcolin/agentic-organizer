import { describe, expect, it } from 'vitest'
import { combineScans } from './combine'
import { buildApprovedPlan, defaultChecked, flattenItems, proposedPath } from './plan'
import type { FileRecord, Item, ScanResult } from './types'

const hw4: Item = { id: 'fB-hw4', type: 'deadline', text: 'HW 4', date: '2026-11-12', sources: ['DSCI475/syllabus.txt'] }

function rec(id: string, path: string, over: Partial<FileRecord> = {}): FileRecord {
  return {
    id, path, class: null, proposed_name: null, proposed_folder: null,
    confidence: 0.5, needs_user: false, items: [], ...over
  }
}

const organizer: ScanResult = {
  root: 'relative', scanned_at: '2026-12-01T10:00:00+00:00', source: 'organizer, rules mode',
  organizerReport: { mode: 'rules', warnings: ['renamed collision'], claude_calls: 0, claude_files: [], local_files: [], escalated: [] },
  records: [
    rec('fA', 'Lecture7.pdf', { class: 'CSCI575', proposed_name: 'CSCI575_Lec07.pdf', proposed_folder: 'CSCI575/LectureNotes', confidence: 0.96, summary: 'org A' }),
    rec('fB', 'DSCI475/syllabus.txt', { class: 'DSCI475', proposed_name: 'DSCI475_Syllabus.txt', proposed_folder: 'DSCI475', confidence: 0.9, summary: 'org B' }),
    rec('fC', 'img1099.png', { needs_user: true, confidence: 0, question: 'Which class?' }),
    rec('fD', 'notes.txt', { needs_user: true, confidence: 0.3, question: 'Which class is notes.txt from?' })
  ]
}

const extractor: ScanResult = {
  root: 'relative', scanned_at: '2026-12-01T10:00:05+00:00', source: 'extractor, rules mode',
  report: {
    mode: 'rules', warnings: [], unscheduled: ['notes.txt: read ch. 3'], dropped_ungrounded: [],
    claude_calls: [], local_calls: [], escalated: []
  },
  records: [
    rec('fB', 'DSCI475/syllabus.txt', { class: 'DSCI475', confidence: 0.9, summary: 'ext B', items: [hw4] }),
    rec('fD', 'notes.txt', { class: 'CSCI498', confidence: 0.65, summary: 'ext D' }),
    rec('fZ', 'canvas.ics#CSCI561', { class: 'CSCI561', confidence: 1, items: [{ ...hw4, id: 'fZ-p1', text: 'Project 1', sources: ['canvas.ics#CSCI561'] }] })
  ]
}

describe('combineScans', () => {
  const out = combineScans('C:/Semester', organizer, extractor)
  const byId = Object.fromEntries(out.records.map((r) => [r.id, r]))

  it('joins by id: file fields from the organizer, items from the extractor', () => {
    expect(byId.fB).toMatchObject({
      proposed_name: 'DSCI475_Syllabus.txt', proposed_folder: 'DSCI475', confidence: 0.9, summary: 'org B', items: [hw4]
    })
  })

  it('keeps records only one side has, organizer order first', () => {
    expect(out.records.map((r) => r.id)).toEqual(['fA', 'fB', 'fC', 'fD', 'fZ'])
    expect(byId.fC.needs_user).toBe(true)
    expect(byId.fZ.items).toHaveLength(1)
  })

  it('keeps the extractor class when the organizer has none, but still asks and never moves', () => {
    expect(byId.fD.class).toBe('CSCI498')
    expect(byId.fD.needs_user).toBe(true)
    expect(byId.fD.question).toMatch(/Which class/)
    expect(proposedPath(byId.fD)).toBeNull()
  })

  it('prefers the organizer class when both have one', () => {
    const o = { ...organizer, records: [rec('fB', 'DSCI475/syllabus.txt', { class: 'DSCI475' })] }
    const e = { ...extractor, records: [rec('fB', 'DSCI475/syllabus.txt', { class: 'CSCI498' })] }
    expect(combineScans('/x', o, e).records[0].class).toBe('DSCI475')
  })

  it('carries both reports, the folder as root, the later timestamp and both sources', () => {
    expect(out.root).toBe('C:/Semester')
    expect(out.report?.unscheduled).toEqual(['notes.txt: read ch. 3'])
    expect(out.organizerReport?.warnings).toEqual(['renamed collision'])
    expect(out.scanned_at).toBe('2026-12-01T10:00:05+00:00')
    expect(out.source).toBe('organizer, rules mode + extractor, rules mode')
    expect(out.warnings).toBeUndefined()
  })

  it('works with only one side and keeps the reason', () => {
    const onlyExt = combineScans('/x', null, extractor, ['Organizer failed: boom'])
    expect(onlyExt.records.map((r) => r.id)).toEqual(['fB', 'fD', 'fZ'])
    expect(onlyExt.warnings).toEqual(['Organizer failed: boom'])
    expect(onlyExt.source).toBe('extractor, rules mode')

    const onlyOrg = combineScans('/x', organizer, null, ['Extractor failed: boom'])
    expect(flattenItems(onlyOrg.records)).toEqual([])
    expect(onlyOrg.records).toHaveLength(4)
  })

  it("keeps each tool's own scan warnings (e.g. local model not ready)", () => {
    const e = { ...extractor, warnings: ['Ollama is not installed'] }
    expect(combineScans('/x', organizer, e, ['Organizer slow']).warnings).toEqual(['Organizer slow', 'Ollama is not installed'])
  })

  it('throws when both sides are missing', () => {
    expect(() => combineScans('/x', null, null)).toThrow(/Neither/)
  })

  it('warns when the same id has different paths', () => {
    const e = { ...extractor, records: [rec('fA', 'other.pdf')] }
    expect(combineScans('/x', organizer, e).warnings?.[0]).toMatch(/disagree.*fA/)
  })

  it('feeds the approved plan: moves from organizer records, item ids from extractor items', () => {
    const plan = buildApprovedPlan(out.root, out.records, defaultChecked(out.records))
    expect(plan.approved_moves.map((m) => m.id)).toEqual(['fA', 'fB'])
    expect(plan.approved_item_ids).toEqual(['fB-hw4', 'fZ-p1'])
  })
})
