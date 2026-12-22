import { formatDate, todayVN, validDate } from './format.ts'
import type { Reminder, Repeat } from './types.ts'
export type ReminderGroup = 'overdue' | 'today' | 'upcoming' | 'done'
export const GROUPS: { key: ReminderGroup; label: string }[] = [
  { key: 'overdue', label: 'Quá hạn' }, { key: 'today', label: 'Hôm nay' },
  { key: 'upcoming', label: 'Sắp tới' }, { key: 'done', label: 'Đã xong' },
]
export const REPEAT_LABELS: Record<Repeat, string> = { none: 'Một lần', daily: 'Hằng ngày', weekly: 'Mỗi tuần', biweekly: 'Mỗi 2 tuần', monthly: 'Mỗi tháng' }
export function reminderGroup(item: Pick<Reminder, 'done_at' | 'due_date'>, now = new Date()): ReminderGroup {
  if (item.done_at) return 'done'
  if (!validDate(item.due_date)) return 'upcoming'
  const today = todayVN(now)
  return item.due_date < today ? 'overdue' : item.due_date === today ? 'today' : 'upcoming'
}
export function dueLabel(value: string, now = new Date()): string {
  if (!validDate(value)) return 'Ngày không hợp lệ'
  const days = Math.round((Date.parse(`${value}T00:00:00Z`) - Date.parse(`${todayVN(now)}T00:00:00Z`)) / 86400000)
  return days < 0 ? `Quá hạn ${-days} ngày` : days === 0 ? 'Hôm nay' : days === 1 ? 'Ngày mai' : formatDate(value)
}
export function groupReminders(items: Reminder[], now = new Date()) {
  return GROUPS.map(group => ({ ...group, items: items.filter(item => reminderGroup(item, now) === group.key)
    .sort((a, b) => a.due_date.localeCompare(b.due_date) || a.id - b.id) }))
}

const shift = (value: string, days: number) => new Date(Date.parse(`${value}T00:00:00Z`) + days * 86400000).toISOString().slice(0, 10)
/** Same steps as the backend (domain/recurrence.py). */
function nextRepeat(value: string, repeat: Repeat, day?: number | null): string {
  if (repeat === 'monthly') return shiftMonth(value, 1, day ?? undefined)
  return shift(value, repeat === 'daily' ? 1 : repeat === 'weekly' ? 7 : 14)
}
export function shiftMonth(value: string, months: number, wantedDay = Number(value.slice(8))): string {
  const [year, month] = value.split('-').map(Number), last = new Date(Date.UTC(year, month + months, 0))
  return new Date(Date.UTC(last.getUTCFullYear(), last.getUTCMonth(), Math.min(wantedDay, last.getUTCDate()))).toISOString().slice(0, 10)
}
export const shiftDays = shift
/** Monday to Sunday. */
export function weekDays(value: string): string[] {
  const monday = shift(value, -((new Date(`${value}T00:00:00Z`).getUTCDay() + 6) % 7))
  return Array.from({ length: 7 }, (_, i) => shift(monday, i))
}
/** Whole weeks that cover the month. */
export function monthDays(value: string): string[] {
  const first = weekDays(`${value.slice(0, 7)}-01`)[0], days: string[] = []
  for (let day = first; day.slice(0, 7) <= value.slice(0, 7) || days.length % 7; day = shift(day, 1)) days.push(day)
  return days
}
export interface Occurrence { item: Reminder; kind: 'due' | 'overdue' | 'done' | 'repeat' }
/** Reminders per day. Later turns of a repeating reminder are `repeat`: visible, but not yet to be ticked off. */
export function occurrences(items: Reminder[], from: string, to: string, now = new Date()): Map<string, Occurrence[]> {
  const today = todayVN(now), days = new Map<string, Occurrence[]>()
  const add = (day: string, row: Occurrence) => { if (day >= from && day <= to) days.set(day, [...days.get(day) ?? [], row]) }
  for (const item of items) {
    if (!validDate(item.due_date)) continue
    add(item.due_date, { item, kind: item.done_at ? 'done' : item.due_date < today ? 'overdue' : 'due' })
    if (item.repeat === 'none' || item.done_at) continue
    const wanted = item.repeat_day ?? Number(item.due_date.slice(8))
    for (let day = nextRepeat(item.due_date, item.repeat, wanted); day <= to; day = nextRepeat(day, item.repeat, wanted)) if (day > today) add(day, { item, kind: 'repeat' })
  }
  return days
}
