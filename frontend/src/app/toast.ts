import { reactive } from 'vue'

export type ToastType = 'success' | 'error'
export interface Toast { id: number; title: string; detail: string; type: ToastType }
// One list for the whole app: the Vue pages and the tank dashboard both add to it.
export const toasts = reactive<Toast[]>([])
let nextId = 0

function hideToast(id: number) {
  const index = toasts.findIndex(item => item.id === id)
  if (index >= 0) toasts.splice(index, 1)
}
export function showToast(title: string, detail = '', type: ToastType = 'success') {
  const same = toasts.find(item => item.title === title && item.type === type)
  if (same) hideToast(same.id)
  if (toasts.length >= 3) toasts.shift()
  const id = ++nextId
  toasts.push({ id, title, detail, type })
  setTimeout(() => hideToast(id), type === 'error' ? 7000 : 4500)
}
export function clearToasts() { toasts.splice(0) }
