<script lang="ts">
	import { onMount } from 'svelte';
	import Arrow from '#lib/next/Arrow.svelte';
	import Digits from '#lib/next/Digits.svelte';
	import { fetchHorizons, type Horizon } from '#lib/next/forecast.js';
	import { ageText, trendOf, ZONE_LABEL } from '#lib/next/glucose.js';
	import Icon from '#lib/next/Icon.svelte';
	import { HOME } from '#lib/next/paths.js';
	import { getShell } from '#lib/next/shell.svelte.js';
	import { WakeLock } from '#lib/next/wakeLock.svelte.js';

	const live = getShell().live;
	const lock = new WakeLock();

	let horizons = $state.raw<Horizon[]>([]);

	const trend = $derived(live.stale ? null : trendOf(live.current?.direction));
	const headline = $derived.by(() => {
		if (!live.loaded) return 'Lädt …';
		if (live.stale) return 'Veraltet';
		return trend ? `${ZONE_LABEL[live.zone]}, ${trend.text}` : ZONE_LABEL[live.zone];
	});

	onMount(() => {
		const stop = lock.watch();
		void lock.set(true);
		return stop;
	});

	$effect(() => {
		if (live.last === undefined || live.stale) return;
		void live.last.t;
		let outdated = false;
		void fetchHorizons().then((next) => {
			if (!outdated) horizons = next;
		});
		return () => {
			outdated = true;
			horizons = [];
		};
	});
</script>

<svelte:head><title>Große Anzeige, bgmon</title></svelte:head>

<header>
	<span>{lock.active ? 'Bildschirm bleibt an' : ''}</span>
	<a href={HOME} aria-label="Schließen"><Icon name="close" weight={2.2} /></a>
</header>

<section>
	<p class="sr" aria-live="polite">
		{live.last ? `${Math.round(live.last.v)} Milligramm pro Deziliter, ${headline}` : headline}
	</p>
	<div class="number" class:stale={live.stale}>
		<Digits value={live.last?.v ?? null} size="min(40vw, 34svh, 190px)" />
	</div>
	<div class="arrow-slot">
		{#if trend}<Arrow {trend} size={72} />{/if}
	</div>
	<h1>{headline}</h1>
	<p class="age">mg/dL{live.last ? `, ${ageText(live.clock - live.last.t)}` : ''}</p>
	{#if live.offline}<p class="age">Keine Verbindung zum Server</p>{/if}
</section>

<footer>
	{#if horizons.some((h) => h.value !== null)}
		<dl>
			{#each horizons as horizon (horizon.minutes)}
				<div>
					<dt>{horizon.minutes} min</dt>
					<dd>{horizon.value ?? '–'}</dd>
				</div>
			{/each}
		</dl>
		<p>Prognose, nur eine Schätzung</p>
	{/if}
</footer>

<style>
	header {
		display: flex;
		flex: none;
		align-items: center;
		justify-content: space-between;
		padding: 8px 12px 0 24px;
		color: var(--muted);
		font-size: 14px;
	}

	header a {
		display: grid;
		width: 48px;
		height: 48px;
		place-items: center;
		color: var(--ink);
	}

	section {
		display: flex;
		flex: 1;
		flex-direction: column;
		align-items: center;
		justify-content: center;
		min-height: 0;
		text-align: center;
	}

	.number {
		transition: opacity 0.4s;
	}

	.number.stale {
		opacity: 0.45;
	}

	.arrow-slot {
		height: 72px;
		margin: 12px 0;
	}

	h1 {
		padding: 0 24px;
		color: var(--ink);
		font-size: 24px;
		letter-spacing: -0.01em;
	}

	.age {
		margin-top: 4px;
		color: var(--muted);
		font-size: 17px;
		font-variant-numeric: tabular-nums;
	}

	footer {
		flex: none;
		min-height: 130px;
		padding: 0 24px max(env(safe-area-inset-bottom, 0px), 20px);
		color: var(--muted);
		font-size: 14px;
		text-align: center;
	}

	dl {
		display: grid;
		grid-template-columns: repeat(3, 1fr);
		margin: 0 0 8px;
	}

	dd {
		margin: 0;
		color: var(--ink);
		font-size: 34px;
		font-variant-numeric: tabular-nums;
		font-weight: 650;
	}

	.sr {
		position: absolute;
		width: 1px;
		height: 1px;
		overflow: hidden;
		clip-path: inset(50%);
	}
</style>
