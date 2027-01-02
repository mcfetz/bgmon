<script lang="ts">
	import type { StatsData } from '#lib/api/dashboard.js';
	import type { DashboardStatTile } from '#lib/dashboardTiles.js';
	import { fetchHorizons } from './forecast.js';
	import { BASE } from './paths.js';
	import {
		accuracyText,
		dateTimeText,
		scoreTips,
		stockItems,
		streakText,
		TILE_LABEL
	} from './trends.js';

	let { tile, stats, stale }: { tile: DashboardStatTile; stats: StatsData; stale: boolean } =
		$props();

	const week = $derived(stats.weekly_scores ?? []);
	const top = $derived(Math.max(100, ...week.map((day) => day.total)));
	const tips = $derived(scoreTips(stats.daily_score));
	const stock = $derived(stockItems(stats.insulin_stock));
	const badges = $derived(
		[...(stats.achievements ?? [])].sort((a, b) => Number(b.unlocked) - Number(a.unlocked))
	);

	const weekday = (iso: string) =>
		new Date(`${iso}T12:00:00`).toLocaleDateString('de-DE', { weekday: 'short' });
</script>

{#snippet row(label: string, value: string)}
	<div class="c-row"><span>{label}</span><span class="c-value">{value}</span></div>
{/snippet}

<h2>{TILE_LABEL[tile]}</h2>

{#if tile === 'daily-score'}
	{#if stats.daily_score}
		<div class="c-group">
			{@render row('Heute', `${stats.daily_score.total} Punkte`)}
			{#each stats.daily_score.breakdown as item, index (index)}
				{@render row(item.label, `+${item.points}`)}
			{/each}
		</div>
		{#if week.length}
			<div class="week">
				{#each week as day (day.date)}
					<div class:today={day.is_today}>
						<b>{day.total}</b>
						<i style:height="{(day.total / top) * 72}px"></i>
						<span>{weekday(day.date)}</span>
					</div>
				{/each}
			</div>
		{/if}
		{#if tips.length}
			<section class="c-group">
				<h3>Noch drin heute</h3>
				{#each tips as tip, index (index)}{@render row(tip.text, tip.points)}{/each}
			</section>
		{/if}
	{:else}
		<p class="c-hint">Noch keine Daten für heute.</p>
	{/if}
{:else if tile === 'streak'}
	<p class="c-hint">Zeit am Stück im Zielbereich.</p>
	{@render row('Aktuell', streakText(stats.streak_hours))}
	{@render row('Seit', dateTimeText(stats.streak_started_at))}
	{@render row('Rekord', streakText(stats.best_streak_hours))}
	{@render row('Rekord am', dateTimeText(stats.best_streak_achieved_at))}
{:else if tile === 'badges'}
	{#each badges as badge (badge.id)}
		<div class="c-row" class:locked={!badge.unlocked}>
			<span>{badge.icon} {badge.name}<small>{badge.description}</small></span>
			{#if !badge.unlocked}<span class="c-value">gesperrt</span>{/if}
		</div>
	{:else}
		<p class="c-hint">Noch keine Abzeichen.</p>
	{/each}
{:else if tile === 'prediction'}
	{#if stale}
		<p class="c-hint">Die Messwerte sind veraltet. Deshalb gibt es gerade keine Prognose.</p>
	{:else}
		{#await fetchHorizons()}
			<p class="c-hint">Lädt …</p>
		{:then horizons}
			{#each horizons as horizon (horizon.minutes)}
				<div class="c-row">
					<span>In {horizon.minutes} min<small>{accuracyText(horizon.mae)}</small></span>
					<span class="c-value">
						{horizon.value === null ? 'keine Prognose' : `etwa ${horizon.value} mg/dL`}
					</span>
				</div>
			{/each}
		{/await}
	{/if}
	<p class="c-hint">Nur eine Schätzung, kein Ersatz für eine Messung.</p>
{:else if tile === 'insulin-stock'}
	{#each stock as item (item.name)}
		<section class="c-group">
			<h3>{item.name}{item.days === null ? '' : `, noch ${Math.floor(item.days)} Tage`}</h3>
			{#each item.rows as [label, value] (label)}{@render row(label, value)}{/each}
		</section>
	{:else}
		<p class="c-hint">Es ist kein Vorrat hinterlegt.</p>
	{/each}
	<a class="c-secondary" href="{BASE}/mehr/vorraete">Vorräte bearbeiten</a>
{/if}

<style>
	h2 {
		padding: 4px 0 14px;
		color: var(--ink);
		font-size: 22px;
	}

	h3 {
		padding-bottom: 8px;
		color: var(--muted);
		font-size: 15px;
		font-weight: 600;
	}

	.locked {
		opacity: 0.5;
	}

	.week {
		display: grid;
		grid-template-columns: repeat(7, 1fr);
		align-items: end;
		gap: 8px;
		margin-bottom: 28px;
		color: var(--muted);
		font-size: 13px;
		font-variant-numeric: tabular-nums;
		text-align: center;
	}

	.week div {
		display: grid;
		gap: 4px;
	}

	.week i {
		display: block;
		min-height: 3px;
		border-radius: 6px;
		background: var(--line);
	}

	.week .today {
		color: var(--ink);
	}

	.week .today i {
		background: var(--ok);
	}
</style>
