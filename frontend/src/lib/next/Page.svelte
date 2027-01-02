<script lang="ts">
	import type { Snippet } from 'svelte';
	import Icon from './Icon.svelte';

	let {
		title,
		back,
		action,
		top,
		children
	}: {
		title: string;
		back?: string;
		action?: Snippet;
		/** Bleibt beim Scrollen stehen. */
		top?: Snippet;
		children: Snippet;
	} = $props();
</script>

<svelte:head><title>{title}, bgmon</title></svelte:head>

<header>
	{#if back}
		<a href={back} aria-label="Zurück"><Icon name="back" weight={2.2} /></a>
	{/if}
	<h1>{title}</h1>
	{@render action?.()}
</header>
{#if top}<div class="top">{@render top()}</div>{/if}
<div class="scroll">{@render children()}</div>

<style>
	header {
		display: flex;
		flex: none;
		align-items: center;
		min-height: 60px;
		gap: 6px;
		padding: 8px 24px 4px;
	}

	h1 {
		flex: 1;
		min-width: 0;
		color: var(--ink);
		font-size: 28px;
		letter-spacing: -0.015em;
	}

	a {
		display: grid;
		width: 44px;
		height: 44px;
		place-items: center;
		margin-left: -14px;
	}

	.top {
		flex: none;
		padding: 0 24px;
		border-bottom: 1px solid var(--line);
	}

	.scroll {
		flex: 1;
		min-height: 0;
		padding: 8px 24px 32px;
		overflow: hidden auto;
		overscroll-behavior: contain;
		-webkit-overflow-scrolling: touch;
	}
</style>
