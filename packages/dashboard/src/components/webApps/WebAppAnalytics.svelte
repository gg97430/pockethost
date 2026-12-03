<script lang="ts">
  import { onMount } from 'svelte'
  import { webRequest, webError } from '$lib/webApps'
  import { performanceTime, type PerformanceHistory, type PerformanceSeries } from '$lib/webPerformance'
  import WebPerformanceChart from './WebPerformanceChart.svelte'

  export let appId: string
  const windows = [
    { key: '1h', label: '1 h' },
    { key: '24h', label: '24 h' },
    { key: '7d', label: '7 jours' },
  ]
  const charts: { title: string; series: PerformanceSeries[] }[] = [
    {
      title: 'Processeur',
      series: [
        { key: 'cpu', label: 'Moyenne' },
        { key: 'cpuPeak', label: 'Pic' },
      ],
    },
    {
      title: 'Mémoire utilisée',
      series: [
        { key: 'ram', label: 'Moyenne' },
        { key: 'ramPeak', label: 'Pic' },
      ],
    },
    {
      title: 'Débit réseau',
      series: [
        { key: 'rx', label: 'Entrant' },
        { key: 'tx', label: 'Sortant' },
      ],
    },
    { title: 'Processus et threads', series: [{ key: 'pids', label: 'Maximum' }] },
  ]
  let period = '7d'
  let history: PerformanceHistory | null = null
  let cursor: number | null = null
  let request = 0
  let loading = false
  let error = ''
  $: index = Math.max(0, Math.min(cursor ?? Infinity, (history?.points.length || 1) - 1))
  async function refresh(next = period) {
    if (next !== period) {
      history = null
      cursor = null
    }
    period = next
    const id = ++request
    loading = true
    try {
      const result = await webRequest<PerformanceHistory>(`/${appId}/analytics?range=${next}`)
      if (id === request) {
        history = result
        error = ''
      }
    } catch (e) {
      if (id === request) error = webError(e)
    } finally {
      if (id === request) loading = false
    }
  }
  function inspect(fraction: number) {
    if (!history?.points.length) return
    const at = history.start + fraction * (history.end - history.start)
    cursor = history.points.reduce(
      (best, point, i, points) => (Math.abs(point.at - at) < Math.abs(points[best]!.at - at) ? i : best),
      0
    )
  }
  onMount(() => {
    void refresh()
    const timer = setInterval(() => {
      if (!document.hidden && !loading) void refresh()
    }, 60000)
    return () => {
      ++request
      clearInterval(timer)
    }
  })
</script>

<section class="web-panel analytics">
  <div class="heading">
    <div>
      <h2>Performance</h2>
      <p>Mesures des services publiés, conservées 7 jours. 100 % de CPU correspond à un cœur.</p>
    </div>
    <div class="period" aria-label="Période">
      {#each windows as option}
        <button type="button" aria-pressed={period === option.key} onclick={() => refresh(option.key)}
          >{option.label}</button
        >
      {/each}
    </div>
  </div>
  {#if error}<div class="web-alert web-alert--error" role="alert">
      {error} <button type="button" class="web-button" onclick={() => refresh()}>Réessayer</button>
    </div>{/if}
  {#if history?.points.length}
    <div class="reading">
      <label for="analytics-reading">Mesure du <strong>{performanceTime(history.points[index]!.at)}</strong></label>
      <input
        id="analytics-reading"
        aria-label="Parcourir les mesures"
        aria-valuetext={performanceTime(history.points[index]!.at)}
        type="range"
        min="0"
        max={history.points.length - 1}
        value={index}
        oninput={(e) => (cursor = Number(e.currentTarget.value))}
      />
      <button class="web-button" type="button" onclick={() => (cursor = null)}>Dernière mesure</button>
    </div>
    {#if history.end - history.points[history.points.length - 1]!.at > 180}<p class="web-help">
        La collecte ne fournit plus de mesures récentes pour cette application.
      </p>{/if}
    <div class="charts">
      {#each charts as chart}<WebPerformanceChart {...chart} {history} {index} oninspect={inspect} />{/each}
    </div>
    <p class="foot">
      Un relevé par minute. {history.interval === 60
        ? 'Chaque point correspond à un relevé.'
        : `Les relevés sont regroupés par ${history.interval / 60} minutes.`} Les interruptions de collecte apparaissent en
      blanc sur les courbes.
    </p>
  {:else if loading}<p class="web-help" role="status">Chargement des mesures…</p>
  {:else if history}<p class="web-help">
      Aucune mesure sur cette période. La collecte démarre lorsque les services publiés sont en cours d’exécution.
    </p>{/if}
</section>

<style>
  h2 {
    margin: 0;
  }
  p {
    font-size: 0.8rem;
    color: var(--web-muted);
    margin: 0.3rem 0 0;
  }
  .heading,
  .reading {
    display: flex;
    align-items: center;
    justify-content: space-between;
    flex-wrap: wrap;
    gap: 0.85rem;
  }
  .period {
    display: inline-flex;
    gap: 0.15rem;
    border: 1px solid var(--web-border);
    border-radius: 7px;
    padding: 0.2rem;
  }
  .period button {
    color: var(--web-muted);
    background: transparent;
    padding: 0.3rem 0.6rem;
    font: inherit;
    font-size: 0.8rem;
    border-radius: 4px;
    cursor: pointer;
    border: 1px solid transparent;
  }
  .period button[aria-pressed='true'] {
    color: var(--web-accent);
    background: color-mix(in srgb, var(--web-accent) 12%, transparent);
    border-color: color-mix(in srgb, var(--web-accent) 30%, transparent);
  }
  .reading {
    margin: 1.1rem 0;
    font-size: 0.8rem;
    justify-content: flex-start;
  }
  .reading input {
    flex: 1;
    min-width: 5rem;
    max-width: 19rem;
    accent-color: var(--web-accent);
  }
  .charts {
    display: grid;
    grid-template-columns: repeat(auto-fit, minmax(min(100%, 17.5rem), 1fr));
    gap: 0.9rem;
  }
  .foot {
    margin-top: 0.9rem;
    font-size: 0.74rem;
  }
</style>
