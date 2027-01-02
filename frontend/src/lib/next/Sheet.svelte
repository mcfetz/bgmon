<script lang="ts">
	import type { Snippet } from 'svelte';
	import { cubicIn, quintOut } from 'svelte/easing';
	import { prefersReducedMotion } from 'svelte/motion';

	let { label, onclose, children }: { label: string; onclose: () => void; children: Snippet } =
		$props();

	let drag = $state(0);
	let keyboard = $state(0);
	let start: { y: number; at: number } | null = $state(null);

	function rise(_node: Element, _params: undefined, { direction }: { direction: string }) {
		const from = drag;
		return {
			duration: prefersReducedMotion.current ? 0 : direction === 'in' ? 520 : 260,
			easing: direction === 'in' ? quintOut : cubicIn,
			css: (_t: number, u: number) => `transform: translateY(calc(${u * 100}% + ${from}px))`
		};
	}

	function focusOnMount(node: HTMLElement) {
		const before = document.activeElement;
		node.focus({ preventScroll: true });

		const viewport = window.visualViewport;
		const fit = () => {
			if (viewport) keyboard = Math.max(0, innerHeight - viewport.height - viewport.offsetTop);
		};
		viewport?.addEventListener('resize', fit);
		viewport?.addEventListener('scroll', fit);
		return () => {
			viewport?.removeEventListener('resize', fit);
			viewport?.removeEventListener('scroll', fit);
			if (before instanceof HTMLElement) {
				requestAnimationFrame(() => before.focus({ preventScroll: true }));
			}
		};
	}

	function release(event: PointerEvent) {
		if (!start) return;
		const fast = drag / Math.max(1, event.timeStamp - start.at) > 0.6;
		start = null;
		if (event.type === 'pointerup' && (drag > 110 || (drag > 24 && fast))) onclose();
		else drag = 0;
	}
</script>

<svelte:window onkeydown={(event) => event.key === 'Escape' && onclose()} />

<button class="scrim" type="button" tabindex="-1" aria-label="Schließen" onclick={onclose}></button>
<div
	class="sheet"
	class:dragging={start}
	style:transform="translateY({drag}px)"
	style:bottom="{keyboard - 40}px"
	role="dialog"
	aria-modal="true"
	aria-label={label}
	tabindex="-1"
	{@attach focusOnMount}
	transition:rise|global
>
	<div
		class="grab"
		aria-hidden="true"
		onpointerdown={(event) => {
			event.currentTarget.setPointerCapture(event.pointerId);
			start = { y: event.clientY, at: event.timeStamp };
		}}
		onpointermove={(event) => {
			if (start) drag = Math.max(0, event.clientY - start.y);
		}}
		onpointerup={release}
		onpointercancel={release}
	></div>
	{@render children()}
</div>

<style>
	.scrim {
		position: absolute;
		inset: 0;
		z-index: 5;
		border-radius: 0;
		cursor: default;
	}

	.sheet {
		--foot: calc(56px + max(env(safe-area-inset-bottom, 0px), 16px));

		position: absolute;
		right: 0;
		left: 0;
		z-index: 6;
		max-height: calc(100% - env(safe-area-inset-top, 0px));
		padding: 0 24px var(--foot);
		overflow-y: auto;
		overscroll-behavior: contain;
		border-radius: 34px 34px 0 0;
		background: var(--paper);
		transition:
			transform 0.45s var(--spring),
			bottom 0.25s var(--glide);
	}

	.sheet:focus {
		outline: none;
	}

	.sheet.dragging {
		transition: none;
	}

	.grab {
		display: grid;
		height: 34px;
		margin: 0 -24px;
		place-items: center;
		cursor: grab;
		touch-action: none;
	}

	.grab::after {
		width: 38px;
		height: 5px;
		border-radius: 3px;
		background: var(--line);
		content: '';
	}
</style>
