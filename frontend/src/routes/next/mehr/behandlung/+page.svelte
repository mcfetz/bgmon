<script lang="ts">
	import { onMount } from 'svelte';
	import { decimal } from '#lib/next/glucose.js';
	import { BASE } from '#lib/next/paths.js';
	import Page from '#lib/next/Page.svelte';
	import { request } from '#lib/next/request.js';
	import {
		carbFactorExample,
		correctionExample,
		toNumber,
		treatmentProblem
	} from '#lib/next/rules.js';
	import { getShell } from '#lib/next/shell.svelte.js';

	interface Settings {
		correction_factor: number;
		insulin_action_hours: number;
		compression_low_enabled: boolean;
	}
	type Saved = Settings & { factor: number | null };

	const shell = getShell();

	let saved = $state.raw<Saved | null>(null);
	let patient = $state(false);
	let saving = $state(false);
	let reloading = $state(false);
	let error = $state('');
	let reloadError = $state('');
	let carbFactor = $state('');
	let correctionFactor = $state('');
	let actionHours = $state('');
	let compressionLow = $state(false);

	const inputText = (value: number | null) =>
		value === null ? '' : String(value).replace('.', ',');

	async function load() {
		error = '';
		const [carb, settings, me] = await Promise.all([
			request<{ current: { factor: number | null } }>('/api/log/carb-factor'),
			request<Settings>('/api/settings/global'),
			request<{ role: string }>('/api/auth/me')
		]);
		if (!carb.ok || !settings.ok || !me.ok) {
			error = [carb, settings, me].flatMap((r) => (r.ok ? [] : [r.error]))[0];
			return;
		}
		patient = me.data.role === 'patient';
		saved = {
			factor: carb.data.current.factor,
			correction_factor: settings.data.correction_factor,
			insulin_action_hours: settings.data.insulin_action_hours,
			compression_low_enabled: settings.data.compression_low_enabled
		};
		carbFactor = inputText(saved.factor);
		correctionFactor = inputText(saved.correction_factor);
		actionHours = inputText(saved.insulin_action_hours);
		compressionLow = saved.compression_low_enabled;
	}

	onMount(load);

	async function save(event: SubmitEvent) {
		event.preventDefault();
		if (!saved || saving) return;
		const factor = toNumber(carbFactor);
		const values: Settings = patient
			? saved
			: {
					correction_factor: toNumber(correctionFactor)!,
					insulin_action_hours: toNumber(actionHours)!,
					compression_low_enabled: compressionLow
				};
		error = treatmentProblem({
			carbFactor: factor,
			correctionFactor: values.correction_factor,
			actionHours: values.insulin_action_hours
		});
		if (error) return;

		const changes: Partial<Settings> = {};
		if (!patient) {
			if (values.correction_factor !== saved.correction_factor) {
				changes.correction_factor = values.correction_factor;
			}
			if (values.insulin_action_hours !== saved.insulin_action_hours) {
				changes.insulin_action_hours = values.insulin_action_hours;
			}
			if (values.compression_low_enabled !== saved.compression_low_enabled) {
				changes.compression_low_enabled = values.compression_low_enabled;
			}
		}
		const newFactor = factor !== saved.factor;
		const newSettings = Object.keys(changes).length > 0;
		if (!newFactor && !newSettings) {
			shell.say('Nichts geändert');
			return;
		}

		saving = true;
		if (newFactor) {
			const result = await request('/api/log/carb-factor', 'POST', { factor });
			if (!result.ok) {
				error = `Nichts gespeichert. ${result.error}`;
				saving = false;
				return;
			}
			saved = { ...saved, factor };
		}
		if (newSettings) {
			const result = await request('/api/settings/global', 'POST', changes);
			if (!result.ok) {
				error = newFactor
					? `Nur der KE-Faktor ist gespeichert, die anderen Änderungen nicht. ${result.error}`
					: `Nichts gespeichert. ${result.error}`;
				saving = false;
				shell.live.reload();
				return;
			}
			saved = { ...saved, ...changes };
		}
		saving = false;
		shell.say('Gespeichert');
		shell.live.reload();
	}

	async function reloadHistory() {
		reloadError = '';
		reloading = true;
		const result = await request('/api/settings/libre/reload-history', 'POST');
		reloading = false;
		if (!result.ok) {
			reloadError = result.error;
			return;
		}
		shell.say('Neu geladen');
		shell.live.reload();
	}
</script>

<Page title="Behandlung" back="{BASE}/mehr">
	{#if saved}
		<form onsubmit={save} novalidate>
			<label class="c-field">
				KE-Faktor
				<input inputmode="decimal" autocomplete="off" bind:value={carbFactor} />
				<small>{carbFactorExample(toNumber(carbFactor))}</small>
			</label>
			{#if patient}
				<div class="c-row">
					<span>Korrekturfaktor</span>
					<span class="c-value">{decimal(saved.correction_factor)} mg/dL</span>
				</div>
				<div class="c-row">
					<span>Wirkdauer</span>
					<span class="c-value">{decimal(saved.insulin_action_hours)} Std.</span>
				</div>
				<div class="c-row">
					<span>Kompressionstiefs erkennen</span>
					<span class="c-value">{saved.compression_low_enabled ? 'An' : 'Aus'}</span>
				</div>
				<p class="c-hint">Du kannst hier nur den KE-Faktor ändern.</p>
			{:else}
				<label class="c-field">
					Korrekturfaktor (mg/dL)
					<input inputmode="decimal" autocomplete="off" bind:value={correctionFactor} />
					<small>{correctionExample(toNumber(correctionFactor))}</small>
				</label>
				<label class="c-field">
					Wirkdauer (Stunden)
					<input inputmode="decimal" autocomplete="off" bind:value={actionHours} />
					<small>So lange wirkt das Insulin.</small>
				</label>
				<label class="c-row">
					<span>Kompressionstiefs erkennen</span>
					<input class="c-switch" type="checkbox" bind:checked={compressionLow} />
				</label>
			{/if}
			{#if error}<p class="c-error" role="alert">{error}</p>{/if}
			<button class="c-primary" type="submit" disabled={saving}>Speichern</button>
		</form>
		{#if !patient}
			<div class="c-group history">
				<button class="c-row" type="button" disabled={reloading} onclick={() => reloadHistory()}>
					<span>Letzte 12 Stunden neu laden</span>
					{#if reloading}<span class="c-value">Lädt …</span>{/if}
				</button>
				{#if reloadError}<p class="c-error" role="alert">{reloadError}</p>{/if}
			</div>
		{/if}
	{:else if error}
		<p class="c-error" role="alert">{error}</p>
		<button class="c-secondary" type="button" onclick={load}>Erneut versuchen</button>
	{:else}
		<p class="c-hint">Lädt …</p>
	{/if}
</Page>

<style>
	.history {
		margin-top: 28px;
	}
</style>
