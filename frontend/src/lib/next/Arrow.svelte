<script lang="ts">
	import type { trendOf } from './glucose.js';

	let { trend, size = 46 }: { trend: NonNullable<ReturnType<typeof trendOf>>; size?: number } =
		$props();
</script>

<svg
	class="arrow"
	width={size}
	height={size}
	viewBox="0 0 46 46"
	style:transform="rotate({trend.angle}deg)"
	aria-hidden="true"
>
	<path
		d={trend.double ? 'M5 14h30M5 32h30M26 6l8 8-8 8M26 24l8 8-8 8' : 'M6 23h33M26 10l13 13-13 13'}
	/>
</svg>

<style>
	.arrow {
		flex: none;
		fill: none;
		stroke: var(--zone);
		stroke-linecap: round;
		stroke-linejoin: round;
		stroke-width: 4.5;
		transition:
			transform 0.8s var(--spring),
			opacity 0.25s;
	}
</style>
