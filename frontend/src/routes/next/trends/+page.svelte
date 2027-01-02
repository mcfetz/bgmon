<script lang="ts">
	import { untrack } from 'svelte';
	import { fetchPrediction, type PredictionResponse, type StatsData } from '#lib/api/dashboard.js';
	import type { DashboardStatTile } from '#lib/dashboardTiles.js';
	import { decimal, HOUR } from '#lib/next/glucose.js';
	import Icon from '#lib/next/Icon.svelte';
	import Page from '#lib/next/Page.svelte';
	import RangeBar from '#lib/next/RangeBar.svelte';
	import Segments from '#lib/next/Segments.svelte';
	import { request } from '#lib/next/request.js';
	import { getShell } from '#lib/next/shell.svelte.js';
	import {
		shortestStock,
		stockItems,
		streakText,
		TILE_LABEL,
		TILE_ORDER
	} from '#lib/next/trends.js';

	const SPANS = [
		{ value: 1, text: 'Heute' },
		{ value: 7, text: '7 Tage' },
		{ value: 14, text: '14 Tage' },
		{ value: 30, text: '30 Tage' }
	];

	const ROWS = TILE_ORDER.filter((tile) => tile !== 'tir');

	const shell = getShell();
	const live = shell.live;

	let days = $state(1);
	let stats = $state.raw<StatsData | null>(null);
	let prediction = $state.raw<PredictionResponse | null>(null);
	let loading = $state(true);
	let error = $state('');
	let latest = 0;

	const stock = $derived(shortestStock(stockItems(stats?.insulin_stock)));
	const forecast = $derived(
		prediction?.status === 'ready' && !live.stale ? prediction.points.at(-1) : undefined
	);

	async function load() {
		const id = ++latest;
		const end = new Date();
		const start =
			days === 1
				? new Date(new Date(end).setHours(0, 0, 0, 0))
				: new Date(end.getTime() - days * 24 * HOUR);
		const query = new URLSearchParams({ start: start.toISOString(), end: end.toISOString() });
		loading = true;
		error = '';
		const result = await request<StatsData>(`/api/dashboard/stats?${query}`);
		if (id !== latest) return;
		loading = false;
		if (!result.ok) error = result.error;
		stats = result.ok ? result.data : null;
	}

	$effect(() => {
		void [days, shell.saved];
		untrack(() => void load());
	});

	$effect(() => {
		void [live.last?.t, shell.saved];
		untrack(() => {
			fetchPrediction(60)
				.then((result) => (prediction = result))
				.catch(() => (prediction = null));
		});
	});

	function valueOf(tile: DashboardStatTile, data: StatsData): string | null {
		switch (tile) {
			case 'gmi':
				return data.gmi === null ? null : `${decimal(data.gmi)} %`;
			case 'min-mean-max': {
				const values = [data.min, data.mean, data.max];
				return values.every((v) => v !== null)
					? values.map((v) => Math.round(v)).join(' / ')
					: null;
			}
			case 'prediction':
				return forecast ? `In 60 min etwa ${Math.round(forecast.predicted_sgv)}` : null;
			case 'daily-score':
				return data.daily_score ? `${data.daily_score.total} Punkte` : null;
			case 'streak':
				return data.streak_hours == null ? null : streakText(data.streak_hours);
			case 'badges': {
				const all = data.achievements;
				return all?.length ? `${all.filter((a) => a.unlocked).length} von ${all.length}` : null;
			}
			case 'readings':
				return data.readings ? String(data.readings) : null;
			case 'insulin-stock':
				return stock?.days == null
					? null
					: `${stock.name}, ${decimal(stock.days)} ${stock.days === 1 ? 'Tag' : 'Tage'}`;
			default:
				return null;
		}
	}
</script>

<Page title="Trends">
	<Segments
		label="Zeitraum"
		options={SPANS}
		value={days}
		onselect={(next: number) => (days = next)}
	/>

	{#if error}
		<p class="c-error" role="alert">{error}</p>
		<button class="c-secondary" type="button" onclick={load}>Erneut versuchen</button>
	{:else if stats}
		<div class="content" class:loading aria-busy={loading}>
			<section class="hero">
				{#if stats.tir_percent === null}
					<p class="none">keine Daten</p>
				{:else}
					<p class="big">{decimal(stats.tir_percent)}<span> %</span></p>
				{/if}
				<p class="caption">im Zielbereich</p>
				{#if stats.tir_percent !== null && stats.tir_below !== null && stats.tir_above !== null}
					<RangeBar below={stats.tir_below} inRange={stats.tir_percent} above={stats.tir_above} />
				{/if}
				<p class="c-hint">Zielbereich hier fest 70 bis 180 mg/dL</p>
			</section>

			<div class="c-group">
				{#each ROWS as tile (tile)}
					<div class="c-row">
						<span>{TILE_LABEL[tile]}</span>
						<span class="c-value" class:low={tile === 'insulin-stock' && stock?.low}>
							{valueOf(tile, stats) ?? 'keine Daten'}
						</span>
					</div>
				{/each}
				<a class="c-row" href="/report">
					<span>AGP-Bericht</span>
					<Icon name="next" />
				</a>
			</div>
		</div>
	{:else}
		<p class="c-hint">Lädt …</p>
	{/if}
</Page>

<style>
	.content {
		transition: opacity 0.25s;
	}

	.content.loading {
		opacity: 0.45;
	}

	.hero {
		padding: 16px 0 12px;
	}

	.big,
	.none {
		color: var(--ink);
		font-variant-numeric: tabular-nums;
		font-weight: 700;
		line-height: 1.1;
	}

	.big {
		font-size: 64px;
		letter-spacing: -0.02em;
	}

	.big span {
		font-size: 28px;
	}

	.none {
		font-size: 28px;
	}

	.caption {
		padding-bottom: 14px;
		color: var(--muted);
		font-size: 17px;
		font-weight: 550;
	}

	.c-value {
		white-space: nowrap;
	}

	.c-value.low {
		color: var(--ink);
		font-weight: 700;
	}
</style>
