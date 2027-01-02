<script lang="ts">
	import { onMount } from 'svelte';
	import { BASE } from '#lib/next/paths.js';
	import Page from '#lib/next/Page.svelte';
	import { request } from '#lib/next/request.js';
	import { getShell } from '#lib/next/shell.svelte.js';

	type Role = 'patient' | 'observer' | 'admin';
	interface User {
		id: number;
		email: string;
		display_name: string;
		role: Role;
	}

	const ROLE_LABEL: Record<Role, string> = {
		patient: 'Patient',
		observer: 'Begleitung',
		admin: 'Admin'
	};

	const shell = getShell();

	let loaded = $state(false);
	let admin = $state(false);
	let error = $state('');
	let users = $state.raw<User[]>([]);
	let saving = $state(false);
	let formError = $state('');
	let name = $state('');
	let email = $state('');
	let password = $state('');
	let role = $state<'observer' | 'patient'>('observer');

	const hasPatient = $derived(users.some((user) => user.role === 'patient'));

	async function fetchUsers(): Promise<string> {
		const result = await request<User[]>('/api/users');
		if (result.ok) users = result.data;
		return result.ok ? '' : result.error;
	}

	async function load() {
		error = '';
		const me = await request<{ role: Role }>('/api/auth/me');
		if (!me.ok) {
			error = me.error;
			return;
		}
		admin = me.data.role === 'admin';
		if (admin) {
			error = await fetchUsers();
			if (error) return;
		}
		loaded = true;
	}

	onMount(load);

	async function save(event: SubmitEvent) {
		event.preventDefault();
		const display = name.trim();
		const mail = email.trim();
		formError = '';
		if (!display) {
			formError = 'Bitte einen Namen eingeben.';
			return;
		}
		if (!mail.includes('@')) {
			formError = 'Das ist keine gültige E-Mail-Adresse.';
			return;
		}
		if (password.length < 6) {
			formError = 'Das Passwort braucht mindestens 6 Zeichen.';
			return;
		}

		saving = true;
		const result = await request('/api/users', 'POST', {
			email: mail,
			password,
			role,
			display_name: display
		});
		if (!result.ok) {
			saving = false;
			formError = result.status === 409 ? 'Diese E-Mail-Adresse ist schon vergeben.' : result.error;
			return;
		}
		name = '';
		email = '';
		password = '';
		role = 'observer';
		formError = await fetchUsers();
		saving = false;
		shell.say('Konto angelegt');
	}
</script>

<Page title="Benutzer" back="{BASE}/mehr">
	{#if loaded && !admin}
		<p class="c-hint">Nur Admins verwalten Benutzer.</p>
	{:else if loaded}
		<section class="c-group">
			<h2>Konten</h2>
			{#each users as user (user.id)}
				<div class="c-row">
					<span>
						{user.display_name}
						<small>{user.email}</small>
					</span>
					<span class="c-value">{ROLE_LABEL[user.role]}</span>
				</div>
			{:else}
				<p class="c-hint">Noch keine Konten.</p>
			{/each}
		</section>

		<section class="c-group">
			<h2>Neues Konto</h2>
			<form onsubmit={save} novalidate>
				<label class="c-field">
					Anzeigename
					<input autocomplete="off" bind:value={name} />
				</label>
				<label class="c-field">
					E-Mail
					<input
						type="email"
						inputmode="email"
						autocomplete="off"
						autocapitalize="off"
						bind:value={email}
					/>
				</label>
				<label class="c-field">
					Passwort (mindestens 6 Zeichen)
					<input type="password" autocomplete="new-password" bind:value={password} />
				</label>
				<label class="c-field">
					Rolle
					<select bind:value={role}>
						<option value="observer">Begleitung</option>
						{#if !hasPatient}<option value="patient">Patient</option>{/if}
					</select>
					{#if hasPatient}<small>Es gibt schon einen Patienten.</small>{/if}
				</label>
				{#if formError}<p class="c-error" role="alert">{formError}</p>{/if}
				<button class="c-primary" type="submit" disabled={saving}>Anlegen</button>
			</form>
		</section>
	{:else if error}
		<p class="c-error" role="alert">{error}</p>
		<button class="c-secondary" type="button" onclick={() => load()}>Erneut versuchen</button>
	{:else}
		<p class="c-hint">Lädt …</p>
	{/if}
</Page>
