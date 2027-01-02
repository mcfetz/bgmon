import type { LogEntryReading, PredictionPoint, Thresholds } from '#lib/api/dashboard.js';

export const MINUTE = 60_000;
export const HOUR = 60 * MINUTE;

export type Zone = 'ok' | 'low' | 'high' | 'peak' | 'crit' | 'still';
export type Limits = Pick<Thresholds, 'critical_low' | 'low' | 'high' | 'critical_high'>;
export type Point = readonly [x: number, y: number];

export interface Sample {
	t: number;
	v: number;
}

export interface ForecastSample extends Sample {
	lo: number;
	hi: number;
}

export interface Mark {
	t: number;
	label: string;
}

export function zoneOf(sgv: number, limits: Limits): Exclude<Zone, 'still'> {
	if (sgv <= limits.critical_low) return 'crit';
	if (sgv <= limits.low) return 'low';
	if (sgv >= limits.critical_high) return 'peak';
	if (sgv >= limits.high) return 'high';
	return 'ok';
}

export const ZONE_LABEL: Record<Zone, string> = {
	ok: 'Im Ziel',
	low: 'Unter dem Ziel',
	high: 'Über dem Ziel',
	peak: 'Kritisch hoch',
	crit: 'Kritisch tief',
	still: 'Keine neuen Werte'
};

const TRENDS: Record<string, { text: string; angle: number; double?: boolean }> = {
	DoubleDown: { text: 'sehr schnell fallend', angle: 90, double: true },
	SingleDown: { text: 'schnell fallend', angle: 90 },
	FortyFiveDown: { text: 'fallend', angle: 45 },
	Flat: { text: 'stabil', angle: 0 },
	FortyFiveUp: { text: 'steigend', angle: -45 },
	SingleUp: { text: 'schnell steigend', angle: -90 },
	DoubleUp: { text: 'sehr schnell steigend', angle: -90, double: true }
};

export function trendOf(direction: string | null | undefined) {
	return TRENDS[direction ?? ''] ?? null;
}

export function sampleAt(samples: readonly Sample[], t: number): number | null {
	if (samples.length === 0) return null;
	if (t <= samples[0].t) return samples[0].v;
	const last = samples[samples.length - 1];
	if (t >= last.t) return last.v;
	let lo = 0;
	let hi = samples.length - 1;
	while (hi - lo > 1) {
		const mid = (lo + hi) >> 1;
		if (samples[mid].t <= t) lo = mid;
		else hi = mid;
	}
	const a = samples[lo];
	const b = samples[hi];
	return a.v + ((b.v - a.v) * (t - a.t)) / (b.t - a.t || 1);
}

export function isInGap(samples: readonly Sample[], t: number, maxGap: number): boolean {
	const next = samples.findIndex((s) => s.t >= t);
	return next > 0 && samples[next].t - samples[next - 1].t > maxGap;
}

export function gapLimit(samples: readonly Sample[]): number {
	const steps = samples
		.slice(1)
		.map((s, i) => s.t - samples[i].t)
		.sort((a, b) => a - b);
	return Math.max(15 * MINUTE, (steps[steps.length >> 1] ?? 0) * 3);
}

export function splitGaps(samples: readonly Sample[], maxGap: number): Sample[][] {
	const parts: Sample[][] = [];
	for (const sample of samples) {
		const part = parts[parts.length - 1];
		if (part && sample.t - part[part.length - 1].t <= maxGap) part.push(sample);
		else parts.push([sample]);
	}
	return parts;
}

export function deltaOf(samples: readonly Sample[]): number | null {
	const last = samples[samples.length - 1];
	if (!last) return null;
	const before = samples.filter((s) => {
		const age = last.t - s.t;
		return age >= 3 * MINUTE && age <= 8 * MINUTE;
	});
	if (before.length === 0) return null;
	const nearest = before.reduce((best, s) =>
		Math.abs(last.t - s.t - 5 * MINUTE) < Math.abs(last.t - best.t - 5 * MINUTE) ? s : best
	);
	return Math.round(last.v - nearest.v);
}

export function mergeHistory(day: readonly Sample[], recent: readonly Sample[]): Sample[] {
	if (recent.length === 0) return [...day];
	const from = recent[0].t;
	return [...day.filter((s) => s.t < from), ...recent];
}

