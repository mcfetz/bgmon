<script lang="ts">
	import type { LogEntry } from '#lib/api/log.js';
	import { clockTime, decimal, ENTRY_NAME, entryAmount, isOwnEntry } from './glucose.js';
	import { dayLabel, editChanges, isEditable, isPending, timeInput } from './history.js';
	import { request } from './request.js';

	let {
		log,
		onclose,
		ondone
	}: {
		log: LogEntry;
		onclose: () => void;
		ondone: (message: string) => void;
	} = $props();

	// svelte-ignore state_referenced_locally
	let form = $state({
		value: decimal(log.value),
		time: timeInput(log.created_at),
		notes: log.notes ?? ''
	});
	let busy = $state(false);
	let confirming = $state(false);
	let error = $state('');

	const at = $derived(new Date(log.created_at));
	const amount = $derived(isOwnEntry(log) ? entryAmount(log) : '');

	async function send(method: 'PATCH' | 'DELETE', message: string, body?: unknown) {
		busy = true;
		error = '';
		const result = await request(`/api/log/${log.id}`, method, body);
		busy = false;
		if (!result.ok) {
			error = result.error;
			return;
		}
		ondone(message);
	}

	function save(event: SubmitEvent) {
		event.preventDefault();
		if (busy) return;
		const result = editChanges(log, form, Date.now());
		if ('error' in result) error = result.error;
		else if (Object.keys(result.changes).length === 0) onclose();
		else void send('PATCH', 'Gespeichert', result.changes);
	}

	function remove() {
		if (busy) return;
		if (confirming) void send('DELETE', 'Gelöscht');
		else confirming = true;
	}
</script>

<h2>{ENTRY_NAME[log.entry_type]}</h2>

{#if isEditable(log)}
	<form onsubmit={save} novalidate>
		{#if log.entry_type !== 'note'}
			<label class="c-field">
				Menge ({log.unit})
				<input inputmode="decimal" autocomplete="off" bind:value={form.value} />
			</label>
		{/if}
		<label class="c-field">
			Uhrzeit
			<input type="time" bind:value={form.time} />
		</label>
		<label class="c-field">
			Notiz
			<textarea rows="2" bind:value={form.notes}></textarea>
		</label>
		{#if error}<p class="c-error" role="alert">{error}</p>{/if}
		<button class="c-primary" type="submit" disabled={busy}>Speichern</button>
	</form>
{:else}
	<div class="c-row">
		<span>
			{log.notes || ENTRY_NAME[log.entry_type]}
			<small>{dayLabel(at, Date.now())}, {clockTime(at.getTime())} Uhr</small>
		</span>
		{#if amount}<span class="c-value">{amount}</span>{/if}
	</div>
	<p class="c-hint">
		{isPending(log)
			? 'Wird übertragen, sobald du online bist.'
			: 'Dieser Eintrag lässt sich nicht ändern.'}
	</p>
	{#if error}<p class="c-error" role="alert">{error}</p>{/if}
{/if}

{#if !isPending(log)}
	<button class="c-danger" type="button" disabled={busy} onclick={remove}>
		{confirming ? 'Wirklich löschen?' : 'Löschen'}
	</button>
{/if}

<style>
	h2 {
		padding: 4px 0 14px;
		color: var(--ink);
		font-size: 22px;
	}

	textarea {
		padding-top: 10px;
		resize: none;
	}
</style>
