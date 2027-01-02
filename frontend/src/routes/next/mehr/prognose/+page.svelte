<script lang="ts">
	import { onMount } from 'svelte';
	import {
		fmtDateTime,
		fmtDuration,
		fmtNullable,
		fmtRatioPct,
		progressPct,
		stageLabel,
		verdictLabel,
		verdictReason,
		type MlProgress
	} from '#lib/mlProgress.js';
	import { runJob, type JobKind } from '#lib/next/mlJob.js';
	import Page from '#lib/next/Page.svelte';
	import { BASE } from '#lib/next/paths.js';
	import { request } from '#lib/next/request.js';

	interface TrainResult {
		metrics?: { horizon: number; model_mae: number; baseline_mae: number }[];
		samples?: number;
		duration_s?: number;
	}

	interface Rated {
		horizon_minutes: number;
		model_version: string | number;
		model_mae: number | null;
		verdict: string;
		reason: string;
	}

	interface EvalResult {
		summaries?: { horizon: number; mae: number | null; matched_points: number }[];
		quality?: (Rated & {
			baseline_mae: number | null;
			improvement: number | null;
			coverage: number | null;
			matched_points: number;
			expected_points: number;
		})[];
		versions?: (Rated & { rank: number; delta_to_best: number | null; run_count: number })[];
		window_days?: number | null;
		evaluated_runs?: number | null;
		paired_window_start?: string | null;
		paired_window_end?: string | null;
	}

	let role = $state('');
	let loadError = $state('');
	let error = $state('');
	let running = $state<JobKind | null>(null);
	let progress = $state.raw<MlProgress | null>(null);
	let trained = $state.raw<TrainResult | null>(null);
	let evaluated = $state.raw<EvalResult | null>(null);
	let abort: AbortController;

	async function load() {
		loadError = '';
		const me = await request<{ role: string }>('/api/auth/me');
		if (me.ok) role = me.data.role;
		else loadError = me.error;
	}

	onMount(() => {
		abort = new AbortController();
		void load();
		return () => abort.abort();
	});

	async function run<T>(kind: JobKind, show: (result: T) => void) {
		if (running) return;
		running = kind;
		progress = null;
		error = '';
		const result = await runJob<T>(kind, (next) => (progress = next), abort.signal);
		running = null;
		progress = null;
		if (result.ok) show(result.data);
		else error = result.error;
	}

	function verdict({ verdict, reason }: Rated): string {
		const why = verdictReason(reason);
		return why ? `${verdictLabel(verdict)}, ${why}` : verdictLabel(verdict);
	}

	const mae = (value: number | null) => `${fmtNullable(value).replace('.', ',')} mg/dL`;
	const signed = (value: number, digits: number) =>
		`${value > 0 ? '+' : ''}${value.toFixed(digits).replace('.', ',')}`;
</script>

