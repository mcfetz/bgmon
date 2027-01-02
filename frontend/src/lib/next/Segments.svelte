<script lang="ts" generics="T extends string | number">
	let {
		label,
		options,
		value,
		onselect
	}: {
		label: string;
		options: readonly { value: T; text: string; filled?: boolean }[];
		value: T;
		onselect: (value: T) => void;
	} = $props();

	const index = $derived(options.findIndex((option) => option.value === value));
</script>

<div class="segments" style:--n={options.length} role="group" aria-label={label}>
	<i style:transform="translateX({index * 100}%)"></i>
	{#each options as option (option.value)}
		<button
			type="button"
			aria-pressed={option.value === value}
			class:filled={option.filled}
			onclick={() => onselect(option.value)}
		>
			{option.text}
		</button>
	{/each}
</div>

<style>
	.segments {
		position: relative;
		display: grid;
		grid-template-columns: repeat(var(--n), 1fr);
	}

	i {
		position: absolute;
		top: 5px;
		left: 0;
		width: calc(100% / var(--n));
		height: 34px;
		border-radius: 17px;
		background: var(--press);
		transition: transform 0.5s var(--spring);
	}

	button {
		position: relative;
		height: 44px;
		color: var(--muted);
		font-size: 15px;
		font-weight: 600;
		transition: color 0.25s;
	}

	button[aria-pressed='true'] {
		color: var(--ink);
	}

	.filled::after {
		display: inline-block;
		width: 5px;
		height: 5px;
		margin-left: 5px;
		border-radius: 50%;
		background: currentColor;
		vertical-align: middle;
		content: '';
	}
</style>
