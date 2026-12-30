<script lang="ts">
	import { onMount } from 'svelte';
	import { goto } from '$app/navigation';
	import { page } from '$app/state';
	import ReportView from '#lib/components/report/ReportView.svelte';
	import { fetchReport, ReportHttpError, type ReportData } from '#lib/api/report.js';
	import { defaultBerlinReportDates } from '#lib/utils/reportDates.js';
	import { printIsUnavailable, readPrintEnvironment } from '#lib/utils/printSupport.js';

	const defaultDates = defaultBerlinReportDates(new Date());
	const urlParams = page.url.searchParams;
	let start = $state<string>(urlParams.get('start') ?? defaultDates.start);
	let end = $state<string>(urlParams.get('end') ?? defaultDates.end);
	let report = $state<ReportData | null>(null);
	let loading = $state(false);
	let error = $state<string | null>(null);
	let loadSequence = 0;

	async function loadReport() {
		const sequence = ++loadSequence;
		loading = true;
		error = null;
		report = null;
		try {
			const nextReport = await fetchReport(start, end);
			if (sequence === loadSequence) report = nextReport;
		} catch (e) {
			if (e instanceof ReportHttpError && e.status === 401) {
				goto(`/login?next=${encodeURIComponent(`/report?start=${start}&end=${end}`)}`);
				return;
			}
			if (sequence === loadSequence) error = e instanceof Error ? e.message : String(e);
		} finally {
			if (sequence === loadSequence) loading = false;
		}
	}

	function invalidateReport() {
		loadSequence += 1;
		report = null;
		error = null;
		loading = false;
	}

	// Seit iOS 27 ist window.print() in der Home-Screen-App ein No-Op (WebKit-Bug 327504).
	// Dort fuehrt ein Link nach Safari: gleicher Bericht, dort druckt der Button.
	let iosStandalone = $state(false);
	const safariUrl = $derived(
		`${page.url.origin}/report?start=${encodeURIComponent(start)}&end=${encodeURIComponent(end)}`
	);

	function handlePrint() {
		window.print();
	}

	onMount(() => {
		iosStandalone = printIsUnavailable(readPrintEnvironment());
		loadReport();
	});
</script>

<svelte:head>
	<title>AGP-Bericht — bgmon</title>
</svelte:head>

<div class="report-page no-print">
	<div class="report-controls">
		<h1>AGP-Bericht</h1>
		<div class="date-controls">
			<label>
				Von
				<input type="date" bind:value={start} onchange={() => invalidateReport()} />
			</label>
			<label>
				Bis
				<input type="date" bind:value={end} onchange={() => invalidateReport()} />
			</label>
			<button class="btn-primary" onclick={loadReport} disabled={loading}>
				{loading ? 'Lade...' : 'Bericht erstellen'}
			</button>
		</div>
	</div>

	{#if error}
		<div class="error" role="alert">{error}</div>
	{/if}
</div>

{#if report}
	<div class="report-print-controls no-print">
		{#if iosStandalone}
			<a class="btn-print" href={safariUrl} target="_blank" rel="noopener">In Safari öffnen</a>
			<p class="print-hint" role="status">
				iOS kann seit Version 27 nicht mehr aus der Home-Screen-App drucken. Safari öffnet diesen
				Bericht mit dem gewählten Zeitraum — dort auf „Drucken / PDF“ tippen.
			</p>
		{:else}
			<button class="btn-print" onclick={handlePrint}>Drucken / PDF</button>
		{/if}
	</div>
	<ReportView {report} />
{:else if !loading && !error}
	<div class="empty">Keine Daten für diesen Zeitraum.</div>
{/if}

<style>
	.report-page {
		padding: calc(env(safe-area-inset-top, 0px) + 1rem) 1rem 1rem;
		max-width: 1200px;
		margin: 0 auto;
	}

	.report-controls {
		display: flex;
		flex-wrap: wrap;
		align-items: center;
		gap: 1rem;
		margin-bottom: 1rem;
	}

	h1 {
		font-size: 1.5rem;
		margin: 0;
	}

	.date-controls {
		display: flex;
		align-items: center;
		gap: 0.75rem;
		flex-wrap: wrap;
	}

	.date-controls label {
		display: flex;
		align-items: center;
		gap: 0.25rem;
		font-size: 0.9rem;
	}

	.date-controls input[type='date'] {
		padding: 0.4rem;
		border: 1px solid var(--color-border, #ccc);
		border-radius: 4px;
		background: var(--color-surface, #fff);
		color: var(--color-text, #000);
	}

	.btn-primary {
		padding: 0.5rem 1rem;
		background: var(--color-primary, #3b82f6);
		color: white;
		border: none;
		border-radius: 6px;
		cursor: pointer;
		font-size: 0.9rem;
	}

	.btn-primary:disabled {
		opacity: 0.6;
		cursor: not-allowed;
	}

	.btn-print {
		display: inline-block;
		text-decoration: none;
		padding: 0.5rem 1.5rem;
		background: var(--color-primary, #3b82f6);
		color: white;
		border: none;
		border-radius: 6px;
		cursor: pointer;
		font-size: 1rem;
		font-weight: 600;
	}

	.report-print-controls {
		padding: 0.5rem 1rem;
		text-align: right;
		max-width: 1200px;
		margin: 0 auto;
	}

	.print-hint {
		margin: 0.5rem 0 0;
		padding: 0.6rem 0.9rem;
		background: #fef3c7;
		color: #78350f;
		border-radius: 6px;
		font-size: 0.9rem;
		line-height: 1.4;
		text-align: left;
	}

	.error {
		padding: 0.75rem;
		background: #fee2e2;
		color: #991b1b;
		border-radius: 6px;
		margin-bottom: 1rem;
	}

	.empty {
		text-align: center;
		padding: 3rem;
		color: var(--color-text-muted, #888);
	}

	@media print {
		.no-print,
		.report-page,
		.report-print-controls {
			display: none !important;
		}
	}
</style>