{#snippet bar()}
	{#if progress}
		<div class="progress" role="status">
			<div><i style:width="{progressPct(progress)}%"></i></div>
			<p>
				{stageLabel(progress.stage)}
				{#if progress.eta_s !== null}Noch etwa {fmtDuration(progress.eta_s)}{/if}
			</p>
		</div>
	{/if}
{/snippet}

<Page title="Prognose" back="{BASE}/mehr">
	{#if loadError}
		<p class="c-error" role="alert">{loadError}</p>
		<button class="c-secondary" type="button" onclick={load}>Erneut versuchen</button>
	{:else if !role}
		<p class="c-hint">Lädt …</p>
	{:else if role !== 'admin'}
		<p class="c-hint">Diese Seite ist nur für Admins.</p>
	{:else}
		{#if error}<p class="c-error" role="alert">{error}</p>{/if}
		<section class="c-group">
			<h2>Training</h2>
			<p class="c-hint">Lernt aus den bisherigen Messwerten und Einträgen ein neues Modell.</p>
			<button
				class="c-primary"
				type="button"
				disabled={running !== null}
				onclick={() => run<TrainResult>('train', (result) => (trained = result))}
			>
				{running === 'train' ? 'Training läuft …' : 'Training starten'}
			</button>
			{#if running === 'train'}{@render bar()}{/if}
			{#if trained}
				<p class="c-hint">
					{trained.samples ?? 0} Datenpunkte in {fmtDuration(trained.duration_s)}
				</p>
				{#each trained.metrics ?? [] as metric (metric.horizon)}
					<div class="c-row">
						<span>
							{metric.horizon} min<small>Einfache Schätzung {mae(metric.baseline_mae)}</small>
						</span>
						<span class="c-value">{mae(metric.model_mae)}</span>
					</div>
				{/each}
			{/if}
		</section>

		<section class="c-group">
			<h2>Auswertung</h2>
			<p class="c-hint">Vergleicht frühere Prognosen mit den gemessenen Werten.</p>
			<button
				class="c-secondary"
				type="button"
				disabled={running !== null}
				onclick={() => run<EvalResult>('evaluate', (result) => (evaluated = result))}
			>
				{running === 'evaluate' ? 'Auswertung läuft …' : 'Auswertung starten'}
			</button>
			{#if running === 'evaluate'}{@render bar()}{/if}
			{#if evaluated}
				{#if evaluated.window_days != null}
					<p class="c-hint">
						Letzte {evaluated.window_days} Tage, {evaluated.evaluated_runs ?? 0} Prognosen
					</p>
				{/if}
				{#if evaluated.quality?.length}
					{#each evaluated.quality as q (`${q.horizon_minutes}-${q.model_version}`)}
						<div class="c-row">
							<span>
								{q.horizon_minutes} min, Modell {q.model_version}
								<small>
									Einfache Schätzung {mae(q.baseline_mae)}{q.improvement === null
										? ''
										: ` (${signed(q.improvement, 0)} %)`}
								</small>
								<small>
									{q.matched_points} von {q.expected_points} Punkten, {fmtRatioPct(q.coverage)}
								</small>
								<small>{verdict(q)}</small>
							</span>
							<span class="c-value">{mae(q.model_mae)}</span>
						</div>
					{/each}
				{:else}
					{#each evaluated.summaries ?? [] as s (s.horizon)}
						<div class="c-row">
							<span>{s.horizon} min<small>{s.matched_points} Punkte</small></span>
							<span class="c-value">{mae(s.mae)}</span>
						</div>
					{/each}
				{/if}
				{#if evaluated.versions?.length}
					<h3>Modelle im Vergleich</h3>
					<p class="c-hint">
						{evaluated.paired_window_start && evaluated.paired_window_end
							? `${fmtDateTime(evaluated.paired_window_start)} bis ${fmtDateTime(evaluated.paired_window_end)}`
							: 'Kein gemeinsamer Zeitraum, deshalb kein Vergleich möglich.'}
					</p>
					{#each evaluated.versions as v (`${v.horizon_minutes}-${v.model_version}`)}
						<div class="c-row">
							<span>
								{v.horizon_minutes} min, Modell {v.model_version}
								<small>
									{v.rank > 0 ? `Platz ${v.rank}` : 'kein Rang'}{v.delta_to_best === null
										? ''
										: `, ${signed(v.delta_to_best, 1)} zum besten`}
								</small>
								<small>{v.run_count} Prognosen, {verdict(v)}</small>
							</span>
							<span class="c-value">{mae(v.model_mae)}</span>
						</div>
					{/each}
				{/if}
			{/if}
		</section>
		<p class="c-hint">Die Werte zeigen die mittlere Abweichung. Kleiner ist besser.</p>
	{/if}
</Page>

<style>
	h3 {
		padding-top: 20px;
		color: var(--ink);
		font-size: 17px;
	}

	.progress {
		padding: 16px 0 4px;
		color: var(--muted);
		font-size: 14px;
	}

	.progress div {
		height: 6px;
		margin-bottom: 8px;
		overflow: hidden;
		border-radius: 3px;
		background: var(--press);
	}

	.progress i {
		display: block;
		height: 100%;
		border-radius: 3px;
		background: var(--ink);
		transition: width 0.6s var(--glide);
	}
</style>
