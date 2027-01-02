<script lang="ts">
	import { onMount, untrack } from 'svelte';
	import type { GlucoseReading } from '#lib/api/dashboard.js';
	import type { LogEntry } from '#lib/api/log.js';
	import Curve from '#lib/next/Curve.svelte';
	import {
		clockTime,
		gapLimit,
		isInGap,
		isOwnEntry,
		marksFrom,
		MINUTE,
		sampleAt,
		type Sample
	} from '#lib/next/glucose.js';
	import {
		dayLabel,
		DEFAULT_FILTERS,
		FILTER_LABEL,
		groupByDay,
		insulinWindows,
		rangeLabel,
		rangeOf,
		type Filters,
		type Span
	} from '#lib/next/history.js';
	import Icon from '#lib/next/Icon.svelte';
	import LogEditor from '#lib/next/LogEditor.svelte';
	import LogList from '#lib/next/LogList.svelte';
	import Page from '#lib/next/Page.svelte';
	import Segments from '#lib/next/Segments.svelte';
	import { request } from '#lib/next/request.js';
	import { getShell } from '#lib/next/shell.svelte.js';
	import { pendingLogEntries, sortLogsByCreatedAtDesc } from '#lib/stores/pendingLogs.js';

	const SPANS: { value: Span; text: string }[] = [
		{ value: 'day', text: 'Tag' },
		{ value: 'week', text: 'Woche' }
	];

	const FILTERS = Object.keys(FILTER_LABEL) as (keyof Filters)[];

	const shell = getShell();
	const live = shell.live;

	let span = $state<Span>('day');
	let offset = $state(0);
	let samples = $state.raw<Sample[]>([]);
	let logs = $state.raw<LogEntry[]>([]);
	let loading = $state(true);
	let error = $state('');
	let scrub = $state<number | null>(null);
	let filters = $state<Filters>({ ...DEFAULT_FILTERS });
	let selected = $state.raw<LogEntry | null>(null);
	let markedId = $state<number | null>(null);
	let latest = 0;
	let actionHours = $state<number | null>(null);
	let showForecasts = $state(false);
	let forecasts = $state.raw<Sample[]>([]);

	const waiting = $derived($pendingLogEntries.length);
	const range = $derived(rangeOf(span, offset, live.clock));
	const label = $derived(rangeLabel(span, range, live.clock));
	const today = $derived(span === 'day' && offset === 0);
	const windows = $derived(span === 'day' && actionHours ? insulinWindows(logs, actionHours) : []);
	const marks = $derived(span === 'day' ? marksFrom(logs.filter(isOwnEntry)) : []);
	const groups = $derived.by(() => {
		const from = range.start.getTime();
		const within = (log: LogEntry, to: Date) => {
			const t = new Date(log.created_at).getTime();
			return t >= from && t <= to.getTime();
		};
		return groupByDay(
			sortLogsByCreatedAtDesc([
				...logs.filter((log) => within(log, range.full)),
				...$pendingLogEntries.filter((log) => within(log, range.end))
			]),
			filters,
			live.clock
		);
	});
	const markedLog = $derived(
		groups.flatMap((group) => group.logs).find((log) => log.id === markedId)
	);
	const markedAt = $derived(markedLog ? new Date(markedLog.created_at).getTime() : null);
	const at = $derived(scrub ?? markedAt);
	const reading = $derived.by(() => {
		if (at === null) return '';
		const day = span === 'week' ? `${dayLabel(new Date(at), live.clock)}, ` : '';
		const gap = gapLimit(samples);
		const last = samples[samples.length - 1];
		const covered =
			last && at <= last.t + gap && at >= samples[0].t - gap && !isInGap(samples, at, gap);
		const value = covered ? sampleAt(samples, at) : null;
		return `${day}${clockTime(at)} Uhr: ${value === null ? 'kein Wert' : `${Math.round(value)} mg/dL`}`;
	});
	const active = $derived.by(() => {
		if (scrub === null) return markedLog?.id ?? null;
		let id: number | null = null;
		let nearest = 20 * MINUTE;
		for (const log of groups.flatMap((group) => group.logs)) {
			const distance = Math.abs(new Date(log.created_at).getTime() - scrub);
			if (distance <= nearest) {
				id = log.id;
				nearest = distance;
			}
		}
		return id;
	});

	/** Antworten eines inzwischen verlassenen Zeitraums werden verworfen. */
	async function load() {
		const id = ++latest;
		const { start, end } = rangeOf(span, offset, Date.now());
		const query = new URLSearchParams({ start: start.toISOString(), end: end.toISOString() });
		loading = true;
		error = '';
		const [readings, entries] = await Promise.all([
			request<GlucoseReading[]>(`/api/dashboard/history?${query}`),
			request<LogEntry[]>(`/api/log/?${query}`)
		]);
		if (id !== latest) return;
		loading = false;
		if (!readings.ok) error = readings.error;
		else if (!entries.ok) error = entries.error;
		samples = readings.ok
			? readings.data
					.flatMap((r) =>
						r.sgv !== null && r.timestamp ? [{ t: new Date(r.timestamp).getTime(), v: r.sgv }] : []
					)
					.sort((a, b) => a.t - b.t)
			: [];
		logs = entries.ok ? entries.data : [];
	}

	$effect(() => {
		void [span, offset, shell.saved, waiting];
		untrack(() => void load());
	});

	onMount(async () => {
		const settings = await request<{ insulin_action_hours: number }>('/api/settings/global');
		if (settings.ok) actionHours = settings.data.insulin_action_hours;
	});

	$effect(() => {
		if (!today || !showForecasts) return;
		void live.last?.t;
		let outdated = false;
		void request<{ timestamp: string; predicted_sgv: number }[]>(
			'/api/dashboard/predictions/history?horizon=30&hours=24'
		).then((result) => {
			if (outdated) return;
			if (result.ok) {
				forecasts = result.data.map((p) => ({
					t: new Date(p.timestamp).getTime(),
					v: p.predicted_sgv
				}));
			} else {
				showForecasts = false;
				shell.say(result.error);
			}
		});
		return () => (outdated = true);
	});

	$effect(() => {
		if (scrub !== null) markedId = null;
	});

	function mark(log: LogEntry) {
		markedId = markedId === log.id ? null : log.id;
	}

	function page(step: number) {
		markedId = null;
		offset += step;
	}

	function edit(log: LogEntry) {
		selected = log;
		shell.open('Eintrag', editor);
	}

	function done(log: LogEntry, message: string) {
		if (shell.sheet?.content === editor && selected === log) shell.close();
		shell.say(message);
		void live.refresh();
		void load();
	}

	function selectSpan(next: Span) {
		markedId = null;
		span = next;
		offset = 0;
	}
