<script lang="ts">
	import { onMount } from 'svelte';
	import Page from '#lib/next/Page.svelte';
	import { BASE } from '#lib/next/paths.js';
	import { request } from '#lib/next/request.js';
	import { getVisibleWhatsNewEntries, type WhatsNewEntry } from '#lib/whatsNew/releases.js';
	import { markVisibleWhatsNewSeen } from '#lib/whatsNew/state.js';

	const DATE = new Intl.DateTimeFormat('de-DE', { day: '2-digit', month: 'long', year: 'numeric' });

	let loaded = $state(false);
	let error = $state('');
	let version = $state('');
	let entries = $state<readonly WhatsNewEntry[]>([]);

	function dateText(isoDate: string): string {
		const parsed = new Date(isoDate);
		return Number.isNaN(parsed.getTime()) ? isoDate : DATE.format(parsed);
	}

	function isCurrent(entry: WhatsNewEntry): boolean {
		return entry.versionPrefixes.some((prefix) => version.startsWith(prefix));
	}

	async function load() {
		error = '';
		const result = await request<{ version: string }>('/api/version');
		if (!result.ok) {
			error = result.error;
			return;
		}
		if (!result.data?.version) {
			error = 'Die Version ist nicht lesbar.';
			return;
		}
		version = result.data.version;
		entries = getVisibleWhatsNewEntries(version);
		markVisibleWhatsNewSeen(version);
		loaded = true;
	}

	onMount(load);
</script>

<Page title="Was ist neu" back="{BASE}/mehr">
	{#if loaded}
		{#each entries as entry (entry.id)}
			<section class="c-group">
				<h2>{dateText(entry.publishedAt)}{isCurrent(entry) ? ' · Aktuell' : ''}</h2>
				<h3>{entry.title}</h3>
				<ul>
					{#each entry.highlights as highlight}
						<li>{highlight}</li>
					{/each}
				</ul>
			</section>
		{:else}
			<p class="c-hint">Gerade nichts Neues.</p>
		{/each}
	{:else if error}
		<p class="c-error" role="alert">{error}</p>
		<button class="c-secondary" type="button" onclick={load}>Erneut versuchen</button>
	{:else}
		<p class="c-hint">Lädt …</p>
	{/if}
</Page>

<style>
	h3 {
		padding-bottom: 8px;
		color: var(--ink);
		font-size: 17px;
		font-weight: 650;
		line-height: 1.3;
	}

	ul {
		padding: 0;
		list-style: none;
	}

	li {
		padding: 10px 0;
		border-top: 1px solid var(--line);
		color: var(--ink);
		font-size: 15px;
		line-height: 1.45;
	}
</style>
