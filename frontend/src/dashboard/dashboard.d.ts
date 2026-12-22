export function mountDashboard(root: HTMLElement, deviceId: string, realtimeLabel: () => string,
  advice: (alertId: number, signal: AbortSignal) => Promise<string | undefined>
): { refresh: () => Promise<void>; dirty: () => boolean; dispose: () => void }
