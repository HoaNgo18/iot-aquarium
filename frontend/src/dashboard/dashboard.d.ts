export function mountDashboard(root: HTMLElement, deviceId: string, realtimeLabel: () => string,
  advice: (alertId: number, signal: AbortSignal) => Promise<string | undefined>,
  onSaved?: () => void
): { refresh: () => Promise<void>; dirty: () => boolean; setRemark: (remark: { metric: string; text: string } | null) => void; dispose: () => void }
