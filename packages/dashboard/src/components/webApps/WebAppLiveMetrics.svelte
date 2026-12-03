<script lang="ts">
  import { onMount } from 'svelte'
  import { webRequest } from '$lib/webApps'
  import { formatMeasure, type PerformanceMetric } from '$lib/webPerformance'

  export let appId: string
  export let onhistory: (() => void) | undefined = undefined

  type Key = Exclude<PerformanceMetric, 'cpuPeak' | 'ramPeak'>
  type Live = { now: number; latest: (Record<Key, number | null> & { at: number }) | null }
  const metrics: { key: Key; label: string }[] = [
    { key: 'cpu', label: 'CPU' },
    { key: 'ram', label: 'RAM' },
    { key: 'rx', label: 'Réseau entrant' },
    { key: 'tx', label: 'Réseau sortant' },
    { key: 'pids', label: 'Processus et threads' },
  ]
  let live: Live | null = null
  let age = Infinity
  let failed = false
  $: fresh = !!live?.latest && age <= 30 && !failed
  $: status = failed
    ? 'Actualisation interrompue'
    : !live
      ? 'Chargement…'
      : !live.latest
        ? 'En attente de mesures'
        : fresh
          ? 'En direct'
          : 'Mesure ancienne'
  const time = (at: number) =>
    new Date(at * 1000).toLocaleTimeString('fr-FR', {
      hour: '2-digit',
      minute: '2-digit',
      second: '2-digit',
    })

  onMount(() => {
    let stopped = false
    let received = 0
    let pending: AbortController | null = null
    function updateAge() {
      age = live?.latest ? live.now - live.latest.at + (performance.now() - received) / 1000 : Infinity
    }
    async function refresh() {
      if (document.hidden || stopped) return
      updateAge()
      if (pending) return
      pending = new AbortController()
      const current = pending
      const timeout = setTimeout(() => current.abort(), 8000)
      try {
        const value = await webRequest<Live>(`/${appId}/analytics?range=live`, { signal: current.signal })
        if (stopped) return
        live = value
        received = performance.now()
        failed = false
        updateAge()
      } catch {
        if (!stopped) failed = true
      } finally {
        clearTimeout(timeout)
        pending = null
      }
    }
    void refresh()
    const timer = setInterval(refresh, 10000)
    document.addEventListener('visibilitychange', refresh)
    return () => {
      stopped = true
      clearInterval(timer)
      document.removeEventListener('visibilitychange', refresh)
      pending?.abort()
    }
  })
</script>

<section class="live" aria-label="Ressources en direct">
  <header>
    <div class="heading">
      <h2>Ressources en direct</h2>
      <span class="status" class:fresh><i aria-hidden="true"></i>{status}</span>
    </div>
    <div class="actions">
      {#if live?.latest}<time datetime={new Date(live.latest.at * 1000).toISOString()}>{time(live.latest.at)}</time
        >{/if}
      {#if onhistory}<button type="button" class="web-button" onclick={onhistory}>Voir les graphiques</button>{/if}
    </div>
  </header>
  <dl>
    {#each metrics as metric}
      {@const parts = formatMeasure(metric.key, live?.latest?.[metric.key]).split(' ')}
      <div>
        <dt>{metric.label}</dt>
        <dd>
          {parts[0]}{#if parts.length > 1}<small>{parts.slice(1).join(' ')}</small>{/if}
        </dd>
      </div>
    {/each}
  </dl>
</section>

<style>
  .live {
    margin: 0 0 1.25rem;
    padding: 1.1rem 1.25rem 1.25rem;
    border: 1px solid var(--web-border);
    border-radius: 9px;
    background: var(--web-surface);
  }
  header,
  .heading,
  .actions,
  .status {
    display: flex;
    align-items: center;
    flex-wrap: wrap;
  }
  header {
    gap: 0.6rem 1rem;
    justify-content: space-between;
  }
  .heading,
  .actions {
    gap: 0.4rem 0.8rem;
  }
  .live h2 {
    margin: 0;
    font-size: 1.05rem;
    font-weight: 650;
  }
  .status,
  time {
    font-size: 0.75rem;
    color: var(--web-muted);
  }
  .status {
    gap: 0.35rem;
  }
  .status i {
    width: 0.44rem;
    height: 0.44rem;
    border-radius: 50%;
    background: currentColor;
  }
  .status.fresh {
    color: var(--app-success, #50c997);
  }
  dl {
    display: grid;
    grid-template-columns: repeat(5, minmax(0, 1fr));
    margin: 0.95rem 0 0;
    border-top: 1px solid var(--web-border);
  }
  dl div {
    min-width: 0;
    padding: 0.8rem 0.7rem 0;
    border-inline-start: 1px solid var(--web-border);
  }
  dl div:first-child {
    padding-left: 0;
    border: 0;
  }
  dt {
    color: var(--web-muted);
    font-weight: 550;
    font-size: 0.8rem;
  }
  dd {
    margin: 0.2rem 0 0;
    color: var(--app-text, #eee);
    font-weight: 650;
    font-size: clamp(1.9rem, 3vw, 3rem);
    line-height: 1.1;
    letter-spacing: -0.045em;
  }
  dd,
  time {
    font-variant-numeric: tabular-nums;
  }
  dd small {
    margin-left: 0.23em;
    font-weight: 500;
    font-size: 0.45em;
    letter-spacing: 0;
    color: var(--web-muted);
    white-space: nowrap;
  }
  @media (max-width: 980px) {
    dl {
      grid-template-columns: repeat(3, minmax(0, 1fr));
      row-gap: 0.65rem;
    }
    dl div:nth-child(4) {
      padding-left: 0;
      border-inline-start: 0;
    }
  }
  @media (max-width: 620px) {
    .live {
      padding: 0.9rem;
    }
    dl {
      grid-template-columns: repeat(2, minmax(0, 1fr));
      row-gap: 0.5rem;
    }
    dl div:nth-child(4) {
      padding-left: 0.7rem;
      border-inline-start: 1px solid var(--web-border);
    }
    dl div:nth-child(odd) {
      padding-left: 0;
      border-inline-start: 0;
    }
    dl div:last-child {
      grid-column: 1/-1;
    }
  }
</style>
