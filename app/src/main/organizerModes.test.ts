import { join } from 'path'
import { beforeEach, describe, expect, it, vi } from 'vitest'

vi.mock('./localModel', async (orig) => ({
  ...(await orig<typeof import('./localModel')>()),
  ensureLocalModel: vi.fn(async () => ({ ready: true }))
}))

import { ensureLocalModel } from './localModel'
import { ORGANIZER_MODES, prepareOrganizerLocalModel, PRIVATE_ORGANIZER_MODES } from './organizer'

describe('organizer modes', () => {
  beforeEach(() => vi.mocked(ensureLocalModel).mockClear())

  it('match the organizer CLI and keep hybrid-local private', () => {
    expect([...ORGANIZER_MODES]).toEqual(['rules', 'hybrid-local', 'hybrid', 'auto'])
    expect(PRIVATE_ORGANIZER_MODES).toEqual(['rules', 'hybrid-local'])
  })

  it.each(['hybrid-local', 'auto'] as const)('starts the local model before a %s scan', async (mode) => {
    await prepareOrganizerLocalModel({ organizerDir: join('/repo', 'organizer'), python: 'py', mode })
    expect(ensureLocalModel).toHaveBeenCalledWith(join('/repo'), 'py')
  })

  it.each(['rules', 'hybrid', undefined] as const)('leaves the model alone in %s mode', async (mode) => {
    await prepareOrganizerLocalModel({ organizerDir: '/repo/organizer', python: 'py', mode })
    expect(ensureLocalModel).not.toHaveBeenCalled()
  })
})
