import { mkdtemp, rm, writeFile } from 'fs/promises'
import { tmpdir } from 'os'
import { join } from 'path'
import { parseScanOutput } from '../shared/scan'
import type { ApplyResult, ApprovedPlan, ScanResult } from '../shared/types'
import { findPython as findToolPython, runPythonJson, runPythonStdoutJson, type PythonTool } from './pythonTool'

export const ORGANIZER_MODES = ['rules', 'hybrid'] as const
export type OrganizerMode = (typeof ORGANIZER_MODES)[number]

export interface OrganizerOptions {
  /** The repo's organizer/ directory (the one containing the `organizer` Python package). */
  organizerDir: string
  python?: string
  /** rules: offline (default). hybrid: files the rules are unsure about also go to `claude -p`. */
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

/** Run Amari's `python -m organizer scan <folder>` (a read-only dry run) and return its records. */
export async function runOrganizer(folder: string, opts: OrganizerOptions): Promise<ScanResult> {
  const mode = opts.mode ?? 'rules'
  const raw = await runPythonJson(tool(opts), ['scan', folder, '--mode', mode], opts.timeoutMs ?? (mode === 'rules' ? 120_000 : 600_000))
  return parseScanOutput(raw, folder, `organizer, ${mode} mode`)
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
