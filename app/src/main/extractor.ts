import { parseScanOutput } from '../shared/scan'
import type { ScanResult } from '../shared/types'
import { findPython as findToolPython, runPythonJson } from './pythonTool'

export const EXTRACTOR_MODES = ['rules', 'hybrid', 'claude'] as const
export type ExtractorMode = (typeof EXTRACTOR_MODES)[number]

export interface ExtractorOptions {
  /** The repo's extractor/ directory (the one containing the `extractor` Python package). */
  extractorDir: string
  /** Python executable. Defaults to extractor/.venv if it exists, else python on PATH. */
  python?: string
  /**
   * rules: offline, nothing leaves the machine (default).
   * hybrid/claude: sends some file text to `claude -p`.
   */
  mode?: ExtractorMode
  timeoutMs?: number
}

export function findPython(extractorDir: string): string {
  return findToolPython(extractorDir, 'EXTRACTOR_PYTHON')
}

/** Run `python -m extractor extract <folder>` and return its records. Read-only: the extractor never writes into the folder. */
export async function runExtractor(folder: string, opts: ExtractorOptions): Promise<ScanResult> {
  const mode = opts.mode ?? 'rules'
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
  return parseScanOutput(raw, folder, `extractor, ${mode} mode`)
}
