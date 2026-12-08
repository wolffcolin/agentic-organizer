import { existsSync } from 'fs'
import { cp, mkdtemp, readdir, readFile, rm } from 'fs/promises'
import { tmpdir } from 'os'
import { join, resolve } from 'path'
import { afterEach, beforeEach, describe, expect, it } from 'vitest'
import { buildApprovedPlan, defaultChecked } from '../shared/plan'
import { applyPlan, findOrganizerPython, parseApplyResult, runOrganizer, undoLast } from './organizer'

describe('parseApplyResult', () => {
  it('keeps ok, moved and message and drops the extras', () => {
    expect(parseApplyResult({ ok: true, moved: 2, message: 'Moved 2 file(s).', log: '/x/.organizer/u.json' })).toEqual({
      ok: true,
      moved: 2,
      message: 'Moved 2 file(s).'
    })
  })

  it('treats a missing count as 0', () => {
    expect(parseApplyResult({ ok: false, message: 'Nothing was changed: x' })).toEqual({
      ok: false,
      moved: 0,
      message: 'Nothing was changed: x'
    })
  })

  it('rejects anything else', () => {
    expect(() => parseApplyResult(null)).toThrow(/unexpected/)
    expect(() => parseApplyResult({ moved: 1 })).toThrow(/unexpected/)
  })
})

describe('applyPlan without the organizer', () => {
  it('says where it looked', async () => {
    const plan = { root: '/x', approved_moves: [{ id: 'f1', from: 'a', to: 'b' }], rejected_ids: [], approved_item_ids: [] }
    await expect(applyPlan(plan, { organizerDir: join(tmpdir(), 'no-organizer-here') })).rejects.toThrow(/ORGANIZER_DIR/)
  })
})

// Integration: Amari's executor on a copy of the extractor's fixtures. Skipped unless the organizer has its venv.
// ORGANIZER_DIR points at an organizer checkout until it is on main.
const repo = resolve(__dirname, '../../..')
const organizerDir = process.env.ORGANIZER_DIR ?? join(repo, 'organizer')
const fixtures = join(repo, 'extractor', 'tests', 'fixtures', 'semester')
const ready = findOrganizerPython(organizerDir).includes('.venv') && existsSync(fixtures)

async function listFiles(dir: string, base = ''): Promise<string[]> {
  const out: string[] = []
  for (const e of await readdir(join(dir, base), { withFileTypes: true })) {
    const rel = base ? `${base}/${e.name}` : e.name
    if (e.isDirectory()) {
      if (e.name !== '.organizer') out.push(...(await listFiles(dir, rel)))
    } else out.push(rel)
  }
  return out.sort()
}

describe.skipIf(!ready)('organizer executor on a copy of the fixtures', () => {
  let folder: string
  beforeEach(async () => {
    folder = join(await mkdtemp(join(tmpdir(), 'sfo-exec-')), 'semester')
    await cp(fixtures, folder, { recursive: true })
  })
  afterEach(async () => {
    await rm(resolve(folder, '..'), { recursive: true, force: true })
  })

  it('applies the approved moves, then undo puts every file back unchanged', { timeout: 120_000 }, async () => {
    const before = await listFiles(folder)
    const original = await readFile(join(folder, 'DSCI475', 'syllabus.txt'), 'utf8')
    const scan = await runOrganizer(folder, { organizerDir })
    const plan = buildApprovedPlan(folder, scan.records, defaultChecked(scan.records))
    expect(plan.approved_moves.length).toBeGreaterThan(0)

    const res = await applyPlan(plan, { organizerDir })
    expect(res.ok).toBe(true)
    expect(res.moved).toBe(plan.approved_moves.length)
    const after = await listFiles(folder)
    for (const m of plan.approved_moves) {
      expect(after).toContain(m.to)
      expect(after).not.toContain(m.from)
    }
    expect(existsSync(join(folder, '.organizer'))).toBe(true)

    const back = await undoLast(folder, { organizerDir })
    expect(back.ok).toBe(true)
    expect(back.moved).toBe(plan.approved_moves.length)
    expect(await listFiles(folder)).toEqual(before)
    expect(await readFile(join(folder, 'DSCI475', 'syllabus.txt'), 'utf8')).toBe(original)

    // A second undo has nothing left to do.
    expect(await undoLast(folder, { organizerDir })).toMatchObject({ ok: true, moved: 0 })
  })

  it('moves nothing when one move in the plan is bad, and reports why', { timeout: 120_000 }, async () => {
    const before = await listFiles(folder)
    const plan = {
      root: folder,
      approved_moves: [
        { id: 'ok', from: 'CSCI498/syllabus.txt', to: 'CSCI498/CSCI498_Syllabus.txt' },
        { id: 'bad', from: 'CSCI498/missing.txt', to: 'CSCI498/x.txt' }
      ],
      rejected_ids: [],
      approved_item_ids: []
    }
    const res = await applyPlan(plan, { organizerDir })
    expect(res.ok).toBe(false)
    expect(res.moved).toBe(0)
    expect(res.message).toMatch(/Nothing was changed/)
    expect(await listFiles(folder)).toEqual(before)
  })
})
