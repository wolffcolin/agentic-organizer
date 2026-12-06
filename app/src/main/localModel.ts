import { execFile } from 'child_process'
import { join } from 'path'
import type { LocalModelStatus } from '../shared/types'

/** Extractor and organizer modes that use the local model (shared/orgllm). */
export const LOCAL_MODEL_MODES: readonly string[] = ['local', 'hybrid-local', 'auto']

type Exec = typeof execFile

let inflight: Promise<LocalModelStatus> | null = null

/**
 * Start Ollama if it isn't running and load the model (`python -m orgllm --json up`, see
 * shared/orgllm/INTEGRATION.md). Takes ~5 s cold. Never throws: when the model isn't ready the scan still runs,
 * because the extractor falls back to rules.
 *
 * Calls made while one is running share it, so the warm-up at app start and the first scan don't both
 * try to start the server.
 */
export function ensureLocalModel(repoRoot: string, python: string, exec: Exec = execFile): Promise<LocalModelStatus> {
  inflight ??= runUp(repoRoot, python, exec).finally(() => {
    inflight = null
  })
  return inflight
}

function runUp(repoRoot: string, python: string, exec: Exec): Promise<LocalModelStatus> {
  return new Promise((resolve) => {
    exec(
      python,
      ['-m', 'orgllm', '--json', 'up'],
      {
        cwd: join(repoRoot, 'shared'),
        timeout: 90_000,
        windowsHide: true,
        env: { ...process.env, PYTHONUTF8: '1' }
      },
      // `up` exits 1 when the model isn't ready but still prints its JSON status, so read stdout either way.
      (err, stdout) => resolve(parseStatus(String(stdout ?? ''), err))
    )
  })
}

export function parseStatus(stdout: string, err?: Error | null): LocalModelStatus {
  const last = stdout.trim().split(/\r?\n/).pop() ?? ''
  try {
    const s = JSON.parse(last) as Record<string, unknown>
    return {
      ready: s.ready === true,
      action: typeof s.action === 'string' ? s.action : undefined,
      hint: typeof s.hint === 'string' ? s.hint : undefined,
      model: typeof s.model === 'string' ? s.model : undefined
    }
  } catch {
    const why = err && (err as NodeJS.ErrnoException).code === 'ENOENT' ? 'Python not found' : 'no status from orgllm'
    return { ready: false, hint: `Could not check the local model (${why}). See shared/orgllm/README.md.` }
  }
}

/** One line for the "Needs attention" panel, or null when the model is ready. */
export function localModelWarning(s: LocalModelStatus, mode: string): string | null {
  if (s.ready) return null
  const what = s.action === 'ollama not installed' ? 'Ollama is not installed' : 'The local model is not ready'
  const effect =
    mode === 'auto'
      ? "so lines the rules couldn't read went to Claude instead (see what left this computer)"
      : "so lines the rules couldn't read were skipped (rules only)"
  return `${what}, ${effect}.${s.hint ? ` Fix: ${s.hint}` : ''}`
}
