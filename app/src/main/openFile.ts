import { existsSync } from 'fs'
import { isAbsolute, relative, resolve } from 'path'

/** How long to wait for the desktop to open a file before giving up (xdg-open can hang forever on Linux). */
export const OPEN_TIMEOUT_MS = 4000

/**
 * Turn a record's source path into an absolute path under the scanned root, or an error message.
 *
 * Canvas feed records cite a course inside the feed file, e.g. `canvas.ics#CSCI561`; the file to open is
 * `canvas.ics`. A real file name may contain `#`, so the suffix is only dropped when the full name isn't a file.
 */
export function resolveSourcePath(
  root: string,
  relPath: string,
  exists: (p: string) => boolean = existsSync
): { abs: string } | { error: string } {
  let abs = resolve(root, relPath)
  const hash = relPath.lastIndexOf('#')
  if (hash > 0 && !exists(abs)) abs = resolve(root, relPath.slice(0, hash))

  const rel = relative(root, abs)
  if (rel === '' || rel.startsWith('..') || isAbsolute(rel)) return { error: 'Refusing to open a file outside the scanned folder.' }
  return { abs }
}

/**
 * Ask the desktop to open `abs`, but never wait longer than `timeoutMs`.
 * `open` is Electron's shell.openPath: it resolves to '' on success or an error string.
 * Returns null on success, else a message the UI can show; the UI stays responsive either way.
 */
export async function openWithTimeout(
  open: (p: string) => Promise<string>,
  abs: string,
  timeoutMs = OPEN_TIMEOUT_MS
): Promise<string | null> {
  let timer: ReturnType<typeof setTimeout> | undefined
  const timeout = new Promise<string>((r) => {
    timer = setTimeout(() => r(`Your system did not open the file in time. It is at ${abs}`), timeoutMs)
  })
  try {
    const err = await Promise.race([open(abs).catch((e: unknown) => String(e instanceof Error ? e.message : e)), timeout])
    return err ? err : null
  } finally {
    clearTimeout(timer)
  }
}
