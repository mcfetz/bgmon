<script lang="ts">
	import '#lib/next/theme.css';
	import { onMount } from 'svelte';
	import { slide } from 'svelte/transition';
	import { prefersReducedMotion } from 'svelte/motion';
	import { goto } from '$app/navigation';
	import { resolve } from '$app/paths';
	import { pendingLogEntries, sortLogsByCreatedAtDesc } from '#lib/stores/pendingLogs.js';
	import Curve from '#lib/next/Curve.svelte';
	import Digits from '#lib/next/Digits.svelte';
	import EntrySheet from '#lib/next/EntrySheet.svelte';
	import Icon from '#lib/next/Icon.svelte';
	import Segments from '#lib/next/Segments.svelte';
	import Sheet from '#lib/next/Sheet.svelte';
	import {
		ageText,
		clockTime,
		entryAmount,
		ENTRY_NAME,
		gapLimit,
		isInGap,
		isOwnEntry,
		marksFrom,
		MINUTE,
		sampleAt,
		trendOf,
		ZONE_LABEL,
		zoneOf
	} from '#lib/next/glucose.js';
	import { Live } from '#lib/next/live.svelte.js';

	const live = new Live();

	const RANGES = [3, 6, 12, 24].map((value) => ({ value, text: `${value} Std.` }));

	let hours = $state(6);
	let scrub = $state<number | null>(null);
	let sheet = $state<'entry' | 'snooze' | 'profile' | 'alerts' | 'soon' | null>(null);
	let belowHeight = $state(0);
	let tabsHeight = $state(0);
	let toast = $state('');
	let toastTimer: ReturnType<typeof setTimeout> | undefined;

	const logs = $derived(sortLogsByCreatedAtDesc([...live.logs, ...$pendingLogEntries]));
	const marks = $derived(marksFrom(logs));
	const recent = $derived(logs.filter(isOwnEntry).slice(0, 2));
	const trend = $derived(live.stale ? null : trendOf(live.current?.direction));

	const inFuture = $derived(scrub !== null && live.last !== undefined && scrub > live.last.t);
	const value = $derived.by(() => {
		if (scrub === null) return live.last?.v ?? null;
		if (inFuture) return sampleAt(live.forecast, scrub);
		if (isInGap(live.samples, scrub, gapLimit(live.samples))) return null;
		return sampleAt(live.samples, scrub);
	});

	const delta = $derived.by(() => {
		if (live.delta === null || live.stale) return '';
		return `${live.delta > 0 ? '+' : live.delta < 0 ? '−' : '±'}${Math.abs(live.delta)}`;
	});
	const age = $derived(live.last ? ageText(live.clock - live.last.t) : '');

	const headline = $derived.by((): [string, string] => {
		if (!live.loaded) return ['Lädt …', ''];
		if (scrub !== null) {
			if (value === null) return ['Keine Werte', 'Lücke in den Sensordaten'];
			if (inFuture) {
				return ['Prognose', `In ${Math.round((scrub - live.clock) / MINUTE)} min, Schätzung`];
			}
			return ['Gemessen', ZONE_LABEL[zoneOf(Math.round(value), live.limits)]];
		}
		if (live.stale) {
			return [ZONE_LABEL.still, live.offline ? 'Keine Verbindung zum Server' : 'Prognose pausiert'];
		}
		const state = trend ? `${ZONE_LABEL[live.zone]}, ${trend.text}` : ZONE_LABEL[live.zone];
		if (live.offline) return [state, 'Gerade keine Verbindung'];
		if (live.forecast.length === 0 || !live.last) return [state, ''];
		const soon = sampleAt(live.forecast, live.last.t + 30 * MINUTE);
		return [state, `In 30 min etwa ${Math.round(soon ?? live.last.v)}`];
	});

	const spoken = $derived(
		live.last
			? `${Math.round(live.last.v)} Milligramm pro Deziliter, ${headline[0]}${live.stale ? ', veraltet' : ''}`
			: 'Kein Messwert'
	);
	const bell = $derived(
		live.snoozeUntil !== null
			? `Stumm bis ${clockTime(live.snoozeUntil)}`
			: live.zone === 'crit'
				? '15 min stumm'
				: ''
	);

	onMount(() => live.start(() => goto(`${resolve('/login')}?next=${resolve('/next')}`)));

	function say(message: string) {
		toast = message;
		clearTimeout(toastTimer);
		toastTimer = setTimeout(() => (toast = ''), 2000);
	}

	async function snooze(minutes: number) {
		sheet = null;
		const ok = await live.snooze(minutes);
		say(ok ? `Alarme ${minutes} min stumm` : 'Stummschalten hat nicht geklappt');
	}

	async function endSnooze() {
		sheet = null;
		say((await live.endSnooze()) ? 'Alarme wieder aktiv' : 'Das hat nicht geklappt');
	}

	async function selectProfile(id: number) {
		sheet = null;
		if (!(await live.selectProfile(id))) say('Profilwechsel hat nicht geklappt');
	}

	function onBell() {
		if (live.zone === 'crit' && live.snoozeUntil === null) void snooze(15);
		else sheet = 'snooze';
	}

	function onSaved(message: string) {
		sheet = null;
		say(message);
		void live.refresh();
	}

	const close = () => (sheet = null);
	const motion = () => ({ duration: prefersReducedMotion.current ? 0 : 320 });
