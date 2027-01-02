<script lang="ts">
	import '#lib/next/theme.css';
	import '#lib/next/controls.css';
	import { onMount, untrack } from 'svelte';
	import { afterNavigate, goto } from '$app/navigation';
	import { page } from '$app/state';
	import { accentStyle, THEME_EVENT } from '#lib/next/accent.js';
	import EntrySheet from '#lib/next/EntrySheet.svelte';
	import Icon from '#lib/next/Icon.svelte';
	import { BASE, HOME } from '#lib/next/paths.js';
	import Sheet from '#lib/next/Sheet.svelte';
	import { setShell, Shell } from '#lib/next/shell.svelte.js';
	import { VersionWatch } from '#lib/next/version.svelte.js';

	let { children } = $props();

	const shell = setShell(new Shell());
	const live = shell.live;
	const version = new VersionWatch();

	const path = $derived(page.url.pathname.replace(/\/$/, '') || '/');
	const home = $derived(path === HOME);
	const guest = $derived(path === `${BASE}/login` || path.startsWith(`${BASE}/family/`));
	const big = $derived(path === `${BASE}/gross`);
	const zone = $derived(shell.zone ?? (home || big ? live.zone : 'calm'));
	const critical = $derived(zone === 'crit' || (!guest && live.zone === 'crit'));
	const open = $derived(shell.sheet !== null || shell.entryOpen);

	let accent = $state('');

	function readTheme() {
		const mode = localStorage.getItem('bgmon_color_mode') || 'auto';
		const dark =
			mode === 'dark' || (mode === 'auto' && matchMedia('(prefers-color-scheme: dark)').matches);
		accent = accentStyle(
			localStorage.getItem(dark ? 'bgmon_color_primary_dark' : 'bgmon_color_primary_light')
		);
	}

	onMount(() => {
		const system = matchMedia('(prefers-color-scheme: dark)');
		readTheme();
		window.addEventListener(THEME_EVENT, readTheme);
		system.addEventListener('change', readTheme);
		return () => {
			window.removeEventListener(THEME_EVENT, readTheme);
			system.removeEventListener('change', readTheme);
		};
	});
	$effect(() => {
		if (guest) return;
		return untrack(() => {
			const stopLive = live.start(() =>
				goto(`${BASE}/login?next=${encodeURIComponent(page.url.pathname)}`)
			);
			const stopVersion = version.start();
			return () => {
				stopLive();
				stopVersion();
			};
		});
	});
	afterNavigate(shell.close);

	function onSaved(message: string) {
		shell.close();
		shell.say(message);
		void live.refresh().then(() => shell.saved++);
	}
</script>

