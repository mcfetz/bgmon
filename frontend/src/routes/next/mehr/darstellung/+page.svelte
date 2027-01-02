<script lang="ts">
	import { onMount } from 'svelte';
	import { BASE } from '#lib/next/paths.js';
	import Page from '#lib/next/Page.svelte';
	import { THEME_EVENT } from '#lib/next/accent.js';
	import Segments from '#lib/next/Segments.svelte';
	import { request } from '#lib/next/request.js';
	import { getShell } from '#lib/next/shell.svelte.js';

	type Mode = 'auto' | 'light' | 'dark';
	type ColorKey = 'color_primary_light' | 'color_primary_dark';
	type Prefs = {
		color_mode: Mode;
		snooze_default_minutes: number;
	} & Record<ColorKey, string | null>;

	const MODES = [
		{ value: 'auto', text: 'Automatisch' },
		{ value: 'light', text: 'Hell' },
		{ value: 'dark', text: 'Dunkel' }
	] as const;
	const SNOOZE = [5, 10, 15, 20, 30, 60].map((value) => ({ value, text: String(value) }));
	const COLORS: { key: ColorKey; label: string }[] = [
		{ key: 'color_primary_light', label: 'Akzent hell' },
		{ key: 'color_primary_dark', label: 'Akzent dunkel' }
	];

	const shell = getShell();

	let loaded = $state(false);
	let error = $state('');
	let mode = $state<Mode>('auto');
	let snooze = $state(15);
	let colors = $state<Record<ColorKey, string | null>>({
		color_primary_light: null,
		color_primary_dark: null
	});

	function mirror() {
		const root = document.documentElement;
		if (mode === 'auto') root.removeAttribute('data-theme');
		else root.setAttribute('data-theme', mode);
		localStorage.setItem('bgmon_color_mode', mode);
		for (const { key } of COLORS) {
			const name = `bgmon_${key}`;
			if (colors[key]) localStorage.setItem(name, colors[key]);
			else localStorage.removeItem(name);
		}
		window.dispatchEvent(new Event(THEME_EVENT));
	}

	async function load() {
		error = '';
		const result = await request<Prefs>('/api/settings/preferences');
		if (!result.ok) {
			error = result.error;
			return;
		}
		mode = result.data.color_mode;
		snooze = result.data.snooze_default_minutes;
		for (const { key } of COLORS) colors[key] = result.data[key];
		mirror();
		loaded = true;
	}

	onMount(load);

	async function setMode(next: Mode) {
		const previous = mode;
		error = '';
		mode = next;
		mirror();
		const result = await request('/api/settings/preferences', 'PUT', { color_mode: next });
		if (!result.ok) {
			mode = previous;
			mirror();
			error = result.error;
			return;
		}
		shell.say('Gespeichert');
	}

	async function setSnooze(next: number) {
		error = '';
		const result = await request('/api/settings/preferences', 'PUT', {
			snooze_default_minutes: next
		});
		if (!result.ok) {
			error = result.error;
			return;
		}
		snooze = next;
		localStorage.setItem('bgmon_snooze_default', String(next));
		shell.say('Gespeichert');
	}

	async function setColor(key: ColorKey, value: string | null) {
		error = '';
		const result = await request('/api/settings/preferences', 'PUT', { [key]: value });
		if (!result.ok) {
			error = result.error;
			return;
		}
		colors[key] = value;
		mirror();
		shell.say('Gespeichert');
	}
</script>

<Page title="Darstellung" back="{BASE}/mehr">
	{#if loaded}
		<section class="c-group">
			<h2>Farbe</h2>
			<Segments label="Farbe" options={MODES} value={mode} onselect={setMode} />
		</section>
		<section class="c-group">
			<h2>Akzentfarbe</h2>
			{#each COLORS as color (color.key)}
				<div class="c-row">
					<span>
						{color.label}
						<small>{colors[color.key] ?? 'Standard'}</small>
					</span>
					<input
						class="swatch"
						type="color"
						aria-label={color.label}
						value={colors[color.key] ?? '#1b8f61'}
						onchange={(event) => setColor(color.key, event.currentTarget.value)}
					/>
				</div>
				<button
					class="c-secondary"
					type="button"
					disabled={!colors[color.key]}
					onclick={() => setColor(color.key, null)}
				>
					Zurücksetzen
				</button>
			{/each}
		</section>
		<section class="c-group">
			<h2>Stummschalten</h2>
			<Segments
				label="Stummschalten-Standard in Minuten"
				options={SNOOZE}
				value={snooze}
				onselect={setSnooze}
			/>
		</section>
		{#if error}<p class="c-error" role="alert">{error}</p>{/if}
	{:else if error}
		<p class="c-error" role="alert">{error}</p>
		<button class="c-secondary" type="button" onclick={load}>Erneut versuchen</button>
	{:else}
		<p class="c-hint">Lädt …</p>
	{/if}
</Page>

<style>
	.swatch {
		width: 44px;
		height: 44px;
		flex: none;
		padding: 0;
		border: 0;
		background: none;
		cursor: pointer;
	}
</style>
