<script lang="ts">
	let {
		value,
		quick = false,
		size
	}: { value: number | null; quick?: boolean; size?: string } = $props();

	const NUMBERS = [0, 1, 2, 3, 4, 5, 6, 7, 8, 9];
	const places = $derived(
		value === null ? ['', '', ''] : [...String(Math.round(value)).padStart(3, ' ')]
	);
</script>

<span class="digits" class:quick style:--h={size} aria-hidden="true">
	{#if value === null}
		<span class="none">–</span>
	{:else}
		{#each places as place, index (index)}
			<span class="col" class:gone={place === ' '}>
				<span class="reel" style:transform="translateY({Number(place) * -10}%)">
					{#each NUMBERS as n (n)}<span>{n}</span>{/each}
				</span>
			</span>
		{/each}
	{/if}
</span>

<style>
	.digits {
		--h: clamp(92px, 14.6svh, 124px);
		display: flex;
		height: var(--h);
		margin-left: -6px;
		font-size: calc(var(--h) * 1.11);
		font-variant-numeric: tabular-nums;
		font-weight: 600;
		line-height: var(--h);
	}

	.none {
		margin-left: 6px;
		opacity: 0.4;
	}

	.col {
		width: 0.94ch;
		height: var(--h);
		overflow: hidden;
		transition:
			width 0.5s var(--glide),
			opacity 0.3s;
	}

	.col.gone {
		width: 0;
		opacity: 0;
	}

	.reel {
		display: block;
		transition: transform 0.75s var(--glide);
		will-change: transform;
	}

	.reel span {
		display: block;
		width: 1ch;
		height: var(--h);
		margin-left: -0.03ch;
		text-align: center;
	}

	.quick .reel,
	.quick .col {
		transition-duration: 0.13s;
	}
</style>
