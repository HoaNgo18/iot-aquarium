export interface Scale { min: number; max: number; ticks: number[] }
export function niceScale(low: number, high: number, count?: number): Scale
export function labelledPoints(points: { x: number; value: number }[], tickXs: number[], minGap: number): { index: number; below: boolean }[]
export function timeTicks(start: number, span: number, maxCount: number): { time: Date; isDay: boolean }[]
export function meterScale(metric: 'temperature' | 'ph' | 'clarity', low: number, high: number, value?: number | null): {
  min: number; max: number; left: number; right: number; needle: number | null
}
