<script lang="ts">
	import { goto } from '$app/navigation';
	import { page } from '$app/state';
	import { setAuthToken } from '#lib/auth.js';
	import { HOME } from '#lib/next/paths.js';
	import { safeLoginTarget } from '#lib/utils/loginNext.js';

	let email = $state('');
	let password = $state('');
	let busy = $state(false);
	let error = $state('');

	async function login(event: SubmitEvent) {
		event.preventDefault();
		if (busy) return;
		busy = true;
		error = '';
		try {
			const res = await fetch('/api/auth/login', {
				method: 'POST',
				headers: { 'Content-Type': 'application/json' },
				body: JSON.stringify({ email: email.trim(), password })
			});
			const data = await res.json().catch(() => null);
			if (res.ok && data?.token) {
				setAuthToken(data.token);
				const next = page.url.searchParams.get('next');
				await goto(next ? safeLoginTarget(next) : HOME, { replaceState: true });
			} else if (data?.error === 'account deactivated') {
				error = 'Dieses Konto ist deaktiviert.';
			} else if (res.status === 401) {
				error = 'E-Mail oder Passwort stimmt nicht.';
			} else if (res.status === 429) {
				error = 'Zu viele Versuche. Bitte warte kurz.';
			} else {
				error = `Anmelden hat nicht geklappt (Fehler ${res.status}).`;
			}
		} catch {
			error = 'Keine Verbindung zum Server.';
		}
		busy = false;
	}
</script>

<svelte:head><title>Anmelden, bgmon</title></svelte:head>

<div class="login">
	<form onsubmit={login} novalidate>
		<h1>bgmon</h1>
		<label class="c-field">
			E-Mail
			<input type="email" autocomplete="username" autocapitalize="none" bind:value={email} />
		</label>
		<label class="c-field">
			Passwort
			<input type="password" autocomplete="current-password" bind:value={password} />
		</label>
		{#if error}<p class="c-error" role="alert">{error}</p>{/if}
		<button class="c-primary" type="submit" disabled={busy || !email.trim() || !password}>
			{busy ? 'Einen Moment …' : 'Anmelden'}
		</button>
	</form>
</div>

<style>
	.login {
		display: flex;
		flex: 1;
		min-height: 0;
		padding: 24px;
		overflow: hidden auto;
	}

	form {
		width: 100%;
		margin: auto;
	}

	h1 {
		padding-bottom: 28px;
		color: var(--ink);
		font-size: 40px;
		letter-spacing: -0.02em;
	}
</style>
