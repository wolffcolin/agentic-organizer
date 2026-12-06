import { app } from 'electron'
import { mkdir, writeFile } from 'fs/promises'
import { join, resolve } from 'path'
import sample from '../../../shared/examples/sample-records.json'
import { combineScans } from '../shared/combine'
import type { ApplyResult, ApprovedPlan, ScanResult } from '../shared/types'
import { EXTRACTOR_MODES, prepareLocalModel, runExtractor, type ExtractorOptions } from './extractor'
import { applyPlan, ORGANIZER_MODES, prepareOrganizerLocalModel, runOrganizer, undoLast, type OrganizerOptions } from './organizer'

/** Everything the UI needs from the Organizer/Extractor/Executor. Picked by ORGANIZER_BACKEND (see createBackend). */
export interface Backend {
  scan(folder: string): Promise<ScanResult>
  apply(plan: ApprovedPlan): Promise<ApplyResult>
  /** Undo the newest apply in `folder`. */
  undo(folder: string): Promise<ApplyResult>
  /** Called once when the app opens, so the first scan is fast (e.g. start the local model). Never throws. */
  warmUp?(): Promise<void>
}

/** Returns synthetic records. Never touches the user's files. */
export class MockBackend implements Backend {
  protected label = 'Mock backend'

  async scan(folder: string): Promise<ScanResult> {
    await new Promise((r) => setTimeout(r, 400)) // feel like a real scan
    return { ...(sample as ScanResult), root: folder, source: 'sample data' }
  }

  /** Record the approved plan so it can be inspected, but move nothing. */
  async apply(plan: ApprovedPlan): Promise<ApplyResult> {
    const out = await savePlan(plan)
    return {
      ok: true,
      moved: 0,
      message: `${this.label}: ${plan.approved_moves.length} move(s) and ${plan.approved_item_ids.length} item(s) approved, written to ${out}. No files were changed.`
    }
  }

  async undo(_folder: string): Promise<ApplyResult> {
    return { ok: true, moved: 0, message: `${this.label}: nothing to undo.` }
  }
}

/** Keep the latest approved plan in the app's data folder, for inspection and debugging. */
async function savePlan(plan: ApprovedPlan): Promise<string> {
  const dir = app.getPath('userData')
  await mkdir(dir, { recursive: true })
  const out = join(dir, 'approved-plan.json')
  await writeFile(out, JSON.stringify(plan, null, 2), 'utf8')
  return out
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

  async warmUp(): Promise<void> {
    await prepareLocalModel(this.opts)
  }
}

/**
 * Amari's organizer (renames/moves) and Colin's extractor (deadlines), run side by side on the same folder
 * and combined by record id. If one of them fails, the other's records are still shown with a warning.
 * Apply and undo go through the organizer's executor, the only part that moves files.
 */
export class RealBackend implements Backend {
  constructor(
    private org: OrganizerOptions,
    private ext: ExtractorOptions
  ) {}

  async apply(plan: ApprovedPlan): Promise<ApplyResult> {
    await savePlan(plan)
    if (plan.approved_moves.length === 0) {
      return { ok: true, moved: 0, message: `No file changes approved; ${plan.approved_item_ids.length} item(s) kept in the plan.` }
    }
    return applyPlan(plan, this.org)
  }

  async undo(folder: string): Promise<ApplyResult> {
    return undoLast(folder, this.org)
  }

  async scan(folder: string): Promise<ScanResult> {
    const [o, e] = await Promise.allSettled([runOrganizer(folder, this.org), runExtractor(folder, this.ext)])
    const warnings: string[] = []
    if (o.status === 'rejected') warnings.push(`No renames or moves: ${errMsg(o.reason)}`)
    if (e.status === 'rejected') warnings.push(`No deadlines: ${errMsg(e.reason)}`)
    if (o.status === 'rejected' && e.status === 'rejected') throw new Error(warnings.join(' '))
    return combineScans(
      folder,
      o.status === 'fulfilled' ? o.value : null,
      e.status === 'fulfilled' ? e.value : null,
      warnings
    )
  }

  async warmUp(): Promise<void> {
    // Both share one in-flight `orgllm up`, so this starts the model at most once.
    await Promise.all([prepareLocalModel(this.ext), prepareOrganizerLocalModel(this.org)])
  }
}

function errMsg(e: unknown): string {
  return e instanceof Error ? e.message : String(e)
}

function pickMode<T extends string>(envVar: string, modes: readonly T[]): T {
  const mode = process.env[envVar] ?? 'rules'
  if (!(modes as readonly string[]).includes(mode)) {
    throw new Error(`${envVar} must be one of ${modes.join(', ')}, got "${mode}".`)
  }
  return mode as T
}

/**
 * ORGANIZER_BACKEND = mock (default) | extractor | real
 * Extractor: EXTRACTOR_DIR (default ../extractor), EXTRACTOR_PYTHON, EXTRACTOR_MODE (rules|local|hybrid-local|hybrid|claude|auto, default rules).
 * Organizer (real only): ORGANIZER_DIR (default ../organizer), ORGANIZER_PYTHON, ORGANIZER_MODE (rules|hybrid-local|hybrid|auto, default rules).
 */
export function createBackend(): Backend {
  const repo = resolve(app.getAppPath(), '..')
  const ext = (): ExtractorOptions => ({
    extractorDir: process.env.EXTRACTOR_DIR ?? join(repo, 'extractor'),
    mode: pickMode('EXTRACTOR_MODE', EXTRACTOR_MODES)
  })
  switch (process.env.ORGANIZER_BACKEND ?? 'mock') {
    case 'mock':
      return new MockBackend()
    case 'extractor':
      return new ExtractorBackend(ext())
    case 'real':
      return new RealBackend(
        { organizerDir: process.env.ORGANIZER_DIR ?? join(repo, 'organizer'), mode: pickMode('ORGANIZER_MODE', ORGANIZER_MODES) },
        ext()
      )
    default:
      throw new Error(`Unknown ORGANIZER_BACKEND "${process.env.ORGANIZER_BACKEND}". Use mock, extractor or real.`)
  }
}
