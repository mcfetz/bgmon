<script lang="ts">
	import { untrack } from 'svelte';
	import { quintOut } from 'svelte/easing';
	import { prefersReducedMotion, Tween } from 'svelte/motion';
	import {
		clockTime,
		gapLimit,
		HOUR,
		hourTicks,
		MINUTE,
		sampleAt,
		smoothPath,
		splitGaps,
		type ForecastSample,
		type Limits,
		type Mark,
		type Point,
		type Sample,
		type Zone
	} from './glucose.js';

	let {
		samples,
		forecast,
		marks,
		limits,
		zone,
		now,
		hours,
		below = 0,
		ahead: aheadMs = HOUR,
		windows = [],
		compare = [],
		marked = null,
		valueText,
		scrub = $bindable(null)
	}: {
		samples: readonly Sample[];
		forecast: readonly ForecastSample[];
		marks: readonly Mark[];
		limits: Limits;
		zone: Zone;
		now: number;
		hours: number;
		below?: number;
		/** Platz rechts von `now`. Fuer feste Zeitfenster 0 setzen. */
		ahead?: number;
		/** Wirkfenster von Insulin als Balken am unteren Rand. */
		windows?: readonly { from: number; to: number }[];
		/** Zweite, gestrichelte Linie, z. B. fruehere Prognosen. */
		compare?: readonly Sample[];
		/** Zeitpunkt, der markiert ist, solange niemand auf der Kurve zieht. */
		marked?: number | null;
		valueText: string;
		scrub?: number | null;
	} = $props();

	const AXIS = 46;
	const LOWEST = 40;
	const STEPS = [0, 15, 30, 45, 60];
	const uid = $props.id();

	let width = $state(0);
	let height = $state(0);

	const opts = { easing: quintOut };
	const time = new Tween(
		untrack(() => now),
		opts
	);
	const end = new Tween(0, opts);
	const span = new Tween(
		untrack(() => hours * HOUR),
		opts
	);
	const top = new Tween(262, opts);
	const ahead = new Tween<number[]>([], opts);
	const aheadOpacity = new Tween(0, opts);
	const ms = (duration: number) => (prefersReducedMotion.current ? 0 : duration);

	let drawn = false;

	$effect(() => {
		void time.set(now, { duration: ms(1000) });
	});

	$effect(() => {
		void span.set(hours * HOUR, { duration: ms(850) });
	});

	$effect(() => {
		const target = samples[samples.length - 1]?.t;
		if (target === undefined) return;
		untrack(() => {
			if (!drawn) void end.set(target - span.current * 0.92, { duration: 0 });
			void end.set(target, { duration: ms(drawn ? 1000 : 1500) });
			drawn = true;
		});
	});

	$effect(() => {
		const from = now - hours * HOUR;
		const values = samples.filter((s) => s.t >= from).map((s) => s.v);
		const peak = Math.max(limits.high + 60, ...values, ...forecast.map((f) => f.hi));
		void top.set(peak + 22, { duration: ms(850) });
	});

	$effect(() => {
		if (forecast.length === 0) {
			void aheadOpacity.set(0, { duration: ms(400) });
			return;
		}
		const start = forecast[0].t;
		const mid = STEPS.map((m) => sampleAt(forecast, start + m * MINUTE) ?? 0);
		const edge = (key: 'lo' | 'hi') => {
			const line = forecast.map((f) => ({ t: f.t, v: f[key] }));
			return STEPS.map((m) => sampleAt(line, start + m * MINUTE) ?? 0);
		};
		const next = [...mid, ...edge('lo'), ...edge('hi')];
		untrack(() => {
			void ahead.set(next, { duration: ms(ahead.current.length ? 1000 : 0) });
			void aheadOpacity.set(1, { duration: ms(1400) });
		});
	});

	const base = $derived(Math.max(60, height - AXIS));
	const full = $derived(height + below);
	const left = $derived(time.current - span.current);
	const x = $derived((t: number) => ((t - left) / (span.current + aheadMs)) * width);
	const y = $derived((v: number) => 8 + ((top.current - v) / (top.current - LOWEST)) * (base - 8));

	const maxGap = $derived(gapLimit(samples));
	const head = $derived<Point>([x(end.current), y(sampleAt(samples, end.current) ?? 100)]);

	const lines = $derived.by(() => {
		const first = samples.findIndex((s) => s.t >= left);
		if (first < 0) return [];
		const visible = samples.slice(Math.max(0, first - 1)).filter((s) => s.t < end.current);
		const parts = splitGaps(visible, maxGap).map((part) =>
			part.map((s): Point => [x(s.t), y(s.v)])
		);
		if (parts.length) parts[parts.length - 1].push(head);
		return parts.map((part) => {
			const d = smoothPath(part);
			return { d, area: `${d}L${part[part.length - 1][0]},${full}L${part[0][0]},${full}Z` };
		});
	});

	const future = $derived.by(() => {
		if (ahead.current.length === 0) return null;
		const n = STEPS.length;
		const row = (offset: number) =>
			STEPS.map((m, i): Point =>
				i === 0 ? head : [x(end.current + m * MINUTE), y(ahead.current[offset + i])]
			);
		const mid = row(0);
		const line = smoothPath(mid);
		const lower = smoothPath(row(n).reverse());
		return {
			line,
			area: `${line}L${mid[n - 1][0]},${full}L${mid[0][0]},${full}Z`,
			band: `${smoothPath(row(2 * n))}L${lower.slice(1)}Z`
		};
	});

	const weekday = (t: number) => new Date(t).toLocaleDateString('de-DE', { weekday: 'short' });

	const compared = $derived(
		splitGaps(
			compare.filter((s) => s.t >= left),
			20 * MINUTE
		).map((part) => smoothPath(part.map((s): Point => [x(s.t), y(s.v)])))
	);

	const ticks = $derived.by(() => {
		const step =
			span.current <= 4 * HOUR
				? 1
				: span.current <= 7 * HOUR
					? 2
					: span.current <= 14 * HOUR
						? 3
						: span.current <= 48 * HOUR
							? 6
							: 24;
		return hourTicks(left, time.current + aheadMs, step)
			.map((t) => ({ t, x: x(t), text: step === 24 ? weekday(t) : clockTime(t) }))
			.filter((tick) => tick.x > 24 && tick.x < width - 24);
	});

	const dots = $derived.by(() => {
		const placed: { t: number; x: number; y: number; tx: number; label: string | null }[] = [];
		let free = Infinity;
		for (const mark of [...marks].reverse()) {
			const px = x(mark.t);
			if (px < 6 || mark.t > end.current + 15 * MINUTE) continue;
			const half = mark.label.length * 3.4;
			const tx = Math.max(half + 10, Math.min(width - half - 10, px));
			const fits = tx + half + 8 < free;
			if (fits) free = tx - half;
			placed.push({
				t: mark.t,
				x: px,
				y: y(sampleAt(samples, mark.t) ?? 100),
				tx,
				label: fits ? mark.label : null
			});
		}
		return placed;
	});

	const at = $derived(scrub ?? marked);
	const pin = $derived.by((): Point | null => {
		if (at === null) return null;
		const last = samples[samples.length - 1];
		const line = last && at > last.t && forecast.length ? forecast : samples;
		return [x(at), y(sampleAt(line, at) ?? 100)];
	});
	const dot = $derived(pin ?? head);

	function scrubTo(t: number) {
		const last = samples[samples.length - 1];
		if (!last) return;
		const max = forecast.length ? forecast[forecast.length - 1].t : last.t;
		scrub = Math.max(now - hours * HOUR, Math.min(max, Math.round(t / MINUTE) * MINUTE));
	}

	function scrubToPointer(event: PointerEvent & { currentTarget: HTMLElement }) {
		const box = event.currentTarget.getBoundingClientRect();
		scrubTo(left + ((event.clientX - box.left) / box.width) * (span.current + aheadMs));
	}

	function onkeydown(event: KeyboardEvent) {
		const step = { ArrowLeft: -5, ArrowRight: 5 }[event.key];
		if (step) {
			event.preventDefault();
			scrubTo((at ?? samples[samples.length - 1]?.t ?? now) + step * MINUTE);
		} else if (event.key === 'Escape') scrub = null;
	}
