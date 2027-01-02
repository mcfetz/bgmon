<script lang="ts">
	import { onMount } from 'svelte';
	import { BASE } from '#lib/next/paths.js';
	import Page from '#lib/next/Page.svelte';
	import ProfileEditor, { type NotificationProfile } from '#lib/next/ProfileEditor.svelte';
	import { request } from '#lib/next/request.js';
	import { getShell } from '#lib/next/shell.svelte.js';

	const shell = getShell();

	let profiles = $state.raw<NotificationProfile[] | null>(null);
	let editing = $state.raw<NotificationProfile | null>(null);
	let newName = $state('');
	let creating = $state(false);
	let error = $state('');
	let createError = $state('');
	let latest = 0;

	async function load() {
		const run = ++latest;
		error = '';
		const result = await request<NotificationProfile[]>('/api/notifications/profiles');
		if (run !== latest) return;
		if (!result.ok) {
			profiles = null;
			error = result.error;
			return;
		}
		profiles = result.data;
	}

	onMount(() => {
		void load();
		shell.live.reload();
	});

	function edit(profile: NotificationProfile) {
		editing = profile;
		shell.open('Profil bearbeiten', editor);
	}

	function onSaved(id: number, changes: Partial<NotificationProfile>) {
		profiles = profiles?.map((p) => (p.id === id ? { ...p, ...changes } : p)) ?? null;
		void load();
	}

	function onDeleted(id: number) {
		profiles = profiles?.filter((p) => p.id !== id) ?? null;
		void load();
	}

	async function create(event: SubmitEvent) {
		event.preventDefault();
		if (creating) return;
		const name = newName.trim();
		createError = name ? '' : 'Bitte einen Namen eingeben.';
		if (createError) return;

		creating = true;
		const body = { name, icon: '🔔', assignments: [] };
		const result = await request<{ id: number } & Partial<NotificationProfile>>(
			'/api/notifications/profiles',
			'POST',
			body
		);
		creating = false;
		if (!result.ok) {
			createError = result.error;
			return;
		}
		const created: NotificationProfile = {
			...body,
			start_time: null,
			webhook_token: null,
			...result.data
		};
		newName = '';
		profiles = [...(profiles ?? []), created];
		shell.live.reload();
		edit(created);
		void load();
	}
</script>

{#snippet editor()}
	{#if editing}
		{#key editing.id}
			<ProfileEditor profile={editing} onsaved={onSaved} ondeleted={onDeleted} />
		{/key}
	{/if}
{/snippet}

<Page title="Profile" back="{BASE}/mehr">
	{#if profiles}
		<div class="c-group">
			{#each profiles as profile (profile.id)}
				<button class="c-row" type="button" onclick={() => edit(profile)}>
					<span>
						{profile.icon}
						{profile.name}
						{#if profile.start_time}<small>ab {profile.start_time} Uhr</small>{/if}
					</span>
					{#if profile.id === shell.live.profileId}<span class="c-value">aktiv</span>{/if}
				</button>
			{:else}
				<p class="c-hint">Noch keine Profile.</p>
			{/each}
		</div>
		<form onsubmit={create} novalidate>
			<label class="c-field">
				Neues Profil
				<input maxlength="100" autocomplete="off" placeholder="Name" bind:value={newName} />
			</label>
			{#if createError}<p class="c-error" role="alert">{createError}</p>{/if}
			<button class="c-secondary" type="submit" disabled={creating}>Anlegen</button>
		</form>
	{:else if error}
		<p class="c-error" role="alert">{error}</p>
		<button class="c-secondary" type="button" onclick={() => load()}>Erneut versuchen</button>
	{:else}
		<p class="c-hint">Lädt …</p>
	{/if}
</Page>