</script>

<svelte:head><title>bgmon</title></svelte:head>

<div class="nx" data-zone={live.zone} class:behind={sheet}>
	<main class="screen" inert={sheet !== null}>
		<header>
			<button
				class="chip"
				type="button"
				disabled={live.profiles.length === 0}
				onclick={() => (sheet = 'profile')}
			>
				{live.profile?.name ?? 'Profil'}
				<Icon name="chevron" size={15} weight={2.2} />
			</button>
			<button
				class="chip bell"
				type="button"
				aria-label={bell || 'Alarme stummschalten'}
				onclick={onBell}
			>
				{bell}
				<Icon name="bell" size={21} />
			</button>
		</header>

		<section class="hero" class:scrubbing={scrub !== null}>
			<div class="reading">
				<Digits {value} quick={scrub !== null} />
				{#if trend}
					<svg
						class="arrow"
						viewBox="0 0 46 46"
						style:transform="rotate({trend.angle}deg)"
						aria-hidden="true"
					>
						<path
							d={trend.double
								? 'M5 14h30M5 32h30M26 6l8 8-8 8M26 24l8 8-8 8'
								: 'M6 23h33M26 10l13 13-13 13'}
						/>
					</svg>
				{/if}
			</div>
			<p class="sr" aria-live="polite">{spoken}</p>
			<div class="meta">
				<span>mg/dL</span>
				{#if scrub !== null}
					<span>{clockTime(scrub)} Uhr</span>
				{:else}
					{#if delta}<b>{delta}</b>{/if}
					<span>{age}</span>
				{/if}
			</div>
			{#key scrub === null ? headline[0] : ''}
				<p class="say">{headline[0]}<span>{headline[1]}</span></p>
			{/key}
			{#if live.alerts.length}
				<button
					class="alert"
					type="button"
					transition:slide={motion()}
					onclick={() => (sheet = 'alerts')}
				>
					{live.alerts[0].title}{live.alerts.length > 1
						? ` und ${live.alerts.length - 1} mehr`
						: ''}
				</button>
			{/if}
		</section>

		<Curve
			samples={live.samples}
			forecast={live.forecast}
			{marks}
			limits={live.limits}
			zone={live.zone}
			now={live.clock}
			{hours}
			below={belowHeight + tabsHeight}
			valueText={scrub === null
				? spoken
				: `${clockTime(scrub)} Uhr, ${value === null ? 'kein Wert' : Math.round(value)}`}
			bind:scrub
		/>

		<section class="below" bind:clientHeight={belowHeight}>
			<Segments label="Zeitraum" options={RANGES} value={hours} onselect={(h) => (hours = h)} />
			<ul>
				{#each recent as log (log.local_id ?? log.id)}
					<li in:slide={motion()}>
						<time datetime={log.created_at}>{clockTime(new Date(log.created_at).getTime())}</time>
						<span>{log.notes || ENTRY_NAME[log.entry_type]}</span>
						<b>{log.sync_state ? 'wartet' : entryAmount(log)}</b>
					</li>
				{:else}
					<li><span class="empty">{live.loaded ? 'Heute noch kein Eintrag' : ''}</span></li>
				{/each}
			</ul>
		</section>

		<nav aria-label="Hauptnavigation" bind:clientHeight={tabsHeight}>
			<button class="tab on" type="button" aria-current="page">
				<Icon name="drop" filled />Jetzt
			</button>
			<button class="tab" type="button" onclick={() => (sheet = 'soon')}>
				<Icon name="history" />Verlauf
			</button>
			<button
				class="plus"
				type="button"
				aria-label="Neuer Eintrag"
				onclick={() => (sheet = 'entry')}
			>
				<Icon name="plus" size={26} weight={2.4} />
			</button>
			<button class="tab" type="button" onclick={() => (sheet = 'soon')}>
				<Icon name="trends" />Trends
			</button>
			<button class="tab" type="button" onclick={() => (sheet = 'soon')}>
				<Icon name="more" />Mehr
			</button>
		</nav>
	</main>

	{#if sheet === 'entry'}
		<EntrySheet
			currentBg={live.stale ? null : (live.last?.v ?? null)}
			limits={live.limits}
			clock={live.clock}
			onclose={close}
			onsaved={onSaved}
		/>
	{:else if sheet === 'snooze'}
		<Sheet label="Alarme stummschalten" onclose={close}>
			<h2>{live.snoozeUntil === null ? 'Alarme stummschalten' : bell}</h2>
			{#each [15, 30, 60] as minutes (minutes)}
				<button class="option" type="button" onclick={() => snooze(minutes)}>
					{minutes} Minuten
				</button>
			{/each}
			{#if live.snoozeUntil !== null}
				<button class="option" type="button" onclick={endSnooze}>Alarme wieder einschalten</button>
			{/if}
		</Sheet>
	{:else if sheet === 'profile'}
		<Sheet label="Profil wählen" onclose={close}>
			<h2>Profil</h2>
			{#each live.profiles as profile (profile.id)}
				<button
					class="option"
					type="button"
					aria-pressed={profile.id === live.profileId}
					onclick={() => selectProfile(profile.id)}
				>
					<span>{profile.icon} {profile.name}</span>
					{#if profile.id === live.profileId}<Icon name="check" weight={2.4} />{/if}
				</button>
			{/each}
		</Sheet>
	{:else if sheet === 'alerts'}
		<Sheet label="Hinweise" onclose={close}>
			<h2>{live.alerts.length === 1 ? 'Hinweis' : 'Hinweise'}</h2>
			{#each live.alerts as alert (alert.id)}
				<article>
					<h3>{alert.title}</h3>
					<p>{alert.recommendation}</p>
				</article>
			{/each}
		</Sheet>
	{:else if sheet === 'soon'}
		<Sheet label="Noch in Arbeit" onclose={close}>
			<h2>Noch in Arbeit</h2>
			<p class="text">Verlauf, Trends und Mehr folgen im nächsten Schritt.</p>
			<a class="option" href={resolve('/')}>Bisherige Ansicht öffnen</a>
			<a class="option" href={resolve('/report')}>AGP-Bericht öffnen</a>
		</Sheet>
	{/if}

	<div class="toast" class:show={toast} role="status">{toast}</div>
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

	header {
		display: flex;
		flex: none;
		align-items: center;
		justify-content: space-between;
		padding: 8px 12px 0;
	}

	.chip {
		display: flex;
		align-items: center;
		height: 44px;
		gap: 7px;
		padding: 0 12px;
		border-radius: 22px;
		font-size: 15px;
		font-weight: 550;
		transition:
			background 0.2s,
			transform 0.25s var(--spring);
	}

	.chip:active,
	.tab:active {
		transform: scale(0.95);
	}

	[data-zone='crit'] .bell {
		padding: 0 16px;
		background: #fff;
		color: #a81a20;
	}

	.hero {
		flex: none;
		padding: 6px 24px 0;
	}

	.reading {
		display: flex;
		align-items: center;
		gap: 16px;
	}

	.arrow {
		width: 46px;
		height: 46px;
		fill: none;
		stroke: var(--zone);
		stroke-linecap: round;
		stroke-linejoin: round;
		stroke-width: 4.5;
		transition:
			transform 0.8s var(--spring),
			opacity 0.25s;
	}

	.scrubbing .arrow {
		opacity: 0;
	}

	[data-zone='still'] .reading {
		opacity: 0.5;
	}

	.meta {
		display: flex;
		min-height: 20px;
		gap: 14px;
		margin-top: 2px;
		color: var(--muted);
		font-size: 15px;
		font-variant-numeric: tabular-nums;
	}

	.meta b {
		color: var(--ink);
		font-weight: 600;
	}

	.say {
		min-height: 52px;
		margin-top: 12px;
		font-size: 20px;
		font-weight: 600;
		letter-spacing: -0.01em;
		animation: swap 0.45s var(--glide);
	}

	.scrubbing .say {
		animation: none;
	}

	.say span {
		display: block;
		color: var(--muted);
		font-weight: 450;
	}

	@keyframes swap {
		from {
			opacity: 0;
			transform: translateY(6px);
		}
	}

	.alert {
		display: block;
		max-width: 100%;
		height: 36px;
		margin-top: 8px;
		padding: 0 14px;
		overflow: hidden;
		background: var(--press);
		font-size: 14px;
		font-weight: 600;
		text-overflow: ellipsis;
		white-space: nowrap;
	}

	.below {
		position: relative;
		flex: none;
		padding: 2px 24px 0;
	}

	.below :global(.segments) {
		margin: 0 -10px 6px;
	}

	ul {
		height: 90px;
		padding: 0;
		overflow: hidden;
		list-style: none;
	}

	li {
		display: flex;
		align-items: center;
		height: 45px;
		gap: 12px;
		border-top: 1px solid var(--line);
		font-size: 15px;
		font-variant-numeric: tabular-nums;
	}

	li time {
		width: 46px;
		color: var(--muted);
	}

	li span {
		flex: 1;
		min-width: 0;
		overflow: hidden;
		text-overflow: ellipsis;
		white-space: nowrap;
	}

	li b {
		font-weight: 600;
	}

	.empty {
		color: var(--muted);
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
		transition: transform 0.25s var(--spring);
	}

	.tab.on {
		color: var(--ink);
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

	h2 {
		padding: 4px 0 14px;
		color: var(--ink);
		font-size: 22px;
	}

	h3 {
		color: var(--ink);
		font-size: 17px;
	}

	.option {
		display: flex;
		align-items: center;
		justify-content: space-between;
		width: 100%;
		height: 54px;
		border-top: 1px solid var(--line);
		border-radius: 0;
		color: var(--ink);
		font-size: 17px;
		font-weight: 550;
		text-decoration: none;
	}

	article {
		padding: 14px 0;
		border-top: 1px solid var(--line);
	}

	article p,
	.text {
		margin-top: 4px;
		color: var(--muted);
		font-size: 16px;
		line-height: 1.45;
	}

	.text {
		margin: 0 0 16px;
	}

	.toast {
		position: absolute;
		bottom: calc(92px + env(safe-area-inset-bottom, 0px));
		left: 50%;
		z-index: 8;
		padding: 11px 18px;
		border-radius: 22px;
		background: var(--ink);
		color: var(--paper);
		font-size: 14px;
		font-weight: 550;
		opacity: 0;
		pointer-events: none;
		transform: translate(-50%, 16px);
		transition: 0.35s var(--glide);
		white-space: nowrap;
	}

	.toast.show {
		opacity: 1;
		transform: translate(-50%, 0);
	}

	.sr {
		position: absolute;
		width: 1px;
		height: 1px;
		overflow: hidden;
		clip-path: inset(50%);
	}

	@media (max-height: 700px) {
		ul {
			height: 45px;
		}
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
