import { describe, expect, it } from 'vitest'
import sample from '../../../shared/examples/sample-records.json'
import { flattenItems } from './plan'
import { escapeText, toIcs, type LocalToUtc } from './ics'
import type { FileRecord } from './types'

const items = flattenItems(sample.records as FileRecord[])
const now = new Date('2026-11-15T12:00:00Z')

describe('toIcs', () => {
  const ics = toIcs(items, now)

  it('is a CRLF-delimited VCALENDAR', () => {
    expect(ics.startsWith('BEGIN:VCALENDAR\r\n')).toBe(true)
    expect(ics.endsWith('END:VCALENDAR\r\n')).toBe(true)
    expect(ics.replace(/\r\n/g, '')).not.toMatch(/\n/)
  })

  it('has one event per item, deduped', () => {
    const doubled = toIcs([...items, ...items], now)
    expect(doubled.match(/BEGIN:VEVENT/g)).toHaveLength(items.length)
  })

  it('example 5: HW 4 is an all-day event on Nov 12', () => {
    const ev = ics.split('BEGIN:VEVENT').find((e) => e.includes('UID:dsci475-hw4@'))!
    expect(ev).toContain('DTSTART;VALUE=DATE:20261112')
    expect(ev).toContain('DTEND;VALUE=DATE:20261113')
    expect(ev).toContain('SUMMARY:[DSCI475] HW 4')
  })

  it('handles month rollover for DTEND', () => {
    const out = toIcs([{ id: 'x', type: 'exam', text: 't', date: '2026-11-30', sources: ['a'], class: null }], now)
    expect(out).toContain('DTEND;VALUE=DATE:20261201')
  })

  describe('timed items (Outlook imported floating time + DURATION as all-day)', () => {
    const exam = { id: 'x', type: 'exam' as const, text: 'Final exam', date: '2026-12-10', time: '19:00', sources: ['a'], class: null }
    // Denver: UTC-7 in December (MST), UTC-6 in October (MDT).
    const denver: LocalToUtc = (date, time) => {
      const offset = date >= '2026-11-01' || date < '2026-03-08' ? 7 : 6
      return new Date(`${date}T${time}:00Z`.replace('Z', `-0${offset}:00`))
    }

    it('are written in UTC with an explicit one-hour DTEND, no floating time or DURATION', () => {
      const out = toIcs([exam], now, denver)
      expect(out).toContain('DTSTART:20261211T020000Z') // 7:00 pm MST
      expect(out).toContain('DTEND:20261211T030000Z')
      expect(out).not.toMatch(/DURATION|DTSTART:\d{8}T\d{6}\r\n/)
      expect(out).not.toContain('VALUE=DATE')
    })

    it('follow daylight saving time', () => {
      const out = toIcs([{ ...exam, date: '2026-10-14', time: '09:00' }], now, denver)
      expect(out).toContain('DTSTART:20261014T150000Z') // 9:00 am MDT
    })

    it("default to this computer's time zone", () => {
      const out = toIcs([exam], now)
      const local = new Date(2026, 11, 10, 19, 0)
      const stamp = local.toISOString().replace(/[-:]/g, '').replace(/\.\d{3}/, '')
      expect(out).toContain(`DTSTART:${stamp}`)
    })
  })

  it('folds long lines to 75 octets', () => {
    for (const line of ics.split('\r\n')) expect(new TextEncoder().encode(line).length).toBeLessThanOrEqual(75)
  })
})

describe('escapeText', () => {
  it('escapes special characters', () => {
    expect(escapeText('a,b;c\\d\ne')).toBe('a\\,b\\;c\\\\d\\ne')
  })
})