</script>

{#snippet editor()}
	{#if selected}
		{@const log = selected}
		{#key log}
			<LogEditor {log} onclose={shell.close} ondone={(message) => done(log, message)} />
		{/key}
	{/if}
{/snippet}

{#snippet spans()}
	<div class="spans">
		<Segments label="Zeitraum" options={SPANS} value={span} onselect={selectSpan} />
	</div>
{/snippet}

{#snippet chart()}
	<div class="pager">
		<button type="button" aria-label="Zurückblättern" onclick={() => page(1)}>
			<Icon name="back" />
		</button>
		<p aria-live="polite">{reading || label}</p>
		<button type="button" aria-label="Vorblättern" disabled={offset === 0} onclick={() => page(-1)}>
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
			{windows}
			compare={today && showForecasts ? forecasts : []}
			marked={markedAt}
			valueText={reading || label}
			bind:scrub
		/>
		{#if !loading && !error && samples.length === 0}<p>Keine Werte in diesem Zeitraum</p>{/if}
	</div>
{/snippet}

<Page title="Verlauf" action={spans} top={chart}>
	{#if error}
		<p class="c-error" role="alert">{error}</p>
		<button class="c-secondary" type="button" onclick={load}>Erneut versuchen</button>
	{/if}

	{#if today}
		<label class="c-row">
			<span>Frühere Prognosen (30 min)</span>
			<input class="c-switch" type="checkbox" bind:checked={showForecasts} />
		</label>
	{/if}

	<div class="filters" role="group" aria-label="Einträge filtern">
		{#each FILTERS as type (type)}
			<button
				type="button"
				aria-pressed={filters[type]}
				onclick={() => (filters[type] = !filters[type])}
			>
				{FILTER_LABEL[type]}
			</button>
		{/each}
	</div>

	<LogList {groups} {active} marked={markedId} onmark={mark} onopen={edit} />
	{#if !loading && !error && groups.length === 0}
		<p class="c-hint">Keine Einträge in diesem Zeitraum</p>
	{/if}
</Page>

<style>
	.spans {
		width: 164px;
		margin-right: -8px;
	}

	.pager {
		display: flex;
		align-items: center;
		justify-content: space-between;
		margin: 0 -14px;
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
		height: clamp(160px, 27svh, 260px);
		flex-direction: column;
		margin: 0 -24px 8px;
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

	.filters {
		display: flex;
		gap: 3px;
		margin: 0 -18px 20px;
		overflow-x: auto;
		scrollbar-width: none;
	}

	.filters button {
		flex: 1 0 auto;
		min-width: 44px;
		height: 44px;
		padding: 0 4px;
		color: var(--muted);
		font-size: 13px;
		font-weight: 600;
		transition:
			color 0.25s,
			background 0.25s;
	}

	.filters button[aria-pressed='true'] {
		background: var(--press);
		color: var(--ink);
	}
</style>
