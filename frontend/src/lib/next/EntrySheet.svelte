<script lang="ts">
	import { slide } from 'svelte/transition';
	import { prefersReducedMotion } from 'svelte/motion';
	import { apiFetch } from '#lib/auth.js';
	import { fetchCarbFactor, fetchGlobalSettings, fetchLogs, type LogEntry } from '#lib/api/log.js';
	import {
		buildLogEntries,
		correctionInsulin,
		draftHasValue,
		emptyDraft,
		mealInsulin,
		TARGET_BG,
		withoutSaved
	} from '#lib/logDraft.js';
	import { saveLogEntries } from '#lib/logSave.js';
	import type { PendingLogEntryType } from '#lib/stores/pendingLogs.js';
	import { ageText, clockTime, decimal, zoneOf, type Limits } from './glucose.js';
	import Icon from './Icon.svelte';
	import Segments from './Segments.svelte';
	import Sheet from './Sheet.svelte';

	let {
		currentBg,
		limits,
		clock,
		onclose,
		onsaved
	}: {
		currentBg: number | null;
		limits: Limits;
		clock: number;
		onclose: () => void;
		onsaved: (message: string) => void;
	} = $props();

	type Estimate = { ke_value: number; reasoning: string; food_summary?: string };
	type Simulation = Record<string, { points?: { predicted_sgv: number }[] }>;

	const KINDS: { value: PendingLogEntryType; text: string }[] = [
		{ value: 'carbs', text: 'KE' },
		{ value: 'insulin', text: 'Insulin' },
		{ value: 'basal', text: 'Basal' },
		{ value: 'note', text: 'Notiz' }
	];

	let kind = $state<PendingLogEntryType>('carbs');
	let draft = $state(emptyDraft());
	let when = $state<number | null>(null);
	let saving = $state(false);
	let error = $state('');

	let carbFactor = $state<number | null>(null);
	let correctionFactor = $state(0);
	let lastInsulin = $state.raw<LogEntry | null>(null);
	let lastBasal = $state.raw<LogEntry | null>(null);

	let estimating = $state(false);
	let estimate = $state.raw<Estimate | null>(null);
	let estimateError = $state('');
	let photoInput = $state<HTMLInputElement>();
	let timeInput = $state<HTMLInputElement>();

	let outlook = $state.raw<{ minutes: number; sgv: number }[]>([]);

	const ke = $derived(draft.carbs.value);
	const meal = $derived(mealInsulin(ke, carbFactor));
	const correction = $derived(
		correctionInsulin(currentBg, correctionFactor, meal, draft.insulin.value)
	);
	const count = $derived(
		KINDS.filter(({ value }) => draftHasValue(value, draft[value])).length +
			(Number(draft.insulin.value) > 0 && Number(draft.insulin.correctionValue) > 0 ? 1 : 0)
	);
	const inFuture = $derived(when !== null && when > clock + 60_000);
	const motion = () => ({ duration: prefersReducedMotion.current ? 0 : 260 });

	$effect(() => {
		fetchCarbFactor()
			.then((data) => (carbFactor = data?.current?.factor ?? null))
			.catch(() => {});
		fetchGlobalSettings()
			.then((data) => (correctionFactor = data.correction_factor))
			.catch(() => {});
		fetchLogs()
			.then((logs) => {
				lastInsulin = logs.find((log) => log.entry_type === 'insulin') ?? null;
				lastBasal = logs.find((log) => log.entry_type === 'basal') ?? null;
			})
			.catch(() => {});
	});

	$effect(() => {
		const carbs_ke = Number(draft.carbs.value);
		const insulin_units = Number(draft.insulin.value) + Number(draft.insulin.correctionValue);
		if (carbs_ke <= 0 && insulin_units <= 0) {
			outlook = [];
			return;
		}
		let cancelled = false;
		const timer = setTimeout(async () => {
			try {
				const res = await apiFetch('/api/dashboard/predict/simulate', {
					method: 'POST',
					headers: { 'Content-Type': 'application/json' },
					body: JSON.stringify({ carbs_ke, insulin_units })
				});
				const data: Simulation = res.ok ? await res.json() : {};
				if (cancelled) return;
				outlook = Object.entries(data).flatMap(([minutes, { points }]) => {
					const last = points?.[points.length - 1];
					return last ? [{ minutes: Number(minutes), sgv: Math.round(last.predicted_sgv) }] : [];
				});
			} catch {
				if (!cancelled) outlook = [];
			}
		}, 450);
		return () => {
			cancelled = true;
			clearTimeout(timer);
		};
	});

	type NumberKey = 'value' | 'correctionValue';

	function parse(text: string): number | '' {
		const value = Number(text.trim().replace(',', '.'));
		return text.trim() === '' || !Number.isFinite(value) || value < 0 ? '' : value;
	}

	function step(key: NumberKey, delta: number) {
		const next = Math.max(0, Math.round((Number(draft[kind][key]) + delta) * 2) / 2);
		draft[kind][key] = next === 0 ? '' : next;
		error = '';
	}

	function show(value: number | ''): string {
		return value === '' ? '' : decimal(value);
	}

	function localInput(t: number): string {
		const date = new Date(t);
		return new Date(t - date.getTimezoneOffset() * 60_000).toISOString().slice(0, 16);
	}

	function shiftTime(minutes: number) {
		when = (when ?? Date.now()) + minutes * 60_000;
	}

	async function estimateKe(image?: string) {
		const description = draft.carbs.notes.trim();
		if (!image && !description) return;
		estimating = true;
		estimate = null;
		estimateError = '';
		try {
			const res = await apiFetch('/api/ai/estimate', {
				method: 'POST',
				headers: { 'Content-Type': 'application/json' },
				body: JSON.stringify({
					...(image && { image }),
					...(description && { meal_description: description })
				})
			});
			if (res.ok) estimate = await res.json();
			else estimateError = 'Die Schätzung ist gerade nicht erreichbar.';
		} catch {
			estimateError = 'Keine Verbindung für die Schätzung.';
		} finally {
			estimating = false;
		}
	}

	async function onPhoto(event: Event & { currentTarget: HTMLInputElement }) {
		const file = event.currentTarget.files?.[0];
		event.currentTarget.value = '';
		if (!file) return;
		const url = await new Promise<string>((resolve, reject) => {
			const reader = new FileReader();
			reader.onload = () => resolve(String(reader.result));
			reader.onerror = () => reject(reader.error);
			reader.readAsDataURL(file);
		}).catch(() => '');
		if (url) await estimateKe(url.split(',')[1]);
		else estimateError = 'Das Foto ließ sich nicht lesen.';
	}

	function applyEstimate() {
		if (!estimate) return;
		draft.carbs.value = Math.round(estimate.ke_value * 10) / 10;
		if (estimate.food_summary) draft.carbs.notes = estimate.food_summary;
		estimate = null;
	}

	function problem(): string {
		if (inFuture) return 'Der Zeitpunkt liegt in der Zukunft.';
		const doses = [draft.insulin.value, draft.insulin.correctionValue, draft.basal.value];
		if (doses.some((dose) => !Number.isInteger(Number(dose) * 2))) {
			return 'Insulin geht nur in 0,5er-Schritten.';
		}
		return '';
	}

	async function save() {
		error = problem();
		if (error || saving) return;
		saving = true;
		const data = $state.snapshot(draft);
		const entries = buildLogEntries(data, new Date(when ?? Date.now()).toISOString(), currentBg);
		const result = await saveLogEntries(entries);
		saving = false;
		if (result.error) {
			draft = withoutSaved(data, entries, result.saved);
			error = result.saved
				? `${result.error}. Der Rest ist gespeichert.`
				: `${result.error}. Nichts wurde gespeichert.`;
			return;
		}
		onsaved(result.queued ? 'Offline vorgemerkt' : 'Gespeichert');
	}