export function forecastFrom(
	last: Sample | undefined,
	predictions: readonly PredictionPoint[]
): ForecastSample[] {
	if (!last) return [];
	const ahead = predictions
		.map((p) => ({
			t: new Date(p.timestamp).getTime(),
			v: p.predicted_sgv,
			lo: p.lower_bound ?? p.predicted_sgv,
			hi: p.upper_bound ?? p.predicted_sgv
		}))
		.filter((p) => p.t > last.t)
		.sort((a, b) => a.t - b.t);
	return ahead.length ? [{ ...last, lo: last.v, hi: last.v }, ...ahead] : [];
}

/** Monotone Kurve: schwingt nie ueber echte Messwerte hinaus. */
export function smoothPath(points: readonly Point[]): string {
	const n = points.length;
	if (n === 0) return '';
	const f = (value: number) => value.toFixed(1);
	let d = `M${f(points[0][0])},${f(points[0][1])}`;
	if (n === 1) return d;
	const slopes: number[] = [];
	for (let i = 0; i < n - 1; i++) {
		slopes.push((points[i + 1][1] - points[i][1]) / (points[i + 1][0] - points[i][0] || 1e-6));
	}
	const tangents = points.map((_, i) => {
		if (i === 0) return slopes[0];
		if (i === n - 1) return slopes[n - 2];
		const a = slopes[i - 1];
		const b = slopes[i];
		return a * b <= 0 ? 0 : (2 * a * b) / (a + b);
	});
	for (let i = 0; i < n - 1; i++) {
		const [x0, y0] = points[i];
		const [x1, y1] = points[i + 1];
		const h = (x1 - x0) / 3;
		d += `C${f(x0 + h)},${f(y0 + tangents[i] * h)} ${f(x1 - h)},${f(y1 - tangents[i + 1] * h)} ${f(x1)},${f(y1)}`;
	}
	return d;
}

export function hourTicks(from: number, to: number, stepHours: number): number[] {
	const tick = new Date(from);
	tick.setMinutes(0, 0, 0);
	tick.setHours(Math.floor(tick.getHours() / stepHours) * stepHours);
	const ticks: number[] = [];
	while (tick.getTime() <= to) {
		if (tick.getTime() >= from) ticks.push(tick.getTime());
		tick.setHours(tick.getHours() + stepHours);
	}
	return ticks;
}

export function decimal(value: number): string {
	return String(Math.round(value * 100) / 100).replace('.', ',');
}

export function clockTime(t: number): string {
	return new Date(t).toLocaleTimeString('de-DE', { hour: '2-digit', minute: '2-digit' });
}

export function ageText(ms: number): string {
	const minutes = Math.floor(Math.max(0, ms) / MINUTE);
	if (minutes < 1) return 'gerade eben';
	if (minutes < 60) return `vor ${minutes} min`;
	const hours = Math.floor(minutes / 60);
	return hours < 48 ? `vor ${hours} Std.` : `vor ${Math.floor(hours / 24)} Tagen`;
}

export const ENTRY_NAME: Record<LogEntryReading['entry_type'], string> = {
	carbs: 'Mahlzeit',
	insulin: 'Insulin',
	basal: 'Basal',
	note: 'Notiz',
	alarm: 'Alarm',
	success: 'Erfolg'
};

export function isOwnEntry(log: Pick<LogEntryReading, 'entry_type'>): boolean {
	return log.entry_type !== 'alarm' && log.entry_type !== 'success';
}

export function entryAmount(log: Pick<LogEntryReading, 'entry_type' | 'value' | 'unit'>): string {
	return log.entry_type === 'note' ? '' : `${decimal(log.value)} ${log.unit}`;
}

export function marksFrom(logs: readonly LogEntryReading[]): Mark[] {
	const groups: { t: number; last: number; parts: string[] }[] = [];
	const own = logs
		.filter(isOwnEntry)
		.map((log) => ({ log, t: new Date(log.created_at).getTime() }))
		.sort((a, b) => a.t - b.t);
	for (const { log, t } of own) {
		const label =
			log.entry_type === 'note'
				? 'Notiz'
				: log.entry_type === 'basal'
					? `Basal ${entryAmount(log)}`
					: entryAmount(log);
		const group = groups[groups.length - 1];
		if (group && t - group.last <= 10 * MINUTE) {
			group.parts.push(label);
			group.last = t;
		} else groups.push({ t, last: t, parts: [label] });
	}
	return groups.map(({ t, parts }) => ({ t, label: [...new Set(parts)].join(', ') }));
}