{#snippet tab(name: 'drop' | 'history' | 'trends' | 'more', text: string, href: string)}
	{@const on = href === HOME ? home : path.startsWith(href)}
	<a class="tab" class:on {href} aria-current={on ? 'page' : undefined}>
		<Icon {name} filled={on && name === 'drop'} />{text}
	</a>
{/snippet}

<div class="nx" data-zone={zone} class:behind={open} style={critical ? undefined : accent}>
	<div class="screen" inert={open}>
		{#if !home && !big && !guest && live.zone === 'crit' && live.last}
			<a class="crit" href={HOME}>Kritisch tief: {Math.round(live.last.v)} mg/dL</a>
		{/if}
		{#key path}
			<main>{@render children()}</main>
		{/key}
		{#if version.changed && !open && !big && !guest}
			<div class="update" role="status">
				<span>Neue Version</span>
				<button type="button" onclick={() => location.reload()}>Laden</button>
			</div>
		{/if}
		{#if !big && !guest}
			<nav aria-label="Hauptnavigation" bind:clientHeight={shell.tabsHeight}>
				{@render tab('drop', 'Jetzt', HOME)}
				{@render tab('history', 'Verlauf', `${BASE}/verlauf`)}
				<button
					class="plus"
					type="button"
					aria-label="Neuer Eintrag"
					onclick={() => shell.openEntry()}
				>
					<Icon name="plus" size={26} weight={2.4} />
				</button>
				{@render tab('trends', 'Trends', `${BASE}/trends`)}
				{@render tab('more', 'Mehr', `${BASE}/mehr`)}
			</nav>
		{/if}
	</div>

	{#if shell.entryOpen}
		<EntrySheet
			currentBg={live.stale ? null : (live.last?.v ?? null)}
			limits={live.limits}
			clock={live.clock}
			onclose={shell.close}
			onsaved={onSaved}
		/>
	{:else if shell.sheet}
		<Sheet label={shell.sheet.label} onclose={shell.close}>
			{@render shell.sheet.content()}
		</Sheet>
	{/if}

	<div class="toast" class:show={shell.toast} role="status">{shell.toast}</div>
</div>

<style>
	.nx {
		position: fixed;
		inset: 0;
		overflow: hidden;
		background: #000;
		user-select: none;
		-webkit-user-select: none;
	}

	.screen {
		display: flex;
		position: absolute;
		inset: 0;
		flex-direction: column;
		padding-top: env(safe-area-inset-top, 0px);
		overflow: hidden;
		background: var(--paper);
		transition:
			transform 0.5s var(--glide),
			border-radius 0.5s var(--glide),
			filter 0.5s;
	}

	.behind .screen {
		border-radius: 38px;
		filter: brightness(0.72);
		transform: scale(0.94) translateY(6px);
	}

	main {
		display: flex;
		flex: 1;
		flex-direction: column;
		min-height: 0;
		animation: enter 0.4s var(--glide);
	}

	@keyframes enter {
		from {
			opacity: 0;
			transform: translateY(8px);
		}
	}

	.crit {
		display: grid;
		flex: none;
		min-height: 48px;
		place-items: center;
		margin: 6px 16px 0;
		border-radius: 24px;
		background: #c1232a;
		color: #fff;
		font-size: 16px;
		font-weight: 650;
		text-decoration: none;
	}

	.update {
		display: flex;
		flex: none;
		align-items: center;
		justify-content: space-between;
		margin: 0 16px;
		padding-left: 18px;
		border-radius: 22px;
		background: var(--press);
		font-size: 15px;
		font-weight: 550;
	}

	.update button {
		height: 44px;
		padding: 0 18px;
		font-weight: 650;
	}

	nav {
		position: relative;
		display: grid;
		flex: none;
		grid-template-columns: repeat(5, 1fr);
		align-items: center;
		padding: 6px 10px max(env(safe-area-inset-bottom, 0px), 10px);
	}

	.tab {
		display: grid;
		height: 50px;
		gap: 3px;
		place-content: center;
		justify-items: center;
		color: var(--muted);
		font-size: 11px;
		font-weight: 550;
		text-decoration: none;
		transition: transform 0.25s var(--spring);
	}

	.tab.on {
		color: var(--ink);
	}

	.tab:active {
		transform: scale(0.95);
	}

	.plus {
		display: grid;
		width: 56px;
		height: 56px;
		place-items: center;
		justify-self: center;
		border-radius: 50%;
		background: var(--ink);
		color: var(--paper);
		transition: transform 0.35s var(--spring);
	}

	.plus:active {
		transform: scale(0.88);
	}

	.toast {
		position: absolute;
		bottom: calc(92px + env(safe-area-inset-bottom, 0px));
		left: 50%;
		z-index: 8;
		width: max-content;
		max-width: calc(100% - 48px);
		padding: 11px 18px;
		border-radius: 22px;
		background: var(--ink);
		box-shadow: 0 0 0 4px var(--paper);
		color: var(--paper);
		font-size: 14px;
		font-weight: 550;
		opacity: 0;
		pointer-events: none;
		text-align: center;
		transform: translate(-50%, 16px);
		transition: 0.35s var(--glide);
	}

	.toast.show {
		opacity: 1;
		transform: translate(-50%, 0);
	}

	@media (min-width: 700px) {
		.nx {
			right: auto;
			left: 50%;
			width: 480px;
			margin-left: -240px;
		}
	}
</style>
