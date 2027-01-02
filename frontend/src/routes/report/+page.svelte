<script lang="ts">
	import '#lib/next/theme.css';
	import '#lib/next/controls.css';
	import { onMount } from 'svelte';
	import { goto } from '$app/navigation';
	import { page } from '$app/state';
	import ReportView from '#lib/components/report/ReportView.svelte';
	import { apiFetch } from '#lib/auth.js';
	import { fetchReport, ReportHttpError, type ReportData } from '#lib/api/report.js';
	import Icon from '#lib/next/Icon.svelte';
	import { BASE } from '#lib/next/paths.js';
	import Segments from '#lib/next/Segments.svelte';
	import { defaultBerlinReportDates, subtractCalendarDays } from '#lib/utils/reportDates.js';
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

	const PRESETS = [7, 14, 30].map((value) => ({ value, text: `${value} Tage` }));
	const preset = $derived(
		PRESETS.find(
			({ value }) =>
				end === defaultDates.end && start === subtractCalendarDays(defaultDates.end, value - 1)
		)?.value ?? 0
	);

	function selectPreset(days: number) {
		end = defaultDates.end;
		start = subtractCalendarDays(end, days - 1);
		invalidateReport();
		void loadReport();
	}

	function invalidateReport() {
		loadSequence += 1;
		report = null;
		error = null;
		loading = false;
		pdfBlob = null;
		pdfError = null;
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

	// iOS-Home-Screen-App (seit iOS 27 ohne window.print): PDF vom Server holen und
	// ueber das Share-Sheet drucken/sichern. Der Share-Aufruf kommt aus einem eigenen
	// Tap, weil iOS die Nutzer-Aktivierung nicht ueber ein await hinweg behaelt.
	let pdfBusy = $state(false);
	let pdfError = $state<string | null>(null);
	let pdfBlob = $state<Blob | null>(null);
	const pdfFileName = $derived(`agp-bericht_${start}_${end}.pdf`);

	async function preparePdf() {
		pdfBusy = true;
		pdfError = null;
		try {
			const response = await apiFetch(`/api/report/pdf?start=${start}&end=${end}`);
			if (!response.ok) {
				throw new Error(`PDF konnte nicht erstellt werden (HTTP ${response.status}).`);
			}
			pdfBlob = await response.blob();
		} catch (e) {
			pdfError = e instanceof Error ? e.message : String(e);
		} finally {
			pdfBusy = false;
		}
	}

	async function sharePdf() {
		if (!pdfBlob) return;
		const file = new File([pdfBlob], pdfFileName, { type: 'application/pdf' });
		try {
			if (navigator.canShare?.({ files: [file] })) {
				await navigator.share({ files: [file], title: pdfFileName });
			} else {
				const url = URL.createObjectURL(pdfBlob);
				const link = document.createElement('a');
				link.href = url;
				link.download = pdfFileName;
				link.click();
				URL.revokeObjectURL(url);
			}
		} catch (e) {
			if (!(e instanceof DOMException && e.name === 'AbortError')) {
				pdfError = e instanceof Error ? `${pdfFileName}: ${e.message}` : String(e);
			}
		}
	}

	onMount(() => {
		iosStandalone = printIsUnavailable(readPrintEnvironment());
		loadReport();
	});
</script>

<svelte:head>
	<title>AGP-Bericht — bgmon</title>
</svelte:head>

<div class="nx controls no-print" data-zone="calm">
	<header>
		<a href="{BASE}/trends" aria-label="Zurück"><Icon name="back" weight={2.2} /></a>
		<h1>AGP-Bericht</h1>
	</header>
	<Segments label="Zeitraum" options={PRESETS} value={preset} onselect={selectPreset} />
	<div class="dates">
		<label class="c-field">
			Von
			<input type="date" bind:value={start} onchange={() => invalidateReport()} />
		</label>
		<label class="c-field">
			Bis
			<input type="date" bind:value={end} onchange={() => invalidateReport()} />
		</label>
	</div>

	{#if error}<p class="c-error" role="alert">{error}</p>{/if}
	{#if !report}
		<button class="c-primary" type="button" onclick={loadReport} disabled={loading}>
			{loading ? 'Bericht wird erstellt …' : 'Bericht erstellen'}
		</button>
	{:else if iosStandalone}
		{#if pdfBlob}
			<button class="c-primary" type="button" onclick={sharePdf}>PDF teilen oder drucken</button>
		{:else}
			<button class="c-primary" type="button" onclick={preparePdf} disabled={pdfBusy}>
				{pdfBusy ? 'PDF wird erstellt …' : 'PDF erstellen'}
			</button>
		{/if}
		{#if pdfError}<p class="c-error" role="alert">{pdfError}</p>{/if}
		<p class="c-hint" role="status">
			Auf dem iPhone kommt der Bericht als PDF. Über „Teilen“ kannst du ihn drucken, sichern oder
			verschicken.
		</p>
		<a class="c-row" href={safariUrl} target="_blank" rel="noopener">In Safari öffnen</a>
	{:else}
		<button class="c-primary" type="button" onclick={handlePrint}>
			Drucken oder als PDF sichern
		</button>
	{/if}
</div>

{#if report}
	<ReportView {report} />
{/if}

<style>
	.controls {
		max-width: 1200px;
		margin: 0 auto;
		padding: calc(env(safe-area-inset-top, 0px) + 8px) 24px 24px;
		background: var(--paper);
	}

	header {
		display: flex;
		align-items: center;
		min-height: 60px;
		gap: 6px;
	}

	header a {
		display: grid;
		width: 44px;
		height: 44px;
		place-items: center;
		margin-left: -14px;
	}

	h1 {
		color: var(--ink);
		font-size: 28px;
		letter-spacing: -0.015em;
	}

	.dates {
		display: grid;
		grid-template-columns: 1fr 1fr;
		gap: 16px;
		margin-top: 12px;
	}

	@media print {
		.no-print {
			display: none !important;
		}
	}
</style>
