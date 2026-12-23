import { ref } from 'vue'
import { api, jsonBody } from '../app/api'
import { formatDate } from '../app/format'
import { useSession } from '../app/session'
import type { Reminder } from '../app/types'

export function useReminderCompletion() {
  const session = useSession()
  const activeId = ref<number | null>(null)
  const actionError = ref('')

  async function complete(item: Reminder) {
    if (activeId.value != null) return
    activeId.value = item.id; actionError.value = ''
    try {
      const saved = await api<Reminder>(`/reminders/${item.id}/${item.done_at ? 'reopen' : 'complete'}`, { method: 'POST', ...(item.done_at ? {} : { body: jsonBody({ due_date: item.due_date }) }) })
      session.notify(item.done_at ? 'Đã mở lại nhắc việc' : 'Đã xong việc', saved.repeat === 'none' || item.done_at ? `${item.title}.` : `${item.title}, lần tới ${formatDate(saved.due_date, true)}.`)
      await session.refresh(true)
      return saved
    } catch (cause) { actionError.value = (cause as Error).message }
    finally { activeId.value = null }
  }

  return { activeId, actionError, complete }
}
