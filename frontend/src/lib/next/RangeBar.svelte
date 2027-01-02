<script lang="ts">
	import { decimal } from './glucose.js';

	let { below, inRange, above }: { below: number; inRange: number; above: number } = $props();

	const parts = $derived([
		{ name: 'Darunter', value: below, color: 'var(--low)' },
		{ name: 'Im Ziel', value: inRange, color: 'var(--ok)' },
		{ name: 'Darüber', value: above, color: 'var(--high)' }
	]);
</script>

<div class="bar" aria-hidden="true">
	{#each parts as part (part.name)}
		<i style:width="{part.value}%" style:background={part.color}></i>
	{/each}
</div>
<dl>
	{#each parts as part (part.name)}
		<div>
			<dt>{part.name}</dt>
			<dd>{decimal(part.value)} %</dd>
		</div>
	{/each}
</dl>

<style>
	.bar {
		display: flex;
		height: 16px;
		overflow: hidden;
		border-radius: 8px;
		background: var(--press);
	}

	i {
		transition: width 0.5s var(--glide);
	}

	@media (prefers-reduced-motion: reduce) {
		i {
			transition: none;
		}
	}

	dl {
		display: flex;
		justify-content: space-between;
		margin: 0;
		padding-top: 8px;
		font-variant-numeric: tabular-nums;
	}

	div:nth-child(2) {
		text-align: center;
	}

	div:last-child {
		text-align: right;
	}

	dt {
		color: var(--muted);
		font-size: 13px;
	}

	dd {
		margin: 0;
		color: var(--ink);
		font-size: 17px;
		font-weight: 600;
	}
</style>
