import { execFile } from 'child_process'
import { join, resolve } from 'path'
import { describe, expect, it } from 'vitest'
import { findPython } from './extractor'
import { ensureLocalModel, localModelWarning, parseStatus } from './localModel'

type Exec = typeof execFile

/** A fake execFile that answers with `stdout` after `ms` and counts its calls. */
function fakeExec(stdout: string, ms = 0, exitCode = 0) {
  const calls: string[][] = []
  const exec = ((_file: string, args: string[], _opts: unknown, cb: (e: Error | null, out: string, err: string) => void) => {
    calls.push(args)
    setTimeout(() => cb(exitCode ? Object.assign(new Error('exit 1'), { code: exitCode }) : null, stdout, ''), ms)
  }) as unknown as Exec
  return { exec, calls }
}

describe('parseStatus', () => {
  it('reads the last JSON line, even when orgllm exits 1 (not ready)', () => {
    const out = 'some log line\n{"ready": false, "action": "ollama not installed", "hint": "install from https://ollama.com/download"}\n'
    expect(parseStatus(out, new Error('exit 1'))).toEqual({
      ready: false, action: 'ollama not installed', hint: 'install from https://ollama.com/download', model: undefined
    })
    expect(parseStatus('{"ready": true, "action": "started", "model": "qwen3.5:4b"}').ready).toBe(true)
  })

  it('explains a missing Python or garbage output', () => {
    const enoent = Object.assign(new Error('spawn'), { code: 'ENOENT' })
    expect(parseStatus('', enoent)).toMatchObject({ ready: false, hint: expect.stringMatching(/Python not found/) })
    expect(parseStatus('Traceback ...')).toMatchObject({ ready: false, hint: expect.stringMatching(/no status/) })
  })
})

describe('ensureLocalModel', () => {
  it('runs `python -m orgllm --json up` and shares one call between concurrent callers', async () => {
    const { exec, calls } = fakeExec('{"ready": true, "action": "already running"}', 20)
    const [a, b] = await Promise.all([ensureLocalModel('/repo', 'py', exec), ensureLocalModel('/repo', 'py', exec)])
    expect(calls).toEqual([['-m', 'orgllm', '--json', 'up']])
    expect(a).toEqual(b)
    expect(a.ready).toBe(true)

    await ensureLocalModel('/repo', 'py', exec) // a later call runs again (the model may have been stopped)
    expect(calls).toHaveLength(2)
  })
})

describe('localModelWarning', () => {
  it('is null when ready', () => {
    expect(localModelWarning({ ready: true }, 'hybrid-local')).toBeNull()
  })
  it('says what happened and how to fix it', () => {
    const w = localModelWarning({ ready: false, action: 'ollama not installed', hint: 'install Ollama' }, 'hybrid-local')!
    expect(w).toMatch(/^Ollama is not installed/)
    expect(w).toMatch(/rules only/)
    expect(w).toMatch(/Fix: install Ollama/)
  })
  it('warns that auto falls back to Claude', () => {
    expect(localModelWarning({ ready: false, hint: 'ollama pull qwen3.5:4b' }, 'auto')).toMatch(/went to Claude instead/)
  })
})

// Real orgllm on this machine: whatever its state, it must answer with a status and never throw.
const extractorDir = resolve(__dirname, '../../../extractor')
describe.skipIf(!findPython(extractorDir).includes('.venv'))('ensureLocalModel with the real orgllm', () => {
  it('returns a status', { timeout: 100_000 }, async () => {
    const s = await ensureLocalModel(join(extractorDir, '..'), findPython(extractorDir))
    expect(typeof s.ready).toBe('boolean')
    if (!s.ready) expect(s.hint).toBeTruthy()
  })
})
