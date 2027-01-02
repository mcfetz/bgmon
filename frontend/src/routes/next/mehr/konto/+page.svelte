<script lang="ts">
	import { onMount } from 'svelte';
	import { logout } from '#lib/auth.js';
	import { BASE } from '#lib/next/paths.js';
	import Page from '#lib/next/Page.svelte';
	import { request } from '#lib/next/request.js';
	import { passwordProblem } from '#lib/next/rules.js';
	import { getShell } from '#lib/next/shell.svelte.js';
	import { pendingLogEntries } from '#lib/stores/pendingLogs.js';

	type Me = { id: number; email: string; display_name: string | null };

	const shell = getShell();

	let loaded = $state(false);
	let error = $state('');
	let userId = $state(0);
	let savedName = $state('');
	let savedEmail = $state('');

	let name = $state('');
	let email = $state('');
	let current = $state('');
	let next = $state('');
	let repeat = $state('');

	let nameError = $state('');
	let emailError = $state('');
	let passwordError = $state('');
	let logoutError = $state('');
	let busy = $state<'' | 'name' | 'email' | 'password' | 'logout'>('');
	let logoutArmed = $state(false);

	const waiting = $derived($pendingLogEntries.length);

	async function load() {
		error = '';
		const result = await request<Me>('/api/auth/me');
		if (!result.ok) {
			error = result.error;
			return;
		}
		userId = result.data.id;
		savedName = result.data.display_name ?? '';
		savedEmail = result.data.email;
		name = savedName;
		email = savedEmail;
		loaded = true;
	}

	onMount(load);

	async function saveName(event: SubmitEvent) {
		event.preventDefault();
		nameError = '';
		const value = name.trim();
		if (!value) {
			nameError = 'Bitte einen Namen eingeben.';
			return;
		}
		if (value === savedName) {
			shell.say('Nichts geändert');
			return;
		}

		busy = 'name';
		const result = await request(`/api/users/${userId}`, 'PUT', { display_name: value });
		busy = '';
		if (!result.ok) {
			nameError = result.error;
			return;
		}
		savedName = value;
		name = value;
		shell.say('Gespeichert');
	}

	async function saveEmail(event: SubmitEvent) {
		event.preventDefault();
		emailError = '';
		const value = email.trim();
		if (!value) {
			emailError = 'Bitte eine E-Mail-Adresse eingeben.';
			return;
		}
		if (value === savedEmail) {
			shell.say('Nichts geändert');
			return;
		}

		busy = 'email';
		const result = await request('/api/settings/email', 'POST', { email: value });
		busy = '';
		if (!result.ok) {
			emailError = result.error;
			return;
		}
		savedEmail = value;
		email = value;
		shell.say('Gespeichert');
	}

	async function savePassword(event: SubmitEvent) {
		event.preventDefault();
		passwordError = '';
		if (!current && !next && !repeat) {
			passwordError = 'Bitte das aktuelle und das neue Passwort eingeben.';
			return;
		}
		const problem = passwordProblem(current, next, repeat);
		if (problem) {
			passwordError = problem;
			return;
		}

		busy = 'password';
		const result = await request('/api/settings/password', 'POST', {
			current_password: current,
			new_password: next
		});
		busy = '';
		if (!result.ok) {
			passwordError = result.error;
			return;
		}
		current = '';
		next = '';
		repeat = '';
		shell.say('Passwort geändert');
	}

	async function signOut() {
		if (!logoutArmed) {
			logoutArmed = true;
			return;
		}
		busy = 'logout';
		logoutError = '';
		try {
			await logout();
		} catch {
			busy = '';
			logoutArmed = false;
			logoutError = 'Abmelden hat nicht geklappt. Bitte erneut versuchen.';
		}
	}
</script>

<Page title="Konto" back="{BASE}/mehr">
	{#if loaded}
		<section class="c-group">
			<h2>Name</h2>
			<form onsubmit={saveName} novalidate>
				<label class="c-field">
					Anzeigename
					<input autocomplete="name" bind:value={name} />
				</label>
				{#if nameError}<p class="c-error" role="alert">{nameError}</p>{/if}
				<button class="c-primary" type="submit" disabled={busy === 'name'}>Speichern</button>
			</form>
		</section>

		<section class="c-group">
			<h2>E-Mail</h2>
			<form onsubmit={saveEmail} novalidate>
				<label class="c-field">
					E-Mail-Adresse
					<input type="email" inputmode="email" autocomplete="email" bind:value={email} />
				</label>
				{#if emailError}<p class="c-error" role="alert">{emailError}</p>{/if}
				<button class="c-primary" type="submit" disabled={busy === 'email'}>Speichern</button>
			</form>
		</section>

		<section class="c-group">
			<h2>Passwort</h2>
			<form onsubmit={savePassword} novalidate>
				<label class="c-field">
					Aktuelles Passwort
					<input type="password" autocomplete="current-password" bind:value={current} />
				</label>
				<label class="c-field">
					Neues Passwort
					<input type="password" autocomplete="new-password" bind:value={next} />
				</label>
				<label class="c-field">
					Neues Passwort wiederholen
					<input type="password" autocomplete="new-password" bind:value={repeat} />
				</label>
				{#if passwordError}<p class="c-error" role="alert">{passwordError}</p>{/if}
				<button class="c-primary" type="submit" disabled={busy === 'password'}>
					Passwort ändern
				</button>
			</form>
		</section>
	{:else if error}
		<p class="c-error" role="alert">{error}</p>
		<button class="c-secondary" type="button" onclick={() => load()}>Erneut versuchen</button>
	{:else}
		<p class="c-hint">Lädt …</p>
	{/if}

	<section class="c-group">
		<h2>Abmelden</h2>
		{#if waiting > 0}
			<p class="c-error" role="alert">
				{waiting === 1
					? '1 Eintrag ist noch nicht übertragen.'
					: `${waiting} Einträge sind noch nicht übertragen.`}
			</p>
		{/if}
		{#if logoutError}<p class="c-error" role="alert">{logoutError}</p>{/if}
		<button class="c-danger" type="button" disabled={busy === 'logout'} onclick={() => signOut()}>
			{logoutArmed ? 'Wirklich abmelden?' : 'Abmelden'}
		</button>
	</section>
</Page>
