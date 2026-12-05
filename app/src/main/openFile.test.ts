import { join, resolve } from 'path'
import { describe, expect, it } from 'vitest'
import { openWithTimeout, resolveSourcePath } from './openFile'

const root = resolve('/semester')
const none = () => false

describe('resolveSourcePath', () => {
  it('resolves a normal source under the root', () => {
    expect(resolveSourcePath(root, 'DSCI475/syllabus.txt', none)).toEqual({ abs: join(root, 'DSCI475', 'syllabus.txt') })
  })

  it('drops the course suffix of a Canvas feed source', () => {
    expect(resolveSourcePath(root, 'canvas.ics#CSCI561', none)).toEqual({ abs: join(root, 'canvas.ics') })
    expect(resolveSourcePath(root, 'feeds/canvas.ics#CSCI561', none)).toEqual({ abs: join(root, 'feeds', 'canvas.ics') })
  })

  it('keeps a # that is part of a real file name', () => {
    const exists = (p: string) => p === join(root, 'C# notes.txt')
    expect(resolveSourcePath(root, 'C# notes.txt', exists)).toEqual({ abs: join(root, 'C# notes.txt') })
  })

  it('refuses paths outside the scanned folder, including via a # suffix', () => {
    expect(resolveSourcePath(root, '../secret.txt', none)).toHaveProperty('error')
    expect(resolveSourcePath(root, '../secret.txt#X', none)).toHaveProperty('error')
    expect(resolveSourcePath(root, 'a.ics#../../secret', none)).toEqual({ abs: join(root, 'a.ics') })
  })
})

describe('openWithTimeout', () => {
  it('returns null when the file opens', async () => {
    expect(await openWithTimeout(async () => '', '/f.txt')).toBeNull()
  })

  it("passes on the opener's error", async () => {
    expect(await openWithTimeout(async () => 'No application', '/f.txt')).toBe('No application')
  })

  it('turns a thrown error into a message', async () => {
    expect(await openWithTimeout(() => Promise.reject(new Error('boom')), '/f.txt')).toBe('boom')
  })

  it('gives up on an opener that never finishes (xdg-open hang) and says where the file is', async () => {
    const never = () => new Promise<string>(() => {})
    const started = Date.now()
    const msg = await openWithTimeout(never, '/semester/notes.txt', 50)
    expect(Date.now() - started).toBeLessThan(2000)
    expect(msg).toMatch(/did not open the file in time/)
    expect(msg).toContain('/semester/notes.txt')
  })
})
