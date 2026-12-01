import { app } from 'electron'
import { mkdir, writeFile } from 'fs/promises'
import { join, resolve } from 'path'
import sample from '../../../shared/examples/sample-records.json'
import type { ApplyResult, ApprovedPlan, ScanResult } from '../shared/types'
import { EXTRACTOR_MODES, runExtractor, type ExtractorMode, type ExtractorOptions } from './extractor'

/**
 * Everything the UI needs from the Organizer/Extractor/Executor.
 * Swap MockBackend for RealBackend once teammates' CLI is ready.
 */
export interface Backend {
  scan(folder: string): Promise<ScanResult>
  apply(plan: ApprovedPlan): Promise<ApplyResult>
  undo(): Promise<ApplyResult>
}

/** Returns synthetic records. Never touches the user's files. */
export class MockBackend implements Backend {
  protected label = 'Mock backend'

  async scan(folder: string): Promise<ScanResult> {
    await new Promise((r) => setTimeout(r, 400)) // feel like a real scan
    return { ...(sample as ScanResult), root: folder, source: 'sample data' }
  }

  /** No executor yet: record the approved plan so it can be inspected, but move nothing. */
  async apply(plan: ApprovedPlan): Promise<ApplyResult> {
    const dir = app.getPath('userData')
    await mkdir(dir, { recursive: true })
    const out = join(dir, 'approved-plan.json')
    await writeFile(out, JSON.stringify(plan, null, 2), 'utf8')
    return {
      ok: true,
      moved: 0,
      message: `${this.label}: ${plan.approved_moves.length} move(s) and ${plan.approved_item_ids.length} item(s) approved, written to ${out}. No files were changed.`
    }
  }

  async undo(): Promise<ApplyResult> {
    return { ok: true, moved: 0, message: `${this.label}: nothing to undo.` }
  }
}

/**
 * Real deadlines from Colin's extractor; no file moves until the organizer exists.
 * Apply still only records the plan (inherited from MockBackend).
 */
export class ExtractorBackend extends MockBackend {
  protected label = 'Extractor backend'

  constructor(private opts: ExtractorOptions) {
    super()
  }

  async scan(folder: string): Promise<ScanResult> {
    return runExtractor(folder, this.opts)
  }
}

/**
 * TODO(week of Nov 16): spawn the organizer agent (Docker) and executor via child_process.
 * Proposed CLI contract to agree with Amari/Colin:
 *   organizer scan <folder> --out <records.json>
 *   executor apply <approved-plan.json>
 *   executor undo
 */
export class RealBackend implements Backend {
  async scan(): Promise<ScanResult> {
    throw new Error('Real backend not wired yet. Waiting on the organizer CLI.')
  }
  async apply(): Promise<ApplyResult> {
    throw new Error('Real backend not wired yet. Waiting on the executor CLI.')
  }
  async undo(): Promise<ApplyResult> {
    throw new Error('Real backend not wired yet. Waiting on the executor CLI.')
  }
}

/**
 * ORGANIZER_BACKEND = mock (default) | extractor | real
 * For extractor: EXTRACTOR_DIR (default ../extractor), EXTRACTOR_PYTHON, EXTRACTOR_MODE (rules|hybrid|claude, default rules).
 */
export function createBackend(): Backend {
  switch (process.env.ORGANIZER_BACKEND ?? 'mock') {
    case 'mock':
      return new MockBackend()
    case 'extractor': {
      const mode = process.env.EXTRACTOR_MODE ?? 'rules'
      if (!(EXTRACTOR_MODES as readonly string[]).includes(mode)) {
        throw new Error(`EXTRACTOR_MODE must be one of ${EXTRACTOR_MODES.join(', ')}, got "${mode}".`)
      }
      return new ExtractorBackend({
        extractorDir: process.env.EXTRACTOR_DIR ?? resolve(app.getAppPath(), '..', 'extractor'),
        mode: mode as ExtractorMode
      })
    }
    case 'real':
      return new RealBackend()
    default:
      throw new Error(`Unknown ORGANIZER_BACKEND "${process.env.ORGANIZER_BACKEND}". Use mock, extractor or real.`)
  }
}
