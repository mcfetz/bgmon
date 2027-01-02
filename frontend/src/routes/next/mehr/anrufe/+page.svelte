<script lang="ts">
	import { onMount } from 'svelte';
	import { BASE } from '#lib/next/paths.js';
	import Page from '#lib/next/Page.svelte';
	import { request } from '#lib/next/request.js';
	import { getShell } from '#lib/next/shell.svelte.js';

	type Numbers = { numbers: string[]; current: string | null };

	const shell = getShell();

	let loaded = $state(false);
	let saving = $state(false);
	let testing = $state(false);
	let armed = $state(false);
	let error = $state('');
	let numbers = $state<string[]>([]);
	let savedFrom = $state('');
	let savedPhone = $state('');
	let from = $state('');
	let phone = $state('');

	const dirty = $derived(from !== savedFrom || phone.trim() !== savedPhone);

	$effect(() => {
		if (dirty) armed = false;
	});

	async function load() {
		error = '';
		const me = await request<{ phone_number: string | null }>('/api/auth/me');
		if (!me.ok) {
			error = me.error;
			return;
		}
		const list = await request<Numbers>('/api/settings/twilio/numbers');
		if (!list.ok) {
			error = list.error;
			return;
		}
		numbers = list.data.numbers;
		savedFrom = list.data.current ?? numbers[0] ?? '';
		savedPhone = me.data.phone_number ?? '';
		from = savedFrom;
		phone = savedPhone;
		loaded = true;
	}

	onMount(load);

	async function save(event: SubmitEvent) {
		event.preventDefault();
		error = '';
		const body = { from_number: from, phone_number: phone.trim() };
		saving = true;
		const result = await request('/api/settings/twilio', 'POST', body);
		saving = false;
		if (!result.ok) {
			error = result.error;
			return;
		}
		savedFrom = body.from_number;
		savedPhone = body.phone_number;
		phone = savedPhone;
		shell.say('Gespeichert');
	}

	async function testCall() {
		if (!armed) {
			armed = true;
			return;
		}
		error = '';
		testing = true;
		const result = await request('/api/settings/twilio/test', 'POST');
		testing = false;
		armed = false;
		if (!result.ok) {
			error = result.error;
			return;
		}
		shell.say('Testanruf gestartet');
	}
</script>

<Page title="Anrufe" back="{BASE}/mehr">
	{#if loaded}
		<form onsubmit={save} novalidate>
			<section class="c-group">
				<h2>Nummern</h2>
				<label class="c-field">
					Anrufende Nummer
					<select bind:value={from}>
						{#each numbers as number (number)}
							<option value={number}>{number}</option>
						{/each}
					</select>
				</label>
				<label class="c-field">
					Deine Nummer
					<input type="tel" autocomplete="tel" bind:value={phone} />
				</label>
				<button class="c-primary" type="submit" disabled={saving}>Speichern</button>
			</section>
		</form>
		<section class="c-group">
			<h2>Test</h2>
			{#if dirty}
				<p class="c-hint">Erst speichern, dann den Testanruf starten.</p>
			{:else if armed}
				<p class="c-hint">Dein Telefon klingelt gleich. Tippe noch einmal zum Anrufen.</p>
			{/if}
			<button
				class="c-secondary"
				type="button"
				disabled={testing || saving || dirty}
				onclick={() => testCall()}
			>
				{armed ? 'Jetzt anrufen' : 'Testanruf'}
			</button>
		</section>
		{#if error}<p class="c-error" role="alert">{error}</p>{/if}
	{:else if error}
		<p class="c-error" role="alert">{error}</p>
		<button class="c-secondary" type="button" onclick={load}>Erneut versuchen</button>
	{:else}
		<p class="c-hint">Lädt …</p>
	{/if}
</Page>
