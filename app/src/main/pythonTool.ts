import { execFile } from 'child_process'
import { existsSync } from 'fs'
import { mkdtemp, readFile, rm } from 'fs/promises'
import { tmpdir } from 'os'
import { join } from 'path'

/** One of the team's Python command-line tools (extractor, organizer), run from its own directory. */
export interface PythonTool {
  /** Shown in error messages, e.g. "Extractor". */
  name: string
  /** The part's directory, e.g. <repo>/extractor, containing the Python package `module`. */
  dir: string
  /** Package run with `python -m`, e.g. "extractor". */
  module: string
  /** Env var that overrides the Python executable, e.g. EXTRACTOR_PYTHON. */
  pythonEnv: string
  /** Env var that overrides `dir`, mentioned when the tool is not found. */
  dirEnv: string
  python?: string
}

/** Prefer the part's own venv so its dependencies are found. */
export function findPython(dir: string, envVar?: string): string {
  const fromEnv = envVar && process.env[envVar]
  if (fromEnv) return fromEnv
  for (const p of [join(dir, '.venv', 'Scripts', 'python.exe'), join(dir, '.venv', 'bin', 'python')]) {
    if (existsSync(p)) return p
  }
  return process.platform === 'win32' ? 'python' : 'python3'
}

/**
 * Run `python -m <module> <args...> --out <tmp>` and return the parsed JSON it wrote.
 * The tools only read the scanned folder; output goes to a temp file outside it.
 */
export async function runPythonJson(tool: PythonTool, args: string[], timeoutMs: number): Promise<unknown> {
  const python = tool.python ?? findPython(tool.dir, tool.pythonEnv)
  if (!existsSync(join(tool.dir, tool.module, '__main__.py'))) {
    throw new Error(`${tool.name} not found in ${tool.dir}. Set ${tool.dirEnv}.`)
  }

  const tmp = await mkdtemp(join(tmpdir(), 'sfo-scan-'))
  const out = join(tmp, 'records.json')
  try {
    await new Promise<void>((resolve, reject) => {
      execFile(
        python,
        ['-m', tool.module, ...args, '--out', out],
        {
          cwd: tool.dir,
          timeout: timeoutMs,
          maxBuffer: 16 * 1024 * 1024,
          windowsHide: true,
          // The tools print non-ASCII (dashes, file names) to stderr; avoid cp1252 crashes on Windows.
          env: { ...process.env, PYTHONUTF8: '1', PYTHONIOENCODING: 'utf-8' }
        },
        (err, _stdout, stderr) => {
          if (!err) return resolve()
          const code = (err as NodeJS.ErrnoException).code
          if (code === 'ENOENT') return reject(new Error(`Python not found (${python}). Set ${tool.pythonEnv}.`))
          if (err.killed) return reject(new Error(`${tool.name} timed out.`))
          reject(new Error(`${tool.name} failed: ${lastLines(stderr) || err.message}`))
        }
      )
    })
    return JSON.parse(await readFile(out, 'utf8'))
  } finally {
    await rm(tmp, { recursive: true, force: true })
  }
}

/**
 * Run `python -m <module> <args...>` for a command that prints its result as one JSON object on the last line of
 * stdout (the organizer's `apply` and `undo`). Such commands exit 1 when they fail but still print the result, so
 * the JSON is returned whatever the exit code; it throws only when there is no JSON (crash, timeout, no Python).
 */
export async function runPythonStdoutJson(tool: PythonTool, args: string[], timeoutMs: number): Promise<unknown> {
  const python = tool.python ?? findPython(tool.dir, tool.pythonEnv)
  if (!existsSync(join(tool.dir, tool.module, '__main__.py'))) {
    throw new Error(`${tool.name} not found in ${tool.dir}. Set ${tool.dirEnv}.`)
  }
  return new Promise((resolve, reject) => {
    execFile(
      python,
      ['-m', tool.module, ...args],
      {
        cwd: tool.dir,
        timeout: timeoutMs,
        maxBuffer: 16 * 1024 * 1024,
        windowsHide: true,
        env: { ...process.env, PYTHONUTF8: '1', PYTHONIOENCODING: 'utf-8' }
      },
      (err, stdout, stderr) => {
        const code = (err as NodeJS.ErrnoException | null)?.code
        if (code === 'ENOENT') return reject(new Error(`Python not found (${python}). Set ${tool.pythonEnv}.`))
        if (err?.killed) return reject(new Error(`${tool.name} timed out.`))
        const last = stdout.trim().split(/\r?\n/).pop() ?? ''
        try {
          return resolve(JSON.parse(last))
        } catch {
          reject(new Error(`${tool.name} failed: ${lastLines(stderr) || err?.message || 'no result printed'}`))
        }
      }
    )
  })
}

function lastLines(s: string, n = 3): string {
  return s.trim().split(/\r?\n/).slice(-n).join(' | ')
}
