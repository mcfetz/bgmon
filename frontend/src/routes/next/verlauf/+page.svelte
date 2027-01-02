<script lang="ts">
	import { untrack } from 'svelte';
	import { fetchHistoryRange } from '#lib/api/dashboard.js';
	import { fetchLogsRange, type LogEntry } from '#lib/api/log.js';
	import Curve from '#lib/next/Curve.svelte';
	import {
		clockTime,
		gapLimit,
		isInGap,
		isOwnEntry,
		marksFrom,
		sampleAt,
		type Sample
	} from '#lib/next/glucose.js';
	import { dayLabel, rangeLabel, rangeOf, type Span } from '#lib/next/history.js';
	import Icon from '#lib/next/Icon.svelte';
	import Page from '#lib/next/Page.svelte';
	import Segments from '#lib/next/Segments.svelte';
	import { getShell } from '#lib/next/shell.svelte.js';

	const SPANS: { value: Span; text: string }[] = [
		{ value: 'day', text: 'Tag' },
		{ value: 'week', text: 'Woche' }
	];

	const shell = getShell();
	const live = shell.live;

	let span = $state<Span>('day');
	let offset = $state(0);
	let samples = $state.raw<Sample[]>([]);
	let logs = $state.raw<LogEntry[]>([]);
	let loading = $state(true);
	let error = $state('');
	let scrub = $state<number | null>(null);
	let request = 0;

	const range = $derived(rangeOf(span, offset, live.clock));
	const label = $derived(rangeLabel(span, range, live.clock));
	const marks = $derived(span === 'day' ? marksFrom(logs.filter(isOwnEntry)) : []);
	const value = $derived(
		scrub === null || isInGap(samples, scrub, gapLimit(samples)) ? null : sampleAt(samples, scrub)
	);
	const reading = $derived.by(() => {
		if (scrub === null) return '';
		const day = span === 'week' ? `${dayLabel(new Date(scrub), live.clock)}, ` : '';
		const text = value === null ? 'kein Wert' : `${Math.round(value)} mg/dL`;
		return `${day}${clockTime(scrub)} Uhr: ${text}`;
	});

	/** Antworten eines inzwischen verlassenen Zeitraums werden verworfen. */
	async function load() {
		const id = ++request;
		const { start, end } = rangeOf(span, offset, Date.now());
		loading = true;
		error = '';
		try {
			const [readings, entries] = await Promise.all([
				fetchHistoryRange(start.toISOString(), end.toISOString()),
				fetchLogsRange(start.toISOString(), end.toISOString())
			]);
			if (id !== request) return;
			samples = readings
				.flatMap((r) =>
					r.sgv !== null && r.timestamp ? [{ t: new Date(r.timestamp).getTime(), v: r.sgv }] : []
				)
				.sort((a, b) => a.t - b.t);
			logs = entries;
		} catch {
			if (id === request) error = 'Keine Verbindung zum Server.';
		}
		if (id === request) loading = false;
	}

	$effect(() => {
		void [span, offset, shell.saved];
		untrack(() => void load());
	});

	function selectSpan(next: Span) {
		span = next;
		offset = 0;
	}
</script>

<Page title="Verlauf">
	<Segments label="Zeitraum" options={SPANS} value={span} onselect={selectSpan} />
	<div class="pager">
		<button type="button" aria-label="Zurückblättern" onclick={() => offset++}>
			<Icon name="back" />
		</button>
		<p aria-live="polite">{reading || label}</p>
		<button type="button" aria-label="Vorblättern" disabled={offset === 0} onclick={() => offset--}>
			<Icon name="next" />
		</button>
	</div>

	<div class="curve" class:loading>
		<Curve
			{samples}
			forecast={[]}
			{marks}
			limits={live.limits}
			zone="ok"
			now={range.full.getTime()}
			hours={range.hours}
			ahead={0}
			valueText={reading || label}
			bind:scrub
		/>
		{#if !loading && !error && samples.length === 0}<p>Keine Werte in diesem Zeitraum</p>{/if}
	</div>
	{#if error}
		<p class="c-error" role="alert">{error}</p>
		<button class="c-secondary" type="button" onclick={load}>Erneut versuchen</button>
	{/if}
</Page>

<style>
	.pager {
		display: flex;
		align-items: center;
		justify-content: space-between;
		margin: 4px -14px 0;
	}

	.pager button {
		display: grid;
		width: 44px;
		height: 44px;
		place-items: center;
		transition: opacity 0.2s;
	}

	.pager button:disabled {
		opacity: 0.25;
	}

	.pager p {
		color: var(--ink);
		font-size: 17px;
		font-variant-numeric: tabular-nums;
		font-weight: 600;
	}

	.curve {
		display: flex;
		position: relative;
		height: 240px;
		flex-direction: column;
		margin: 0 -24px 20px;
		transition: opacity 0.25s;
	}

	.curve.loading {
		opacity: 0.45;
	}

	.curve > p {
		position: absolute;
		inset: 90px 0 auto;
		color: var(--muted);
		text-align: center;
	}
</style>
