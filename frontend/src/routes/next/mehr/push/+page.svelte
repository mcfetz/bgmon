<script lang="ts">
	import { onMount } from 'svelte';
	import { BASE } from '#lib/next/paths.js';
	import Page from '#lib/next/Page.svelte';
	import { disablePush, enablePush, pushActive, pushSupported } from '#lib/next/push.js';
	import { request } from '#lib/next/request.js';
	import { getShell } from '#lib/next/shell.svelte.js';

	const shell = getShell();

	let loaded = $state(false);
	let supported = $state(true);
	let publicKey = $state('');
	let active = $state(false);
	let busy = $state(false);
	let error = $state('');

	async function load() {
		error = '';
		supported = pushSupported();
		if (!supported) {
			loaded = true;
			return;
		}
		const key = await request<{ public_key: string }>('/api/alarms/vapid-public-key');
		if (!key.ok) {
			error = key.error;
			return;
		}
		publicKey = key.data.public_key;
		active = await pushActive();
		loaded = true;
	}

	onMount(load);

	async function toggle() {
		error = '';
		busy = true;
		const result = active ? await disablePush() : await enablePush(publicKey);
		busy = false;
		if (!result.ok) {
			error = result.error;
			return;
		}
		active = !active;
		shell.say(active ? 'Push ist an' : 'Push ist aus');
	}

	async function testPush() {
		error = '';
		busy = true;
		const result = await request('/api/alarms/test-push', 'POST');
		busy = false;
		if (!result.ok) {
			error = result.error;
			return;
		}
		shell.say('Testnachricht gesendet');
	}
</script>

<Page title="Push" back="{BASE}/mehr">
	{#if loaded}
		<section class="c-group">
			<h2>Benachrichtigungen</h2>
			{#if !supported}
				<p class="c-hint">Push geht nur in der installierten App über HTTPS.</p>
			{:else if !publicKey}
				<p class="c-hint">Push ist auf diesem Server nicht eingerichtet.</p>
			{:else}
				<div class="c-row">
					<span>Push auf diesem Gerät</span>
					<span class="c-value">{active ? 'Eingeschaltet' : 'Ausgeschaltet'}</span>
				</div>
				<button
					class={active ? 'c-secondary' : 'c-primary'}
					type="button"
					disabled={busy}
					onclick={() => toggle()}
				>
					{active ? 'Ausschalten' : 'Einschalten'}
				</button>
				{#if active}
					<button class="c-secondary" type="button" disabled={busy} onclick={() => testPush()}>
						Testnachricht senden
					</button>
				{/if}
			{/if}
		</section>
		{#if error}<p class="c-error" role="alert">{error}</p>{/if}
	{:else if error}
		<p class="c-error" role="alert">{error}</p>
		<button class="c-secondary" type="button" onclick={load}>Erneut versuchen</button>
	{:else}
		<p class="c-hint">Lädt …</p>
	{/if}
</Page>
