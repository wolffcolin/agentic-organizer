import { existsSync, readFileSync } from 'fs'
import { join, resolve } from 'path'
import { describe, expect, it } from 'vitest'
import { flattenItems } from '../shared/plan'
import { groupByWeek } from '../shared/weeks'
import { EXTRACTOR_MODES, findPython, runExtractor } from './extractor'

// Integration test: runs Colin's extractor (rules mode, offline) on its committed synthetic fixtures.
// Skipped unless the extractor's venv exists: cd extractor && python -m venv .venv && pip install -r requirements.txt
const extractorDir = resolve(__dirname, '../../../extractor')
const fixtures = join(extractorDir, 'tests', 'fixtures', 'semester')
const hasPython = findPython(extractorDir).includes('.venv')

describe.skipIf(!hasPython || !existsSync(fixtures))('runExtractor (real extractor on fixtures)', () => {
  it('feeds the preview and weekly view', { timeout: 60_000 }, async () => {
    const res = await runExtractor(fixtures, { extractorDir, mode: 'rules' })
    expect(res.root).toBe(fixtures)
    expect(res.source).toBe('extractor, rules mode')
    expect(res.report?.mode).toBe('rules')

    const items = flattenItems(res.records)
    const find = (cls: string, text: string) => items.find((i) => i.class === cls && i.text.toLowerCase().includes(text))

    // Example 2: syllabus deadlines.
    expect(find('CSCI498', 'midterm')?.date).toBe('2026-10-14')
    expect(find('CSCI498', 'final')?.date).toBe('2026-12-10')

    // Example 3: to-do buried in notes lands before the midterm.
    const study = find('CSCI498', 'study ch. 7')
    expect(study).toBeDefined()
    expect(study!.date < '2026-10-14').toBe(true)

    // Example 5: the announcement wins, both files cited, shown once.
    const hw4 = items.filter((i) => i.class === 'DSCI475' && i.text === 'HW 4')
    expect(hw4).toHaveLength(1)
    expect(hw4[0].date).toBe('2026-11-12')
    expect(hw4[0].sources).toEqual(expect.arrayContaining(['DSCI475/syllabus.txt', 'DSCI475/announcement_nov8.txt']))

    // Planner criterion: it lands in the week of Mon Nov 9, and every source is a file under the scanned root.
    const week = groupByWeek(items).find((w) => w.items.some((i) => i.id === hw4[0].id))
    expect(week?.start).toBe('2026-11-09')
    for (const it of items) for (const s of it.sources) expect(existsSync(join(fixtures, s))).toBe(true)
  })

  it('surfaces the extractor error when it exits non-zero', { timeout: 60_000 }, async () => {
    await expect(runExtractor(join(extractorDir, 'extractor', '__pycache__-missing'), { extractorDir })).rejects.toThrow(
      /Extractor failed/
    )
  })
})

describe('EXTRACTOR_MODES', () => {
  it('matches the extractor CLI (extractor/router.py MODES)', () => {
    const src = readFileSync(join(extractorDir, 'extractor', 'router.py'), 'utf8')
    const tuple = /^MODES\s*=\s*\(([^)]*)\)/m.exec(src)?.[1] ?? ''
    const modes = [...tuple.matchAll(/"([^"]+)"/g)].map((m) => m[1])
    expect([...EXTRACTOR_MODES].sort()).toEqual(modes.sort())
  })
})

describe('runExtractor setup errors', () => {
  it('explains a missing extractor directory', async () => {
    await expect(runExtractor('.', { extractorDir: resolve('does-not-exist') })).rejects.toThrow(/EXTRACTOR_DIR/)
  })
})
