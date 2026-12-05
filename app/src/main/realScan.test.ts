import { existsSync } from 'fs'
import { join, resolve } from 'path'
import { describe, expect, it } from 'vitest'
import { combineScans } from '../shared/combine'
import { buildApprovedPlan, defaultChecked, flattenItems, proposedPath } from '../shared/plan'
import { findPython } from './extractor'
import { findOrganizerPython, runOrganizer } from './organizer'
import { runExtractor } from './extractor'

// Integration test: Amari's organizer and Colin's extractor (both rules mode, offline) on the extractor's
// synthetic fixtures, combined the way the `real` backend does it.
// Skipped unless both parts have their venv. ORGANIZER_DIR points at an organizer checkout until it is on main.
const repo = resolve(__dirname, '../../..')
const extractorDir = join(repo, 'extractor')
const organizerDir = process.env.ORGANIZER_DIR ?? join(repo, 'organizer')
const fixtures = join(extractorDir, 'tests', 'fixtures', 'semester')
const ready =
  findPython(extractorDir).includes('.venv') && findOrganizerPython(organizerDir).includes('.venv') && existsSync(fixtures)

describe.skipIf(!ready)('organizer + extractor on fixtures', () => {
  it('combines into records with both moves and deadlines', { timeout: 120_000 }, async () => {
    const [org, ext] = await Promise.all([
      runOrganizer(fixtures, { organizerDir }),
      runExtractor(fixtures, { extractorDir })
    ])
    const out = combineScans(fixtures, org, ext)

    // Same id formula on both sides: every file the extractor saw joins an organizer record.
    const orgIds = new Set(org.records.map((r) => r.id))
    for (const r of ext.records) expect(orgIds.has(r.id)).toBe(true)
    expect(out.records).toHaveLength(org.records.length)
    expect(out.warnings).toBeUndefined()

    // The DSCI 475 syllabus carries the organizer's proposal and the extractor's resolved HW 4.
    const syl = out.records.find((r) => r.path === 'DSCI475/syllabus.txt')!
    expect(syl.class).toBe('DSCI475')
    expect(syl.proposed_name).toBeTruthy()
    const hw4 = flattenItems(out.records).filter((i) => i.class === 'DSCI475' && i.text === 'HW 4')
    expect(hw4).toHaveLength(1)
    expect(hw4[0].date).toBe('2026-11-12')

    // The plan has real moves (from the organizer) and real item ids (from the extractor).
    const plan = buildApprovedPlan(out.root, out.records, defaultChecked(out.records))
    expect(plan.approved_moves.length).toBeGreaterThan(0)
    expect(plan.approved_item_ids).toContain(hw4[0].id)
    for (const m of plan.approved_moves) expect(m.to).toBe(proposedPath(out.records.find((r) => r.id === m.id)!))
  })
})
