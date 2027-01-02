<script lang="ts">
	import { onMount } from 'svelte';
	import { BASE } from '#lib/next/paths.js';
	import Page from '#lib/next/Page.svelte';
	import { request } from '#lib/next/request.js';
	import { thresholdProblem, toNumber } from '#lib/next/rules.js';
	import { getShell } from '#lib/next/shell.svelte.js';

	type Key = 'critical_low' | 'low' | 'high' | 'critical_high' | 'no_data_after_minutes';
	type Saved = Record<Key, number> & { basal_reminder_time: string | null };

	const FIELDS: { key: Key; label: string; unit: string }[] = [
		{ key: 'critical_low', label: 'Kritisch tief', unit: 'mg/dL' },
		{ key: 'low', label: 'Tief', unit: 'mg/dL' },
		{ key: 'high', label: 'Hoch', unit: 'mg/dL' },
		{ key: 'critical_high', label: 'Kritisch hoch', unit: 'mg/dL' },
		{ key: 'no_data_after_minutes', label: 'Keine neuen Werte nach', unit: 'Minuten' }
	];

	const shell = getShell();

	let loaded = $state(false);
	let saving = $state(false);
	let error = $state('');
	let reminder = $state('');
	let form = $state<Record<Key, string>>({
		critical_low: '',
		low: '',
		high: '',
		critical_high: '',
		no_data_after_minutes: ''
	});

	async function load() {
		error = '';
		const result = await request<Saved>('/api/settings/thresholds');
		if (!result.ok) {
			error = result.error;
			return;
		}
		for (const { key } of FIELDS) form[key] = String(result.data[key]);
		reminder = result.data.basal_reminder_time ?? '';
		loaded = true;
	}

	onMount(load);

	async function save(event: SubmitEvent) {
		event.preventDefault();
		const values = {
			critical_low: toNumber(form.critical_low),
			low: toNumber(form.low),
			high: toNumber(form.high),
			critical_high: toNumber(form.critical_high),
			no_data_after_minutes: toNumber(form.no_data_after_minutes)
		};
		error = thresholdProblem(values);
		if (error) return;

		saving = true;
		const result = await request('/api/settings/thresholds', 'POST', {
			...values,
			basal_reminder_time: reminder || null
		});
		saving = false;
		if (!result.ok) {
			error = result.error;
			return;
		}
		shell.say('Gespeichert');
		shell.live.reload();
	}
</script>

<Page title="Grenzwerte" back="{BASE}/mehr">
	{#if loaded}
		<form onsubmit={save} novalidate>
			{#each FIELDS as field (field.key)}
				<label class="c-field">
					{field.label} ({field.unit})
					<input inputmode="numeric" autocomplete="off" bind:value={form[field.key]} />
				</label>
			{/each}
			<label class="c-field">
				Erinnerung an Basal
				<input type="time" bind:value={reminder} />
				<small>Leer lassen, um die Erinnerung auszuschalten.</small>
			</label>
			<p class="c-hint">Gilt nur für dein Konto. Andere Personen haben eigene Grenzwerte.</p>
			{#if error}<p class="c-error" role="alert">{error}</p>{/if}
			<button class="c-primary" type="submit" disabled={saving}>Speichern</button>
		</form>
	{:else if error}
		<p class="c-error" role="alert">{error}</p>
		<button class="c-secondary" type="button" onclick={load}>Erneut versuchen</button>
	{:else}
		<p class="c-hint">Lädt …</p>
	{/if}
</Page>
