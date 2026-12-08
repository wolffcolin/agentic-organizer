import { parseScanOutput } from '../shared/scan'
import type { ScanResult } from '../shared/types'
import { join } from 'path'
import { ensureLocalModel, LOCAL_MODEL_MODES, localModelWarning } from './localModel'
import { findPython as findToolPython, runPythonJson } from './pythonTool'

/** Must match MODES in extractor/extractor/router.py. */
export const EXTRACTOR_MODES = ['rules', 'local', 'hybrid-local', 'hybrid', 'claude', 'auto'] as const
export type ExtractorMode = (typeof EXTRACTOR_MODES)[number]

/** Modes in which no file text leaves the machine. */
export const PRIVATE_EXTRACTOR_MODES: readonly ExtractorMode[] = ['rules', 'local', 'hybrid-local']

export interface ExtractorOptions {
  /** The repo's extractor/ directory (the one containing the `extractor` Python package). */
  extractorDir: string
  /** Python executable. Defaults to extractor/.venv if it exists, else python on PATH. */
  python?: string
  /**
   * rules (default), local, hybrid-local: nothing leaves the machine (local/hybrid-local use the local model).
   * hybrid, claude, auto: can send file text, and calendar-grid PDFs as files, to `claude -p`
   * (auto only when the local model's answer can't be trusted).
   */
  mode?: ExtractorMode
  timeoutMs?: number
}

export function findPython(extractorDir: string): string {
  return findToolPython(extractorDir, 'EXTRACTOR_PYTHON')
}

/** Start the local model if this mode uses it (shared/orgllm). Never throws; returns a warning or null. */
export async function prepareLocalModel(opts: ExtractorOptions): Promise<string | null> {
  const mode = opts.mode ?? 'rules'
  if (!LOCAL_MODEL_MODES.includes(mode)) return null
  const status = await ensureLocalModel(join(opts.extractorDir, '..'), opts.python ?? findPython(opts.extractorDir))
  return localModelWarning(status, mode)
}

/** Run `python -m extractor extract <folder>` and return its records. Read-only: the extractor never writes into the folder. */
export async function runExtractor(folder: string, opts: ExtractorOptions): Promise<ScanResult> {
  const mode = opts.mode ?? 'rules'
  const modelWarning = await prepareLocalModel(opts)
  const raw = await runPythonJson(
    {
      name: 'Extractor',
      dir: opts.extractorDir,
      module: 'extractor',
      pythonEnv: 'EXTRACTOR_PYTHON',
      dirEnv: 'EXTRACTOR_DIR',
      python: opts.python
    },
    ['extract', folder, '--mode', mode],
    opts.timeoutMs ?? (mode === 'rules' ? 120_000 : 600_000)
  )
  const result = parseScanOutput(raw, folder, `extractor, ${mode} mode${PRIVATE_EXTRACTOR_MODES.includes(mode) ? '' : ', may use Claude'}`)
  return modelWarning ? { ...result, warnings: [modelWarning] } : result
}
