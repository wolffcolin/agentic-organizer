import { mkdtemp, rm, writeFile } from 'fs/promises'
import { tmpdir } from 'os'
import { join } from 'path'
import { parseScanOutput } from '../shared/scan'
import type { ApplyResult, ApprovedPlan, ScanResult } from '../shared/types'
import { ensureLocalModel, LOCAL_MODEL_MODES } from './localModel'
import { findPython as findToolPython, runPythonJson, runPythonStdoutJson, type PythonTool } from './pythonTool'

/** Same names as the organizer CLI's `scan --mode` choices (organizer/organizer/scan.py TIERS_FOR_MODE). */
export const ORGANIZER_MODES = ['rules', 'hybrid-local', 'hybrid', 'auto'] as const
export type OrganizerMode = (typeof ORGANIZER_MODES)[number]

/** Modes in which no file text leaves the machine. */
export const PRIVATE_ORGANIZER_MODES: readonly OrganizerMode[] = ['rules', 'hybrid-local']

export interface OrganizerOptions {
  /** The repo's organizer/ directory (the one containing the `organizer` Python package). */
  organizerDir: string
  python?: string
  /**
   * Files the rules are unsure about (confidence below 0.80) get a model's second opinion:
   * rules: none, offline (default). hybrid-local: the local model; nothing leaves the machine.
   * hybrid: `claude -p`. auto: the local model first, `claude -p` only when its answer can't be used.
   */
  mode?: OrganizerMode
  timeoutMs?: number
}

export function findOrganizerPython(organizerDir: string): string {
  return findToolPython(organizerDir, 'ORGANIZER_PYTHON')
}

function tool(opts: OrganizerOptions): PythonTool {
  return {
    name: 'Organizer',
    dir: opts.organizerDir,
    module: 'organizer',
    pythonEnv: 'ORGANIZER_PYTHON',
    dirEnv: 'ORGANIZER_DIR',
    python: opts.python
  }
}

/**
 * Start the local model if this mode uses it (shared/orgllm). Never throws. No warning of our own: when the model
 * isn't ready the organizer falls back to the rules' answers and says so in its report's warnings.
 */
export async function prepareOrganizerLocalModel(opts: OrganizerOptions): Promise<void> {
  if (!LOCAL_MODEL_MODES.includes(opts.mode ?? 'rules')) return
  await ensureLocalModel(join(opts.organizerDir, '..'), opts.python ?? findOrganizerPython(opts.organizerDir))
}

/** Run Amari's `python -m organizer scan <folder>` (a read-only dry run) and return its records. */
export async function runOrganizer(folder: string, opts: OrganizerOptions): Promise<ScanResult> {
  const mode = opts.mode ?? 'rules'
  await prepareOrganizerLocalModel(opts)
  const raw = await runPythonJson(tool(opts), ['scan', folder, '--mode', mode], opts.timeoutMs ?? (mode === 'rules' ? 120_000 : 600_000))
  return parseScanOutput(raw, folder, `organizer, ${mode} mode${PRIVATE_ORGANIZER_MODES.includes(mode) ? '' : ', may use Claude'}`)
}

/**
 * Make the approved moves with the organizer's executor (`python -m organizer apply <plan.json>`).
 * The executor checks the whole plan first and moves nothing if any move is unsafe, writes an undo log in
 * <root>/.organizer/ before the first move, never overwrites, and rolls back if a move fails halfway.
 */
export async function applyPlan(plan: ApprovedPlan, opts: OrganizerOptions): Promise<ApplyResult> {
  const tmp = await mkdtemp(join(tmpdir(), 'sfo-plan-'))
  try {
    const file = join(tmp, 'approved-plan.json')
    await writeFile(file, JSON.stringify(plan), 'utf8')
    return parseApplyResult(await runPythonStdoutJson(tool(opts), ['apply', file], opts.timeoutMs ?? 120_000))
  } finally {
    await rm(tmp, { recursive: true, force: true })
  }
}

/** Undo the newest apply in `folder` (`python -m organizer undo <folder>`); checks every restored file's hash. */
export async function undoLast(folder: string, opts: OrganizerOptions): Promise<ApplyResult> {
  return parseApplyResult(await runPythonStdoutJson(tool(opts), ['undo', folder], opts.timeoutMs ?? 120_000))
}

/** The executor's result is {ok, moved, message} plus extras (log, problems) the UI doesn't need. */
export function parseApplyResult(raw: unknown): ApplyResult {
  const r = raw as Record<string, unknown> | null
  if (!r || typeof r.ok !== 'boolean' || typeof r.message !== 'string') {
    throw new Error('The executor returned an unexpected result.')
  }
  return { ok: r.ok, moved: typeof r.moved === 'number' ? r.moved : 0, message: r.message }
}
