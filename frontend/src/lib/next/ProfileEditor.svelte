<script lang="ts" module>
	export type Area = 'push' | 'call';
	export type Threshold =
		'critical_low' | 'low' | 'high' | 'critical_high' | 'no_data' | 'no_basal';

	export interface NotificationProfile {
		id: number;
		name: string;
		icon: string;
		start_time: string | null;
		assignments: { area: Area; threshold: Threshold }[];
		webhook_token: string | null;
	}
</script>

<script lang="ts">
	import { onDestroy, untrack } from 'svelte';
	import { request } from './request.js';
	import { getShell } from './shell.svelte.js';

	let {
		profile,
		onsaved,
		ondeleted
	}: {
		profile: NotificationProfile;
		onsaved: (id: number, changes: Partial<NotificationProfile>) => void;
		ondeleted: (id: number) => void;
	} = $props();

	const THRESHOLDS: { key: Threshold; label: string }[] = [
		{ key: 'critical_low', label: 'Kritisch tief' },
		{ key: 'low', label: 'Tief' },
		{ key: 'high', label: 'Hoch' },
		{ key: 'critical_high', label: 'Kritisch hoch' },
		{ key: 'no_data', label: 'Keine Daten' },
		{ key: 'no_basal', label: 'Basal fehlt' }
	];

	const shell = getShell();
	const initial = untrack(() => $state.snapshot(profile));

	let name = $state(initial.name);
	let icon = $state(initial.icon);
	let startTime = $state(initial.start_time ?? '');
	let areas = $state<Record<Threshold, Area | ''>>({
		critical_low: '',
		low: '',
		high: '',
		critical_high: '',
		no_data: '',
		no_basal: ''
	});
	for (const { area, threshold } of initial.assignments) areas[threshold] = area;

	let busy = $state(false);
	let confirming = $state(false);
	let error = $state('');
	let open = true;

	onDestroy(() => (open = false));

	const active = $derived(shell.live.profileId === initial.id);

	function fail(message: string) {
		busy = false;
		confirming = false;
		error = message;
		if (!open) shell.say(message);
	}

	function done(message: string) {
		if (open) shell.close();
		shell.say(message);
		shell.live.reload();
	}

	async function save(event: SubmitEvent) {
		event.preventDefault();
		if (busy) return;
		error = name.trim() ? '' : 'Bitte einen Namen eingeben.';
		if (error) return;

		const changes = {
			name: name.trim(),
			icon,
			start_time: startTime || null,
			assignments: THRESHOLDS.flatMap(({ key }) => {
				const area = areas[key];
				return area ? [{ area, threshold: key }] : [];
			})
		};
		busy = true;
		const result = await request(`/api/notifications/profiles/${initial.id}`, 'PATCH', changes);
		if (!result.ok) {
			fail(result.error);
			return;
		}
		onsaved(initial.id, changes);
		done('Gespeichert');
	}

	async function remove() {
		if (busy) return;
		error = '';
		if (!confirming) {
			confirming = true;
			return;
		}
		busy = true;
		const current = await request<{ profile_id: number | null }>('/api/notifications/active');
		if (!current.ok) {
			fail(current.error);
			return;
		}
		if (current.data.profile_id === initial.id) {
			shell.live.reload();
			fail('Aktiviere zuerst ein anderes Profil.');
			return;
		}
		const result = await request(`/api/notifications/profiles/${initial.id}`, 'DELETE');
		if (!result.ok) {
			fail(result.error);
			return;
		}
		ondeleted(initial.id);
		done('Gelöscht');
	}

	async function copyWebhook() {
		error = '';
		try {
			await navigator.clipboard.writeText(
				`${window.location.origin}/api/notifications/webhook/${initial.webhook_token}`
			);
			shell.say('Adresse kopiert');
		} catch {
			error = 'Das Kopieren hat nicht geklappt.';
		}
	}
</script>

<h2>Profil</h2>
<form onsubmit={save} novalidate>
	<label class="c-field">
		Name
		<input maxlength="100" autocomplete="off" bind:value={name} />
	</label>
	<label class="c-field">
		Symbol
		<input maxlength="4" autocomplete="off" bind:value={icon} />
	</label>
	<label class="c-field">
		Beginn
		<input type="time" bind:value={startTime} />
		<small>Dann wird das Profil von selbst aktiv. Leer: nur von Hand.</small>
	</label>
	{#each THRESHOLDS as threshold (threshold.key)}
		<label class="c-field">
			{threshold.label}
			<select bind:value={areas[threshold.key]}>
				<option value="">Aus</option>
				<option value="push">Push</option>
				<option value="call">Anruf</option>
			</select>
		</label>
		{#if threshold.key === 'critical_low' && !areas.critical_low}
			<p class="c-error" role="alert">Bei kritisch tiefen Werten kommt dann kein Alarm.</p>
		{/if}
	{/each}
	{#if error}<p class="c-error" role="alert">{error}</p>{/if}
	<button class="c-primary" type="submit" disabled={busy}>Speichern</button>
</form>
{#if initial.webhook_token}
	<button class="c-secondary" type="button" onclick={() => copyWebhook()}>
		Webhook-Adresse kopieren
	</button>
	<p class="c-hint">Wer die Adresse kennt, kann dieses Profil aktivieren. Gib sie nicht weiter.</p>
{/if}
{#if active}
	<p class="c-hint">Zum Löschen: Aktiviere zuerst ein anderes Profil.</p>
{:else}
	<button class="c-danger" type="button" disabled={busy} onclick={() => remove()}>
		{confirming ? 'Wirklich löschen?' : 'Profil löschen'}
	</button>
{/if}

<style>
	h2 {
		padding: 4px 0 14px;
		font-size: 22px;
	}
</style>
