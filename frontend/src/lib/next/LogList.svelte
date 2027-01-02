<script lang="ts">
	import type { LogEntry } from '#lib/api/log.js';
	import { clockTime, ENTRY_NAME, entryAmount, isOwnEntry } from './glucose.js';
	import type { DayGroup } from './history.js';

	let {
		groups,
		active = null,
		onselect
	}: {
		groups: readonly DayGroup[];
		/** Id des Eintrags, der gerade auf der Kurve angesteuert wird. */
		active?: number | null;
		onselect: (log: LogEntry) => void;
	} = $props();
</script>

{#each groups as group (group.label)}
	<section class="c-group">
		<h2>{group.label}</h2>
		{#each group.logs as log (log.id)}
			{@const amount = isOwnEntry(log) ? entryAmount(log) : ''}
			<button
				class="c-row"
				class:active={log.id === active}
				type="button"
				onclick={() => onselect(log)}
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
		{/each}
	</section>
{/each}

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

	.c-row.active {
		background: var(--press);
	}
</style>
