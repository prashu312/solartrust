import { BarChart, LineChart, ScatterChart } from 'echarts/charts'
import { AriaComponent, DataZoomComponent, GridComponent, LegendComponent, MarkAreaComponent, MarkLineComponent, TooltipComponent } from 'echarts/components'
import * as echarts from 'echarts/core'
import { LabelLayout } from 'echarts/features'
import { CanvasRenderer } from 'echarts/renderers'
import { useEffect, useRef } from 'react'
import type { Colors } from './theme'

echarts.use([LineChart, BarChart, ScatterChart, GridComponent, TooltipComponent, LegendComponent, DataZoomComponent, MarkAreaComponent, MarkLineComponent, AriaComponent, LabelLayout, CanvasRenderer])
export { echarts }

export const axis = (c: Colors, name?: string, extra: object = {}) => ({ name, nameTextStyle: { color: c.mute, fontSize: 13 }, axisLabel: { color: c.mute, fontSize: 12 }, axisLine: { lineStyle: { color: c.mute } }, splitLine: { lineStyle: { color: c.rule } }, ...extra })
export const base = (c: Colors) => ({ textStyle: { fontFamily: 'Noto Sans, sans-serif' }, animation: false, legend: { top: 0, right: 0, itemGap: 20, textStyle: { color: c.ink, fontSize: 13 } },
  tooltip: { confine: true, transitionDuration: 0, backgroundColor: c.tip, borderColor: c.rule, textStyle: { color: c.ink, fontSize: 13 } } })

/** A responsive ECharts canvas. Pass a memoised option. */
export function Chart({ option, height, label, onClick }: { option: object; height: number; label: string; onClick?: (p: { dataIndex: number; seriesName?: string }) => void }) {
  const box = useRef<HTMLDivElement>(null), chart = useRef<echarts.ECharts | null>(null), click = useRef(onClick)
  useEffect(() => { click.current = onClick }, [onClick])
  useEffect(() => {
    const c = echarts.init(box.current!)
    chart.current = c
    c.on('click', (p) => click.current?.(p as unknown as { dataIndex: number; seriesName?: string }))
    const ro = new ResizeObserver(() => c.resize())
    ro.observe(box.current!)
    return () => { ro.disconnect(); c.dispose() }
  }, [])
  useEffect(() => { chart.current?.setOption({ ...option, aria: { enabled: true, label: { description: label } } }, { notMerge: true }) }, [option, label])
  return <div ref={box} style={{ height }} role="img" aria-label={label} />
}
