<script lang="ts">
	import { prefersReducedMotion } from 'svelte/motion';
	import { slide } from 'svelte/transition';
	import type { LogEntry } from '#lib/api/log.js';
	import { clockTime, ENTRY_NAME, entryAmount, isOwnEntry } from './glucose.js';
	import { isEditable, type DayGroup } from './history.js';

	let {
		groups,
		active = null,
		marked = null,
		onmark,
		onopen
	}: {
		groups: readonly DayGroup[];
		/** Id des Eintrags, der gerade auf der Kurve angesteuert wird. */
		active?: number | null;
		/** Id des angetippten Eintrags. */
		marked?: number | null;
		onmark: (log: LogEntry) => void;
		onopen: (log: LogEntry) => void;
	} = $props();

	let list: HTMLElement;

	const reveal = () =>
		list.querySelector('.entry-box.active')?.scrollIntoView({ block: 'nearest' });

	$effect(() => {
		if (active !== null) reveal();
	});
</script>

<div bind:this={list}>
	{#each groups as group (group.label)}
		<section class="c-group">
			<h2>{group.label}</h2>
			{#each group.logs as log (log.id)}
				{@const amount = isOwnEntry(log) ? entryAmount(log) : ''}
				<div class="entry-box" class:active={log.id === active}>
					<button
						class="c-row"
						type="button"
						aria-expanded={log.id === marked}
						onclick={() => onmark(log)}
					>
						<span class="entry">
							<span class="time">{clockTime(new Date(log.created_at).getTime())}</span>
							<span class="text">{log.notes || ENTRY_NAME[log.entry_type]}</span>
						</span>
						{#if amount || log.sync_state}
							<span class="c-value">
								{amount}
								{#if log.sync_state}<small>wartet</small>{/if}
							</span>
						{/if}
					</button>
					{#if log.id === marked}
						<button
							class="open"
							type="button"
							transition:slide={{ duration: prefersReducedMotion.current ? 0 : 220 }}
							onintroend={reveal}
							onclick={() => onopen(log)}
						>
							{isEditable(log) ? 'Bearbeiten' : 'Details'}
						</button>
					{/if}
				</div>
			{/each}
		</section>
	{/each}
</div>

<style>
	.entry {
		display: flex;
		align-items: baseline;
		gap: 12px;
	}

	.time {
		flex: none;
		color: var(--muted);
		font-weight: 450;
	}

	.text {
		display: -webkit-box;
		min-width: 0;
		overflow: hidden;
		-webkit-box-orient: vertical;
		-webkit-line-clamp: 2;
		line-clamp: 2;
	}

	.entry-box {
		margin: 0 -12px;
		padding: 0 12px;
		border-radius: 14px;
		transition: background 0.2s;
	}

	.entry-box.active {
		background: var(--press);
	}

	.open {
		display: block;
		width: 100%;
		height: 46px;
		padding-bottom: 6px;
		color: var(--ink);
		font-size: 16px;
		font-weight: 650;
		text-align: left;
	}
</style>
