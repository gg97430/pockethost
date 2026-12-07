<script lang="ts">
  import { onMount } from 'svelte'
  import { webRequest } from '$lib/webApps'
  import {
    formatMeasure,
    performanceTime,
    type PerformanceHistory,
    type PerformancePoint,
    type PerformanceSeries,
  } from '$lib/webPerformance'
  import WebPerformanceChart from './WebPerformanceChart.svelte'

  type Range = '1h' | '24h' | '7d'
  type App = { id: string; name: string; cpu: number | null; ram: number | null }
  type Overview = Omit<PerformanceHistory, 'points'> & {
    points: (PerformancePoint & { minApps: number; maxApps: number })[]
    apps: App[]
    totalApps: number
  }
  const periods = [
    { key: '1h', label: '1 h' },
    { key: '24h', label: '24 h' },
    { key: '7d', label: '7 jours' },
  ] as const
  const charts: { title: string; series: PerformanceSeries[] }[] = [
    {
      title: 'Processeur',
      series: [
        { key: 'cpu', label: 'Moyenne' },
        { key: 'cpuPeak', label: 'Pic' },
      ],
    },
    {
      title: 'Mémoire',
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
  ]
  const colors = ['#657cdb', '#389e89', '#d29743', '#aa78bc', '#618ca2', '#858995']
  const percent = new Intl.NumberFormat('fr-FR', { style: 'percent', maximumFractionDigits: 1 })
  let range: Range = '24h'
  let metric: 'cpu' | 'ram' = 'ram'
  let history: Overview | null = null
  let cursor: number | null = null
  let failure = false
  let pending: AbortController | null = null
  let disposed = false
  let loading = true
  $: points = history?.points || []
  $: index = cursor === null ? points.length - 1 : Math.max(0, Math.min(points.length - 1, cursor))
  $: last = points[points.length - 1]
  $: reading = points[index]
  $: measured = (history?.apps || []).filter((app) => app[metric] !== null)
  $: ranked = measured
    .map((app) => ({ id: app.id, name: app.name, value: app[metric]! }))
    .filter((app) => app.value > 0)
    .sort((a, b) => b.value - a.value || a.name.localeCompare(b.name, 'fr'))
  $: total = ranked.reduce((sum, app) => sum + app.value, 0)
  $: rest = ranked.slice(5)
  $: slices = [
    ...ranked.slice(0, 5),
    ...(rest.length
      ? [{ id: '', name: `Autres (${rest.length})`, value: rest.reduce((sum, app) => sum + app.value, 0) }]
      : []),
  ]
  function gradient(parts: typeof slices, sum: number) {
    if (!sum) return 'var(--web-border)'
    let end = 0
    return (
      'conic-gradient(' +
      parts
        .map((part, i) => {
          const start = end
          end += (part.value / sum) * 100
          return `${colors[i]} ${start}% ${end}%`
        })
        .join(',') +
      ')'
    )
  }
  function inspect(fraction: number) {
    if (!history || !points.length) return
    const target = history.start + Math.max(0, Math.min(1, fraction)) * (history.end - history.start)
    cursor = points.reduce(
      (best, p, i) => (Math.abs(p.at - target) < Math.abs(points[best]!.at - target) ? i : best),
      0
    )
  }
  async function load() {
    if (disposed || document.hidden || pending) return
    const controller = new AbortController()
    pending = controller
    const timeout = setTimeout(() => controller.abort(), 15000)
    try {
      const result = await webRequest<Overview>('/projects/analytics', { query: { range }, signal: controller.signal })
      if (disposed || pending !== controller) return
      const previousTime = cursor !== null ? points[index]?.at : null
      cursor = previousTime ? result.points.findIndex((p) => p.at >= previousTime) : null
      if (cursor === -1) cursor = null
      history = result
      failure = false
    } catch (error) {
      if (!disposed && pending === controller) {
        failure = true
        const status = (error as { status?: number })?.status
        if (status === 401 || status === 403) history = null
      }
    } finally {
      clearTimeout(timeout)
      if (pending === controller) {
        pending = null
        loading = false
      }
    }
  }
  function select(period: Range) {
    if (range === period) return
    pending?.abort()
    pending = null
    range = period
    history = null
    cursor = null
    failure = false
    loading = true
    void load()
  }
  onMount(() => {
    void load()
    const timer = setInterval(load, 60000)
    document.addEventListener('visibilitychange', load)
    return () => {
      disposed = true
      pending?.abort()
      clearInterval(timer)
      document.removeEventListener('visibilitychange', load)
    }
  })
</script>

<section class="overview" aria-labelledby="hosting-stats-title">
  <header>
    <div>
      <h2 id="hosting-stats-title">Statistiques des hébergements</h2>
      <p>Consommation cumulée des sites et workers de ce serveur. 100 % de CPU correspond à un cœur.</p>
    </div>
    <div class="switch" role="group" aria-label="Période des graphiques">
      {#each periods as period}<button
          type="button"
          aria-pressed={range === period.key}
          onclick={() => select(period.key)}>{period.label}</button
        >{/each}
    </div>
  </header>
  {#if failure}<div class="web-alert web-alert--error" role="alert">
      Actualisation des statistiques indisponible. <button class="web-button" onclick={load}>Réessayer</button>
    </div>{/if}
  {#if history && last && reading}
    <div class="chronology">
      <label for="hosting-reading">Mesure du <strong>{performanceTime(reading.at)}</strong></label>
      <input
        id="hosting-reading"
        aria-label="Parcourir les mesures des hébergements"
        aria-valuetext={performanceTime(reading.at)}
        type="range"
        min="0"
        max={points.length - 1}
        value={index}
        oninput={(e) => (cursor = Number(e.currentTarget.value))}
      />
      <span
        >{reading.minApps === reading.maxApps ? reading.minApps : `${reading.minApps}–${reading.maxApps}`} hébergement{reading.maxApps >
        1
          ? 's'
          : ''} mesuré{reading.maxApps > 1 ? 's' : ''}</span
      >
      {#if cursor !== null}<button class="text-button" type="button" onclick={() => (cursor = null)}
          >Dernière mesure</button
        >{/if}
    </div>
    <div class="grid">
      {#each charts as chart}<WebPerformanceChart {...chart} {history} {index} oninspect={inspect} />{/each}
      <section class="share">
        <div class="share-heading">
          <h3>Répartition par hébergement</h3>
          <div class="switch small" role="group" aria-label="Ressource du camembert">
            <button type="button" aria-pressed={metric === 'ram'} onclick={() => (metric = 'ram')}>RAM</button>
            <button type="button" aria-pressed={metric === 'cpu'} onclick={() => (metric = 'cpu')}>CPU</button>
          </div>
        </div>
        <p>Dernier relevé · {performanceTime(last.at)}</p>
        <div class="distribution">
          <div
            class="ring"
            style:background={gradient(slices, total)}
            role="img"
            aria-label={`Répartition de la ${metric === 'ram' ? 'mémoire' : 'charge CPU'}, total mesuré ${formatMeasure(metric, measured.length ? total : null)}. Détail dans la liste.`}
          >
            <div>
              <strong>{formatMeasure(metric, measured.length ? total : null)}</strong><small>Total mesuré</small>
            </div>
          </div>
          <ul>
            {#each slices as slice, i}<li>
                <i style:background={colors[i]}></i>{#if slice.id}<a
                    href={'/applications/' + slice.id}
                    title={slice.name}>{slice.name}</a
                  >{:else}<span>{slice.name}</span>{/if}
                <strong title={formatMeasure(metric, slice.value)}>{percent.format(slice.value / total)}</strong>
              </li>{:else}<li class="empty-pie">
                {measured.length ? 'Consommation mesurée nulle' : 'Aucune valeur mesurée'}
              </li>{/each}
          </ul>
        </div>
        {#if rest.length}<details>
            <summary>Détail des autres hébergements</summary>
            <ul>
              {#each rest as app}<li>
                  <a href={'/applications/' + app.id}>{app.name}</a><strong>{formatMeasure(metric, app.value)}</strong>
                </li>{/each}
            </ul>
          </details>{/if}
        <p>{measured.length} sur {history.totalApps} avec une mesure de {metric === 'ram' ? 'mémoire' : 'CPU'}.</p>
      </section>
    </div>
    {#if history.end - last.at > 180}<p role="status">La dernière mesure date du {performanceTime(last.at)}.</p>{/if}
  {:else if loading}<p role="status">Chargement des statistiques…</p>
  {:else if !failure}<p>Aucune mesure disponible sur cette période pour vos hébergements.</p>{/if}
</section>

<style>
  .overview {
    margin: 0 0 1.5rem;
    color: var(--app-text);
  }
  header,
  .share-heading,
  .chronology {
    display: flex;
    align-items: center;
    justify-content: space-between;
    flex-wrap: wrap;
    gap: 0.65rem 1rem;
  }
  h2,
  h3,
  p {
    margin: 0;
  }
  h2 {
    font-size: 1.2rem;
  }
  h3 {
    font-size: 0.96rem;
  }
  p,
  .chronology,
  .text-button,
  summary {
    font-size: 0.78rem;
  }
  p {
    color: var(--web-muted);
    margin: 0.35rem 0;
  }
  .switch {
    display: inline-flex;
    gap: 2px;
    padding: 3px;
    border: 1px solid var(--web-border);
    border-radius: 7px;
    background: var(--web-surface);
  }
  .switch button {
    padding: 0.28rem 0.65rem;
    border: 0;
    border-radius: 4px;
    background: transparent;
    color: var(--web-muted);
    font: inherit;
    font-size: 0.8rem;
    cursor: pointer;
  }
  .switch button[aria-pressed='true'] {
    background: color-mix(in srgb, var(--web-accent) 15%, transparent);
    color: var(--web-accent);
    font-weight: 650;
  }
  .chronology {
    justify-content: flex-start;
    margin: 0.85rem 0;
    color: var(--web-muted);
  }
  .chronology strong,
  .ring strong,
  li strong {
    font-variant-numeric: tabular-nums;
    color: var(--app-text);
  }
  input {
    accent-color: var(--web-accent);
    max-width: 13rem;
    min-width: 5rem;
    flex: 1;
  }
  .text-button,
  summary {
    color: var(--web-accent);
    cursor: pointer;
  }
  .text-button {
    background: transparent;
    border: 0;
  }
  .grid {
    display: grid;
    grid-template-columns: repeat(2, minmax(0, 1fr));
    gap: 0.8rem;
  }
  .share {
    padding: 1rem;
    min-width: 0;
    border: 1px solid var(--web-border);
    border-radius: 8px;
    background: var(--web-surface);
  }
  .small button {
    font-size: 0.72rem;
    padding: 0.15rem 0.4rem;
  }
  .distribution {
    display: grid;
    grid-template-columns: minmax(5rem, 8rem) minmax(0, 1fr);
    align-items: center;
    gap: 1.1rem;
    margin: 0.7rem 0;
  }
  .ring {
    border-radius: 50%;
    aspect-ratio: 1;
    display: grid;
    place-items: center;
  }
  .ring div {
    display: flex;
    flex-direction: column;
    align-items: center;
    justify-content: center;
    width: 72%;
    height: 72%;
    border-radius: 50%;
    background: var(--web-surface);
  }
  .ring strong {
    font-size: clamp(0.8rem, 1.3vw, 1.1rem);
  }
  .ring small {
    font-size: 0.64rem;
    color: var(--web-muted);
  }
  ul {
    list-style: none;
    margin: 0;
    padding: 0;
  }
  li {
    display: flex;
    gap: 0.45rem;
    align-items: baseline;
    margin: 0.22rem 0;
    font-size: 0.77rem;
  }
  li i {
    flex: 0 0 0.55rem;
    height: 0.55rem;
    border-radius: 50%;
  }
  li a,
  li span {
    color: var(--app-text);
    overflow: hidden;
    text-overflow: ellipsis;
    white-space: nowrap;
  }
  li strong {
    margin-left: auto;
    white-space: nowrap;
  }
  details ul {
    max-height: 12rem;
    overflow: auto;
  }
  .empty-pie {
    color: var(--web-muted);
  }
  @media (max-width: 820px) {
    .grid {
      grid-template-columns: 1fr;
    }
  }
  @media (max-width: 420px) {
    .distribution {
      grid-template-columns: 5.25rem minmax(0, 1fr);
      gap: 0.7rem;
    }
  }
</style>
