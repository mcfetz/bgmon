<script lang="ts">
	import { onMount } from 'svelte';
	import { page } from '$app/state';
	import Arrow from '#lib/next/Arrow.svelte';
	import Digits from '#lib/next/Digits.svelte';
	import {
		ageText,
		decimal,
		MINUTE,
		trendOf,
		ZONE_LABEL,
		zoneOf,
		type Zone
	} from '#lib/next/glucose.js';
	import { getShell } from '#lib/next/shell.svelte.js';

	interface FamilyData {
		current: { sgv: number | null; direction: string | null; timestamp: string | null };
		stats: { mean: number | null; tir_percent: number | null };
	}

	const LIMITS = { critical_low: 54, low: 70, high: 180, critical_high: 250 };
	const STALE_AFTER = 15 * MINUTE;

	const shell = getShell();

	let data = $state.raw<FamilyData | null>(null);
	let problem = $state('');
	let invalid = $state(false);
	let clock = $state(Date.now());

	const sgv = $derived(data?.current.sgv ?? null);
	const measured = $derived(
		data?.current.timestamp ? new Date(data.current.timestamp).getTime() : null
	);
	const stale = $derived(sgv === null || measured === null || clock - measured > STALE_AFTER);
	const zone = $derived<Zone>(stale || sgv === null ? 'still' : zoneOf(sgv, LIMITS));
	const trend = $derived(stale ? null : trendOf(data?.current.direction));
	const headline = $derived.by(() => {
		if (sgv === null) return 'Kein Messwert';
		if (stale) return 'Veraltet';
		return trend ? `${ZONE_LABEL[zone]}, ${trend.text}` : ZONE_LABEL[zone];
	});

	$effect(() => {
		shell.zone = zone;
		return () => (shell.zone = null);
	});

	async function load() {
		clock = Date.now();
		if (document.visibilityState !== 'visible') return;
		try {
			const res = await fetch(`/api/family/${encodeURIComponent(page.params.token ?? '')}`);
			if (res.status === 404) {
				invalid = true;
				data = null;
				return;
			}
			if (!res.ok) {
				problem = `Der Server antwortet gerade nicht (Fehler ${res.status}).`;
				return;
			}
			data = await res.json();
			problem = '';
			invalid = false;
			clock = Date.now();
		} catch {
			problem = 'Keine Verbindung zum Server.';
		}
	}

	onMount(() => {
		void load();
		const poll = setInterval(load, 30_000);
		const tick = setInterval(() => (clock = Date.now()), 5000);
		document.addEventListener('visibilitychange', load);
		return () => {
			clearInterval(poll);
			clearInterval(tick);
			document.removeEventListener('visibilitychange', load);
		};
	});
</script>

<svelte:head><title>Familienansicht, bgmon</title></svelte:head>

<div class="family">
	{#if invalid}
		<h1>Dieser Link ist ungültig</h1>
		<p class="meta">Bitte lass dir einen neuen Link schicken.</p>
	{:else if data}
		<p class="sr" aria-live="polite">
			{sgv === null ? headline : `${Math.round(sgv)} Milligramm pro Deziliter, ${headline}`}
		</p>
		<div class="reading" class:stale>
			<Digits value={sgv} size="min(34vw, 26svh, 170px)" />
			{#if trend}<Arrow {trend} size={56} />{/if}
		</div>
		<h1>{headline}</h1>
		<p class="meta">mg/dL{measured === null ? '' : `, ${ageText(clock - measured)}`}</p>
		{#if problem}<p class="c-error" role="alert">{problem}</p>{/if}
		<div class="stats">
			<div class="c-row">
				<span>Im Zielbereich<small>letzte 24 Stunden</small></span>
				<span class="c-value">
					{data.stats.tir_percent === null ? 'keine Daten' : `${decimal(data.stats.tir_percent)} %`}
				</span>
			</div>
			<div class="c-row">
				<span>Durchschnitt<small>letzte 24 Stunden</small></span>
				<span class="c-value">
					{data.stats.mean === null ? 'keine Daten' : `${Math.round(data.stats.mean)} mg/dL`}
				</span>
			</div>
		</div>
	{:else if problem}
		<p class="c-error" role="alert">{problem}</p>
		<button class="c-secondary" type="button" onclick={load}>Erneut versuchen</button>
	{:else}
		<p class="meta">Lädt …</p>
	{/if}
</div>

<style>
	.family {
		display: flex;
		flex: 1;
		flex-direction: column;
		justify-content: center;
		min-height: 0;
		padding: 24px 24px max(env(safe-area-inset-bottom, 0px), 24px);
		overflow: hidden auto;
	}

	.reading {
		display: flex;
		align-items: center;
		gap: 14px;
		transition: opacity 0.4s;
	}

	.reading.stale {
		opacity: 0.45;
	}

	h1 {
		margin-top: 8px;
		color: var(--ink);
		font-size: 24px;
		letter-spacing: -0.01em;
	}

	.meta {
		margin-top: 4px;
		color: var(--muted);
		font-size: 17px;
		font-variant-numeric: tabular-nums;
	}

	.stats {
		margin-top: 40px;
	}

	.sr {
		position: absolute;
		width: 1px;
		height: 1px;
		overflow: hidden;
		clip-path: inset(50%);
	}
</style>
