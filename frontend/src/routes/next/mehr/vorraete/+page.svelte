<script lang="ts">
	import { onMount } from 'svelte';
	import { diffGlobalSettings, type GlobalSettingsValues } from '#lib/globalSettings.js';
	import { BASE } from '#lib/next/paths.js';
	import Page from '#lib/next/Page.svelte';
	import { decimal } from '#lib/next/glucose.js';
	import { request } from '#lib/next/request.js';
	import { stockProblem, toNumber } from '#lib/next/rules.js';
	import { getShell } from '#lib/next/shell.svelte.js';

	type Key = 'insulin_stock' | 'basal_stock' | 'needle_stock' | 'sensor_stock' | 'low_stock_days';

	const FIELDS: { key: Key; label: string; mode: 'decimal' | 'numeric' }[] = [
		{ key: 'insulin_stock', label: 'Schnellinsulin (Einheiten)', mode: 'decimal' },
		{ key: 'basal_stock', label: 'Basalinsulin (Einheiten)', mode: 'decimal' },
		{ key: 'needle_stock', label: 'Spritzenköpfe (Stück)', mode: 'numeric' },
		{ key: 'sensor_stock', label: 'Sensoren (Stück)', mode: 'numeric' }
	];

	const shell = getShell();

	let loaded = $state<GlobalSettingsValues | null>(null);
	let saving = $state(false);
	let error = $state('');
	let form = $state<Record<Key, string>>({
		insulin_stock: '',
		basal_stock: '',
		needle_stock: '',
		sensor_stock: '',
		low_stock_days: ''
	});

	function field(value: number | null): string {
		return value === null ? '' : decimal(value);
	}

	async function load() {
		error = '';
		const result = await request<GlobalSettingsValues>('/api/settings/global');
		if (!result.ok) {
			error = result.error;
			return;
		}
		form = {
			insulin_stock: field(result.data.insulin_stock),
			basal_stock: field(result.data.basal_stock),
			needle_stock: field(result.data.needle_stock),
			sensor_stock: field(result.data.sensor_stock),
			low_stock_days: String(result.data.low_stock_days)
		};
		loaded = result.data;
	}

	onMount(load);

	async function save(event: SubmitEvent) {
		event.preventDefault();
		if (!loaded) return;
		const values = {
			insulin_stock: toNumber(form.insulin_stock),
			basal_stock: toNumber(form.basal_stock),
			needle_stock: toNumber(form.needle_stock),
			sensor_stock: toNumber(form.sensor_stock),
			low_stock_days: toNumber(form.low_stock_days)
		};
		const days = values.low_stock_days;
		error = stockProblem(
			{
				Schnellinsulin: values.insulin_stock,
				Basalinsulin: values.basal_stock,
				Spritzenköpfe: values.needle_stock,
				Sensoren: values.sensor_stock
			},
			['Spritzenköpfe', 'Sensoren']
		);
		if (!error && (days === null || !Number.isInteger(days) || days < 1 || days > 365)) {
			error = 'Warnung unter: bitte eine ganze Zahl von 1 bis 365 eingeben.';
		}
		if (error || days === null) return;

		const current: GlobalSettingsValues = {
			...loaded,
			insulin_stock: values.insulin_stock,
			basal_stock: values.basal_stock,
			needle_stock: values.needle_stock,
			sensor_stock: values.sensor_stock,
			low_stock_days: days
		};
		const changes = diffGlobalSettings(current, loaded);
		if (Object.keys(changes).length === 0) {
			shell.say('Nichts geändert');
			return;
		}

		saving = true;
		const result = await request('/api/settings/global', 'POST', changes);
		saving = false;
		if (!result.ok) {
			error = result.error;
			return;
		}
		loaded = current;
		shell.say('Gespeichert');
		shell.live.reload();
	}
</script>

<Page title="Vorräte" back="{BASE}/mehr">
	{#if loaded}
		<form onsubmit={save} novalidate>
			{#each FIELDS as item (item.key)}
				<label class="c-field">
					{item.label}
					<input inputmode={item.mode} autocomplete="off" bind:value={form[item.key]} />
				</label>
			{/each}
			<label class="c-field">
				Warnung unter (Tage)
				<input inputmode="numeric" autocomplete="off" bind:value={form.low_stock_days} />
			</label>
			<p class="c-hint">
				Trag ein, was gerade da ist. Ab dem Speichern wird der Verbrauch abgezogen.
			</p>
			<p class="c-hint">Leer lassen, um einen Vorrat nicht zu verfolgen.</p>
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
