import { execFile } from 'child_process'
import { existsSync } from 'fs'
import { mkdtemp, readFile, rm } from 'fs/promises'
import { tmpdir } from 'os'
import { join } from 'path'
import { parseScanOutput } from '../shared/scan'
import type { ScanResult } from '../shared/types'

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

/** Prefer the extractor's own venv so its dependencies are found. */
export function findPython(extractorDir: string): string {
  if (process.env.EXTRACTOR_PYTHON) return process.env.EXTRACTOR_PYTHON
  for (const p of [join(extractorDir, '.venv', 'Scripts', 'python.exe'), join(extractorDir, '.venv', 'bin', 'python')]) {
    if (existsSync(p)) return p
  }
  return process.platform === 'win32' ? 'python' : 'python3'
}

/** Run `python -m extractor extract <folder>` and return its records. Read-only: the extractor never writes into the folder. */
export async function runExtractor(folder: string, opts: ExtractorOptions): Promise<ScanResult> {
  const mode = opts.mode ?? 'rules'
  const python = opts.python ?? findPython(opts.extractorDir)
  if (!existsSync(join(opts.extractorDir, 'extractor', '__main__.py'))) {
    throw new Error(`Extractor not found in ${opts.extractorDir}. Set EXTRACTOR_DIR.`)
  }

  const tmp = await mkdtemp(join(tmpdir(), 'sfo-scan-'))
  const out = join(tmp, 'records.json')
  try {
    await new Promise<void>((resolve, reject) => {
      execFile(
        python,
        ['-m', 'extractor', 'extract', folder, '--mode', mode, '--out', out],
        {
          cwd: opts.extractorDir,
          timeout: opts.timeoutMs ?? (mode === 'rules' ? 120_000 : 600_000),
          maxBuffer: 16 * 1024 * 1024,
          windowsHide: true,
          // The extractor prints non-ASCII (dashes, file names) to stderr; avoid cp1252 crashes on Windows.
          env: { ...process.env, PYTHONUTF8: '1', PYTHONIOENCODING: 'utf-8' }
        },
        (err, _stdout, stderr) => {
          if (!err) return resolve()
          const code = (err as NodeJS.ErrnoException).code
          if (code === 'ENOENT') return reject(new Error(`Python not found (${python}). Set EXTRACTOR_PYTHON.`))
          if (err.killed) return reject(new Error('Extractor timed out.'))
          reject(new Error(`Extractor failed: ${lastLines(stderr) || err.message}`))
        }
      )
    })
    const raw = JSON.parse(await readFile(out, 'utf8'))
    return parseScanOutput(raw, folder, `extractor, ${mode} mode`)
  } finally {
    await rm(tmp, { recursive: true, force: true })
  }
}

function lastLines(s: string, n = 3): string {
  return s.trim().split(/\r?\n/).slice(-n).join(' | ')
}
