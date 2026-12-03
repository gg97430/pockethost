import { resourceFormatBytes } from './platformResources'

export type PerformanceMetric = 'cpu' | 'cpuPeak' | 'ram' | 'ramPeak' | 'rx' | 'tx' | 'pids'
export type PerformancePoint = Record<PerformanceMetric, number | null> & { at: number }
export type PerformanceHistory = {
  start: number
  end: number
  interval: number
  retentionDays: number
  points: PerformancePoint[]
}
export type PerformanceSeries = { key: PerformanceMetric; label: string }
export const formatMeasure = (key: PerformanceMetric, value: number | null | undefined) => {
  if (value == null) return '—'
  if (key === 'rx' || key === 'tx') return resourceFormatBytes(value) + '/s'
  if (key === 'ram' || key === 'ramPeak') return resourceFormatBytes(value)
  return value.toLocaleString('fr-FR', { maximumFractionDigits: 1 }) + (key.startsWith('cpu') ? ' %' : '')
}
export const performanceTime = (at: number, days = true) =>
  new Date(at * 1000).toLocaleString('fr-FR', {
    ...(days ? ({ day: 'numeric', month: 'short' } as const) : {}),
    hour: '2-digit',
    minute: '2-digit',
  })

export function performanceSegments(history: PerformanceHistory, key: PerformanceMetric, ceiling: number) {
  const segments: { x: number; y: number }[][] = []
  let previous: number | null = null
  for (const point of history.points) {
    const value = point[key]
    if (value === null) {
      previous = null
      continue
    }
    const bucket = Math.floor(point.at / history.interval)
    if (previous === null || bucket > previous + 1) segments.push([])
    const x = 1 + ((point.at - history.start) / (history.end - history.start)) * 398
    segments[segments.length - 1]!.push({ x, y: 108 - Math.min(1, value / ceiling) * 104 })
    previous = bucket
  }
  return segments
}