</script>

<div
	class="chart"
	class:plain={zone === 'crit' || zone === 'still'}
	class:fixed={aheadMs === 0}
	bind:clientWidth={width}
	bind:clientHeight={height}
	role="slider"
	tabindex="0"
	aria-label="Zeitpunkt auf der Kurve"
	aria-valuemin={0}
	aria-valuemax={100}
	aria-valuenow={at === null ? 100 : Math.round(((at - left) / (span.current + aheadMs)) * 100)}
	aria-valuetext={valueText}
	onpointerdown={(event) => {
		event.currentTarget.setPointerCapture(event.pointerId);
		scrubToPointer(event);
	}}
	onpointermove={(event) => {
		if (event.currentTarget.hasPointerCapture(event.pointerId)) scrubToPointer(event);
	}}
	onlostpointercapture={() => (scrub = null)}
	onblur={() => (scrub = null)}
	{onkeydown}
>
	{#if width && samples.length}
		<svg {width} height={full} aria-hidden="true">
			<defs>
				<linearGradient
					id="{uid}-levels"
					gradientUnits="userSpaceOnUse"
					x1="0"
					x2="0"
					y1="0"
					y2={full}
				>
					<stop offset={y(limits.critical_high) / full} stop-color="var(--peak)" />
					<stop offset={y(limits.high + 8) / full} stop-color="var(--high)" />
					<stop offset={y(limits.high - 6) / full} stop-color="var(--ok)" />
					<stop offset={y(limits.low + 8) / full} stop-color="var(--ok)" />
					<stop offset={y(limits.low - 4) / full} stop-color="var(--low)" />
				</linearGradient>
				<linearGradient id="{uid}-ground" x1="0" x2="0" y1="0" y2="1">
					<stop offset="0" stop-color="var(--zone)" stop-opacity=".24" />
					<stop offset="1" stop-color="var(--zone)" stop-opacity=".09" />
				</linearGradient>
			</defs>

			{#each lines as line, index (index)}
				<path d={line.area} fill="url(#{uid}-ground)" />
			{/each}
			{#if future}
				<g opacity={aheadOpacity.current}>
					<path d={future.area} fill="var(--zone)" opacity=".07" />
					<path d={future.band} fill="var(--zone)" opacity=".13" />
				</g>
			{/if}

			{#each [limits.high, limits.low] as limit, index (index)}
				<line class="limit" x1="0" x2={width} y1={y(limit)} y2={y(limit)} />
			{/each}
			{#each ticks as tick (tick.t)}
				<text x={tick.x} y={base + 41} text-anchor="middle">{tick.text}</text>
			{/each}

			{#each windows as w, index (index)}
				<rect
					class="window"
					x={x(w.from)}
					y={base - 2}
					width={Math.max(0, x(w.to) - x(w.from))}
					height="6"
					rx="3"
				/>
			{/each}
			{#each compared as d, index (index)}
				<path class="compare" {d} />
			{/each}
			{#if future}
				<path class="future" d={future.line} opacity={aheadOpacity.current} />
			{/if}
			{#each lines as line, index (index)}
				<path class="line" d={line.d} stroke="url(#{uid}-levels)" />
			{/each}

			{#each [limits.high, limits.low] as limit, index (index)}
				<text class="level" x={width - 12} y={y(limit) - 6} text-anchor="end">{limit}</text>
			{/each}

			{#each dots as mark, index (index)}
				<g class="mark">
					<line x1={mark.x} x2={mark.x} y1={mark.y + 5} y2={base + 6} />
					<circle cx={mark.x} cy={mark.y} r="4" />
					{#if mark.label}
						<text x={mark.tx} y={base + 21} text-anchor="middle">{mark.label}</text>
					{/if}
				</g>
			{/each}

			{#if pin}
				<line class="needle" x1={pin[0]} x2={pin[0]} y1="0" y2={base + 6} />
			{/if}
			{#if pin || aheadMs > 0}
				<circle class="halo" cx={dot[0]} cy={dot[1]} r="15" />
				<circle class="core" cx={dot[0]} cy={dot[1]} r="8" />
			{/if}
		</svg>
	{/if}
</div>

<style>
	.chart {
		position: relative;
		flex: 1;
		min-height: 130px;
		margin-top: 4px;
		cursor: ew-resize;
		outline-offset: -4px;
		touch-action: none;
	}

	svg {
		position: absolute;
		top: 0;
		left: 0;
		overflow: hidden;
		pointer-events: none;
	}

	text {
		fill: var(--muted);
		font-size: 12px;
		font-variant-numeric: tabular-nums;
	}

	.level {
		paint-order: stroke;
		stroke: var(--paper);
		stroke-linejoin: round;
		stroke-width: 4;
	}

	.limit {
		stroke: var(--line);
		stroke-dasharray: 2 5;
		stroke-linecap: round;
	}

	.line,
	.future {
		fill: none;
		stroke-linecap: round;
		stroke-linejoin: round;
		stroke-width: 3.25;
	}

	.future,
	.plain .line {
		stroke: var(--zone);
	}

	.future {
		stroke-dasharray: 0.1 7;
	}

	.window {
		fill: var(--ink);
		opacity: 0.16;
	}

	.compare {
		fill: none;
		stroke: var(--muted);
		stroke-dasharray: 5 5;
		stroke-linecap: round;
		stroke-width: 1.75;
	}

	.mark {
		animation: pop 0.6s var(--spring);
	}

	.mark line {
		stroke: var(--line);
		stroke-width: 1.5;
	}

	.mark circle {
		fill: var(--paper);
		stroke: var(--ink);
		stroke-width: 2;
	}

	.mark text {
		fill: var(--ink);
		font-weight: 600;
	}

	.needle {
		stroke: var(--ink);
		stroke-width: 1.5;
	}

	.halo {
		fill: var(--zone);
		transform-box: fill-box;
		transform-origin: center;
		animation: breathe 3.4s ease-in-out infinite;
	}

	.core {
		fill: var(--zone);
		stroke: var(--paper);
		stroke-width: 3;
	}

	.fixed .halo,
	:global([data-zone='still']) .halo {
		animation: none;
		opacity: 0;
	}

	@keyframes breathe {
		0%,
		100% {
			opacity: 0.26;
			transform: scale(0.75);
		}

		50% {
			opacity: 0.1;
			transform: scale(1.35);
		}
	}

	@keyframes pop {
		from {
			opacity: 0;
			transform: translateY(12px);
		}
	}

	@media (prefers-reduced-motion: reduce) {
		.halo {
			opacity: 0.18;
		}
	}
</style>
