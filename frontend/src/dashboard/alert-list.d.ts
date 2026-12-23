import type { AlertRecord } from '../types/monitoring'

export function alertKind(row: AlertRecord): 'low' | 'high' | 'lost' | 'warning'
export function describeAlert(row: AlertRecord): { title: string; detail: string }
export function seenMessage(row: AlertRecord): { title: string; detail: string }
export function alertStatus(row: AlertRecord, online: boolean, now?: number): string
export function alertSections(alerts: AlertRecord[], deviceId: string, online: boolean, now?: number, advice?: ReadonlyMap<number, string>): string
