import test from 'node:test'
import assert from 'node:assert/strict'
import { monthDays, occurrences, shiftMonth, weekDays } from '../src/app/reminders.ts'
import { backTarget } from '../src/app/route.ts'

const now = new Date('2026-12-22T05:00:00Z')
const item = (id, due_date, repeat = 'none', done_at = null) => ({ id, title: `Việc ${id}`, due_date, repeat, done_at })
const plain = days => Object.fromEntries([...days].sort().map(([day, rows]) => [day, rows.map(row => `${row.item.id}:${row.kind}`)]))

test('weeks start on Monday and months are padded to whole weeks', () => {
  assert.deepEqual([weekDays('2026-12-22')[0], weekDays('2026-12-22')[6]], ['2026-12-21', '2026-12-27'])
  assert.deepEqual(weekDays('2026-12-27'), weekDays('2026-12-21'))
  const december = monthDays('2026-12-22')
  assert.deepEqual([december.length, december[0], december.at(-1)], [35, '2026-11-30', '2027-01-03'])
  assert.equal(monthDays('2027-02-10').length, 28)
})

test('month steps clamp to the last day, like the backend', () => {
  assert.equal(shiftMonth('2027-01-31', 1), '2027-02-28')
  assert.equal(shiftMonth('2026-12-01', 1), '2027-01-01')
  assert.equal(shiftMonth('2027-01-01', -1), '2026-12-01')
})

test('calendar shows due, late and finished work, and later turns of repeating work', () => {
  const days = occurrences([
    item(1, '2026-12-22', 'weekly'), item(2, '2026-12-20'), item(3, '2026-12-23', 'none', '2026-12-22T01:00:00Z'), item(4, '2026-12-08', 'weekly'),
  ], '2026-11-30', '2027-01-03', now)
  assert.deepEqual(plain(days), {
    '2026-12-08': ['4:overdue'], '2026-12-20': ['2:overdue'], '2026-12-22': ['1:due'], '2026-12-23': ['3:done'], '2026-12-29': ['1:repeat', '4:repeat'],
  })
})

test('every page below a main page has one back target', () => {
  assert.deepEqual(['tank', 'incident', 'incidents', 'overview'].map(page => backTarget(page)?.href ?? null), ['#/tanks', '#/incidents', '#/notifications', null])
})
test('a monthly reminder on day 31 returns to day 31 after a short month', () => {
  const item = { id: 1, title: 'x', repeat: 'monthly', due_date: '2027-02-28', repeat_day: 31, done_at: null }
  assert.deepEqual([...occurrences([item], '2027-02-01', '2027-04-30', new Date('2027-02-10T05:00:00Z')).keys()], ['2027-02-28', '2027-03-31', '2027-04-30'])
})
