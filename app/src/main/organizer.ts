import { parseScanOutput } from '../shared/scan'
import type { ScanResult } from '../shared/types'
import { findPython as findToolPython, runPythonJson } from './pythonTool'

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

/** Run Amari's `python -m organizer scan <folder>` (a read-only dry run) and return its records. */
export async function runOrganizer(folder: string, opts: OrganizerOptions): Promise<ScanResult> {
  const mode = opts.mode ?? 'rules'
  const raw = await runPythonJson(
    {
      name: 'Organizer',
      dir: opts.organizerDir,
      module: 'organizer',
      pythonEnv: 'ORGANIZER_PYTHON',
      dirEnv: 'ORGANIZER_DIR',
      python: opts.python
    },
    ['scan', folder, '--mode', mode],
    opts.timeoutMs ?? (mode === 'rules' ? 120_000 : 600_000)
  )
  return parseScanOutput(raw, folder, `organizer, ${mode} mode`)
}
