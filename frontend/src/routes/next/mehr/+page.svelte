<script lang="ts">
	import { onMount } from 'svelte';
	import { BASE } from '#lib/next/paths.js';
	import Icon from '#lib/next/Icon.svelte';
	import Page from '#lib/next/Page.svelte';
	import { request } from '#lib/next/request.js';

	type Role = 'patient' | 'observer' | 'admin';
	type Item = { slug: string; label: string; show?: (role: Role) => boolean };
	type Group = { title: string; items: Item[] };

	const GROUPS: Group[] = [
		{
			title: 'Alltag',
			items: [
				{ slug: 'grenzwerte', label: 'Grenzwerte' },
				{ slug: 'behandlung', label: 'Behandlung' },
				{ slug: 'vorraete', label: 'Vorräte', show: (role) => role !== 'patient' },
				{ slug: 'darstellung', label: 'Darstellung' }
			]
		},
		{
			title: 'Alarme',
			items: [
				{ slug: 'profile', label: 'Profile' },
				{ slug: 'push', label: 'Push' },
				{ slug: 'anrufe', label: 'Anrufe' }
			]
		},
		{
			title: 'Verwaltung',
			items: [
				{ slug: 'konto', label: 'Konto' },
				{ slug: 'benutzer', label: 'Benutzer', show: (role) => role === 'admin' },
				{ slug: 'prognose', label: 'Prognose', show: (role) => role === 'admin' }
			]
		},
		{
			title: 'Info',
			items: [
				{ slug: 'hilfe', label: 'Hilfe' },
				{ slug: 'neu', label: 'Was ist neu' }
			]
		}
	];

	let role = $state<Role | null>(null);
	let version = $state('');
	let error = $state('');

	async function load() {
		error = '';
		const [me, info] = await Promise.all([
			request<{ role: Role }>('/api/auth/me'),
			request<{ version: string }>('/api/version')
		]);
		role = me.ok ? me.data.role : null;
		if (info.ok) version = info.data.version;
		error = !me.ok ? me.error : !info.ok ? info.error : '';
	}

	onMount(load);

	function visible(items: Item[], current: Role): Item[] {
		return items.filter((item) => !item.show || item.show(current));
	}
</script>

<Page title="Mehr">
	{#if role}
		{#each GROUPS as group (group.title)}
			<section class="c-group">
				<h2>{group.title}</h2>
				{#each visible(group.items, role) as item (item.slug)}
					<a class="c-row" href="{BASE}/mehr/{item.slug}">
						<span>{item.label}</span>
						<Icon name="next" size={20} />
					</a>
				{/each}
			</section>
		{/each}
	{/if}
	{#if error}
		<p class="c-error" role="alert">{error}</p>
		<button class="c-secondary" type="button" onclick={load}>Erneut versuchen</button>
	{:else if !role}
		<p class="c-hint">Lädt …</p>
	{/if}
	{#if version}<p class="c-hint">Version {version}</p>{/if}
</Page>
