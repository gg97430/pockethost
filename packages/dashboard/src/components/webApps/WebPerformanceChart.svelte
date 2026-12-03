<script lang="ts">
  import {
    formatMeasure,
    performanceSegments,
    performanceTime,
    type PerformanceHistory,
    type PerformanceSeries,
  } from '$lib/webPerformance'
  export let title: string
  export let series: PerformanceSeries[]
  export let history: PerformanceHistory
  export let index: number
  export let oninspect: (fraction: number) => void
  $: point = history.points[index]
  $: maximum = Math.max(1, ...series.flatMap((s) => history.points.map((p) => p[s.key] ?? 0)))
  $: lines = series.map((s) => performanceSegments(history, s.key, maximum))
  $: cursor = point ? 1 + ((point.at - history.start) / (history.end - history.start)) * 398 : null
  function hover(event: PointerEvent) {
    const box = (event.currentTarget as SVGSVGElement).getBoundingClientRect()
    oninspect((event.clientX - box.left) / box.width)
  }
</script>

<section class="chart">
  <h3>{title}</h3>
  <dl>
    {#each series as item, i}
      <div>
        <dt><i class:secondary={i > 0}></i>{item.label}</dt>
        <dd>{formatMeasure(item.key, point?.[item.key])}</dd>
      </div>
    {/each}
  </dl>
  <div class="scale">{formatMeasure(series[0]!.key, maximum)}</div>
  <svg viewBox="0 0 400 112" preserveAspectRatio="none" role="img" aria-label={title} onpointermove={hover}>
    <title>{title}</title>
    {#each [4, 56, 108] as y}<line class="grid" x1="0" x2="400" y1={y} y2={y} />{/each}
    {#if cursor !== null}<line class="cursor" x1={cursor} x2={cursor} y1="2" y2="110" />{/if}
    {#each lines as segments, i}
      <g class:secondary={i > 0}>
        {#each segments as segment}
          {#if segment.length === 1}<circle cx={segment[0]!.x} cy={segment[0]!.y} r="2" />
          {:else}<polyline points={segment.map((p) => p.x.toFixed(2) + ',' + p.y.toFixed(2)).join(' ')} />{/if}
        {/each}
      </g>
    {/each}
  </svg>
  <div class="axis">
    <span>{performanceTime(history.start, history.end - history.start > 3600)}</span><span
      >{performanceTime(history.end, history.end - history.start > 3600)}</span
    >
  </div>
</section>

<style>
  .chart {
    min-width: 0;
    border: 1px solid var(--web-border);
    border-radius: 8px;
    padding: 1rem;
    background: var(--web-surface);
  }
  h3 {
    margin: 0;
    font-size: 0.96rem;
    font-weight: 650;
  }
  dl {
    display: flex;
    flex-wrap: wrap;
    gap: 0.45rem 1.65rem;
    margin: 0.85rem 0 0.4rem;
  }
  dt,
  .axis,
  .scale {
    color: var(--web-muted);
    font-size: 0.7rem;
  }
  dt {
    display: flex;
    align-items: center;
    gap: 0.4rem;
  }
  dd {
    margin: 0.2rem 0 0;
    font-size: 1.05rem;
    font-weight: 600;
  }
  dd,
  .axis,
  .scale {
    font-variant-numeric: tabular-nums;
  }
  i {
    width: 0.9rem;
    border-top: 2px solid var(--web-accent, #5ac6af);
  }
  i.secondary {
    border-top: 2px dashed var(--app-warning, #eab759);
  }
  svg {
    display: block;
    width: 100%;
    height: 7rem;
    overflow: visible;
  }
  g {
    color: var(--web-accent, #5ac6af);
  }
  g.secondary {
    color: var(--app-warning, #eab759);
  }
  polyline {
    fill: none;
    stroke: currentColor;
    stroke-width: 2;
    vector-effect: non-scaling-stroke;
  }
  g.secondary polyline {
    stroke-dasharray: 4 3;
    stroke-width: 1.6;
  }
  circle {
    fill: currentColor;
  }
  .grid,
  .cursor {
    stroke: var(--web-border);
    vector-effect: non-scaling-stroke;
  }
  .cursor {
    stroke: var(--web-muted);
    stroke-dasharray: 2 4;
  }
  .axis {
    display: flex;
    justify-content: space-between;
    gap: 0.5rem;
  }
  .scale {
    text-align: right;
  }
</style>