</script>

<Sheet label="Neuer Eintrag" {onclose}>
	<Segments
		label="Art"
		options={KINDS.map((k) => ({ ...k, filled: draftHasValue(k.value, draft[k.value]) }))}
		value={kind}
		onselect={(next) => (kind = next)}
	/>

	{#if kind === 'note'}
		<textarea
			class="note"
			aria-label="Notiz"
			placeholder="Was war los?"
			bind:value={draft.note.notes}></textarea>
	{:else}
		{#key kind}
			<div class="stepper">
				<button type="button" aria-label="Weniger" onclick={() => step('value', -0.5)}>
					<Icon name="minus" weight={2.4} />
				</button>
				<label class="amount">
					<input
						inputmode="decimal"
						enterkeyhint="done"
						placeholder="0"
						autocomplete="off"
						value={show(draft[kind].value)}
						oninput={(event) => {
							draft[kind].value = parse(event.currentTarget.value);
							error = '';
						}}
						onkeydown={(event) => event.key === 'Enter' && event.currentTarget.blur()}
					/>
					<span>{kind === 'carbs' ? 'KE' : 'Einheiten'}</span>
				</label>
				<button type="button" aria-label="Mehr" onclick={() => step('value', 0.5)}>
					<Icon name="plus" weight={2.4} />
				</button>
			</div>
		{/key}
	{/if}

	{#if kind === 'carbs'}
		<div class="row meal">
			<input
				aria-label="Mahlzeit beschreiben"
				placeholder="Was gibt es?"
				enterkeyhint="done"
				bind:value={draft.carbs.notes}
			/>
			{#if draft.carbs.notes.trim()}
				<button class="pill" type="button" disabled={estimating} onclick={() => estimateKe()}>
					{estimating ? 'Schätzt …' : 'KE schätzen'}
				</button>
			{/if}
			<button
				class="round"
				type="button"
				aria-label="Mahlzeit fotografieren"
				disabled={estimating}
				onclick={() => photoInput?.click()}
			>
				<Icon name="camera" />
			</button>
			<input bind:this={photoInput} type="file" accept="image/*" hidden onchange={onPhoto} />
		</div>
		{#if estimating}
			<p class="hint" role="status" transition:slide={motion()}>KI schätzt die Kohlenhydrate …</p>
		{:else if estimateError}
			<p class="hint" role="alert" transition:slide={motion()}>{estimateError}</p>
		{:else if estimate}
			<div class="estimate" transition:slide={motion()}>
				<div class="row">
					<span>Schätzung <b>{decimal(estimate.ke_value)} KE</b></span>
					<button class="pill" type="button" onclick={applyEstimate}>Übernehmen</button>
				</div>
				<p>{estimate.reasoning}</p>
			</div>
		{/if}
	{:else if kind === 'insulin'}
		{#if meal !== null}
			<div class="row">
				<span>Für {show(ke)} KE <b>{decimal(meal)} U</b></span>
				<button class="pill" type="button" onclick={() => (draft.insulin.value = meal)}>
					Übernehmen
				</button>
			</div>
		{/if}
		{#if correction}
			<div class="row">
				<span>Für {currentBg} mg/dL <b>{decimal(correction)} U</b></span>
				<button
					class="pill"
					type="button"
					onclick={() => (draft.insulin.correctionValue = correction)}
				>
					Als Korrektur
				</button>
			</div>
		{/if}
		<div class="row">
			<span>Korrektur</span>
			<div class="small-stepper">
				<button
					type="button"
					aria-label="Korrektur verringern"
					onclick={() => step('correctionValue', -0.5)}
				>
					<Icon name="minus" size={18} weight={2.4} />
				</button>
				<b aria-live="polite">{show(draft.insulin.correctionValue) || '0'} U</b>
				<button
					type="button"
					aria-label="Korrektur erhöhen"
					onclick={() => step('correctionValue', 0.5)}
				>
					<Icon name="plus" size={18} weight={2.4} />
				</button>
			</div>
		</div>
		{#if currentBg !== null && Number(draft.insulin.correctionValue) > 0 && correctionFactor > 0}
			<p class="hint" transition:slide={motion()}>
				Korrektur allein: {currentBg} auf etwa {Math.round(
					currentBg - Number(draft.insulin.correctionValue) * correctionFactor
				)} mg/dL, Ziel {TARGET_BG}
			</p>
		{/if}
		{#if lastInsulin}
			<p class="hint">
				Zuletzt {decimal(lastInsulin.value)} U {ageText(
					clock - new Date(lastInsulin.created_at).getTime()
				)}
			</p>
		{/if}
	{:else if kind === 'basal' && lastBasal}
		{@const last = lastBasal}
		<div class="row">
			<span>
				Zuletzt <b>{decimal(last.value)} U</b>
				{ageText(clock - new Date(last.created_at).getTime())}
			</span>
			<button class="pill" type="button" onclick={() => (draft.basal.value = last.value)}>
				Übernehmen
			</button>
		</div>
	{/if}

	{#if outlook.length}
		<div class="row outlook" aria-live="polite" transition:slide={motion()}>
			<span>Prognose</span>
			{#each outlook as item (item.minutes)}
				<span data-level={zoneOf(item.sgv, limits)}><b>{item.sgv}</b>{item.minutes} min</span>
			{/each}
		</div>
	{/if}

	<div class="row">
		<span>Zeitpunkt</span>
		<div class="time">
			<button class="pill" type="button" onclick={() => shiftTime(-5)}>−5 min</button>
			{#if when !== null}
				<button class="pill" type="button" onclick={() => (when = null)}>Jetzt</button>
			{/if}
			<label>
				<b>
					{when === null
						? `Jetzt, ${clockTime(clock)}`
						: new Date(when).toLocaleString('de-DE', {
								day: 'numeric',
								month: 'short',
								hour: '2-digit',
								minute: '2-digit'
							})}
				</b>
				<input
					bind:this={timeInput}
					type="datetime-local"
					aria-label="Zeitpunkt"
					max={localInput(clock)}
					value={localInput(when ?? clock)}
					onclick={() => {
						try {
							timeInput?.showPicker();
						} catch {
							timeInput?.focus();
						}
					}}
					onchange={(event) => {
						const t = new Date(event.currentTarget.value).getTime();
						if (!Number.isNaN(t)) when = t;
					}}
				/>
			</label>
		</div>
	</div>

	<div class="foot">
		{#if error}
			<p class="error" role="alert" transition:slide={motion()}>{error}</p>
		{/if}
		<button class="save" type="button" disabled={count === 0 || saving || inFuture} onclick={save}>
			{saving ? 'Speichert …' : count > 1 ? `${count} Einträge speichern` : 'Speichern'}
		</button>
	</div>
</Sheet>

<style>
	.stepper {
		display: flex;
		align-items: center;
		justify-content: space-between;
		height: 156px;
		animation: settle 0.35s var(--glide);
	}

	@keyframes settle {
		from {
			opacity: 0;
			transform: translateY(8px);
		}
	}

	.stepper > button {
		display: grid;
		width: 64px;
		height: 64px;
		place-items: center;
		border-radius: 50%;
		background: var(--press);
		transition: transform 0.3s var(--spring);
	}

	.stepper > button:active {
		transform: scale(0.88);
	}

	.amount {
		display: grid;
		flex: 1;
		min-width: 0;
		justify-items: center;
		color: var(--muted);
		font-size: 15px;
		font-weight: 500;
	}

	.amount input {
		width: 100%;
		height: 84px;
		font-size: 76px;
		font-variant-numeric: tabular-nums;
		font-weight: 600;
		color: var(--ink);
		text-align: center;
	}

	.amount input:focus-visible {
		outline: none;
		box-shadow: inset 0 -2px var(--line);
	}

	::placeholder {
		color: var(--muted);
		opacity: 0.75;
	}

	.note {
		display: block;
		width: 100%;
		height: 132px;
		margin: 12px 0;
		padding: 14px 16px;
		border: 1px solid var(--line);
		font-size: 17px;
		resize: none;
	}

	.row {
		display: flex;
		align-items: center;
		justify-content: space-between;
		min-height: 52px;
		gap: 10px;
		border-top: 1px solid var(--line);
		color: var(--muted);
		font-size: 16px;
		font-variant-numeric: tabular-nums;
	}

	.row b {
		color: var(--ink);
		font-weight: 600;
		white-space: nowrap;
	}

	.meal > input:first-child {
		flex: 1;
		min-width: 0;
		height: 44px;
		border-radius: 0;
		color: var(--ink);
	}

	.meal > input:focus-visible {
		outline: none;
	}

	.pill {
		flex: none;
		height: 36px;
		padding: 0 14px;
		background: var(--press);
		color: var(--ink);
		font-size: 14px;
		font-weight: 600;
		transition: transform 0.25s var(--spring);
	}

	.pill:active,
	.round:active {
		transform: scale(0.94);
	}

	.round {
		display: grid;
		flex: none;
		width: 44px;
		height: 44px;
		place-items: center;
		border-radius: 50%;
		color: var(--ink);
	}

	.estimate .row {
		border: 0;
	}

	.estimate p,
	.hint {
		padding-bottom: 12px;
		color: var(--muted);
		font-size: 14px;
		line-height: 1.4;
	}

	.small-stepper {
		display: flex;
		align-items: center;
		gap: 4px;
	}

	.small-stepper b {
		min-width: 48px;
		text-align: center;
	}

	.small-stepper button {
		display: grid;
		width: 40px;
		height: 40px;
		place-items: center;
		border-radius: 50%;
		background: var(--press);
		color: var(--ink);
	}

	.outlook {
		font-size: 14px;
	}

	.outlook [data-level] {
		display: grid;
		justify-items: end;
		line-height: 1.25;
	}

	.outlook b {
		font-size: 17px;
	}

	.outlook [data-level='ok'] b {
		color: var(--ok);
	}

	.outlook [data-level='high'] b {
		color: var(--high);
	}

	.outlook [data-level='low'] b {
		color: var(--low);
	}

	.outlook [data-level='crit'] b,
	.outlook [data-level='peak'] b {
		color: var(--peak);
	}

	.time {
		display: flex;
		align-items: center;
		gap: 8px;
	}

	.time label {
		position: relative;
		display: flex;
		align-items: center;
		height: 44px;
	}

	.time input {
		position: absolute;
		inset: 0;
		width: 100%;
		height: 100%;
		opacity: 0;
		cursor: pointer;
	}

	.time label:focus-within {
		border-radius: 8px;
		outline: 2px solid currentColor;
		outline-offset: 2px;
	}

	.foot {
		position: sticky;
		bottom: calc(-1 * var(--foot));
		margin-bottom: calc(-1 * var(--foot));
		padding-bottom: var(--foot);
		background: var(--paper);
	}

	.error {
		padding: 10px 0 2px;
		font-size: 15px;
		font-weight: 600;
	}

	.save {
		width: 100%;
		height: 56px;
		margin-top: 8px;
		border-radius: 28px;
		background: var(--ink);
		color: var(--paper);
		font-size: 17px;
		font-weight: 600;
		transition:
			opacity 0.2s,
			transform 0.3s var(--spring);
	}

	.save:disabled {
		opacity: 0.35;
	}

	.save:active:not(:disabled) {
		transform: scale(0.97);
	}
</style>
