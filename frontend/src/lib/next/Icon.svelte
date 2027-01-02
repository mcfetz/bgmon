<script lang="ts" module>
	const PATHS = {
		drop: 'M12 3.5c3.6 4.3 6 7.3 6 10.5a6 6 0 0 1-12 0c0-3.2 2.4-6.2 6-10.5Z',
		history: 'M3.5 12a8.5 8.5 0 1 0 2.6-6.1L3.5 8.3M3.5 4v4.3h4.3M12 7.5V12l3 2',
		trends: 'M5 20v-7M12 20V4M19 20v-11',
		more: 'M4 7h16M4 12h16M4 17h10',
		plus: 'M12 4v16M4 12h16',
		minus: 'M4 12h16',
		bell: 'M6 9a6 6 0 0 1 12 0c0 6 2.5 7.5 2.5 7.5h-17S6 15 6 9M10 20a2.2 2.2 0 0 0 4 0',
		chevron: 'm6 9 6 6 6-6',
		back: 'm15 5-7 7 7 7',
		next: 'm9 5 7 7-7 7',
		close: 'M6 6l12 12M18 6 6 18',
		check: 'm5 12.5 4.5 4.5L19 7.5',
		camera:
			'M4 8.5h3.2L9 6h6l1.800 2.500H20a1 1 0 0 1 1 1V18a1 1 0 0 1-1 1H4a1 1 0 0 1-1-1V9.500a1 1 0 0 1 1-1ZM15.500 13.500a3.500 3.500 0 1 1-7 0 3.500 3.500 0 0 1 7 0Z'
	} as const;

	export type IconName = keyof typeof PATHS;
</script>

<script lang="ts">
	let {
		name,
		size = 24,
		weight = 1.9,
		filled = false
	}: { name: IconName; size?: number; weight?: number; filled?: boolean } = $props();
</script>

<svg
	width={size}
	height={size}
	viewBox="0 0 24 24"
	fill={filled ? 'currentColor' : 'none'}
	stroke="currentColor"
	stroke-width={weight}
	stroke-linecap="round"
	stroke-linejoin="round"
	aria-hidden="true"
>
	<path d={PATHS[name]} />
</svg>
