import { apiFetch } from '#lib/auth.js';
import {
	fetchCurrent,
	fetchHistoryRange,
	fetchLogsRange,
	fetchPrediction,
	fetchSmartAlerts,
	fetchThresholds,
	type GlucoseReading,
	type LogEntryReading,
	type PredictionPoint,
	type SmartAlert
} from '#lib/api/dashboard.js';
import { ensurePendingLogEntriesLoaded, flushPendingLogEntries } from '#lib/stores/pendingLogs.js';
import {
	deltaOf,
	forecastFrom,
	HOUR,
	mergeHistory,
	MINUTE,
	zoneOf,
	type Limits,
	type Sample,
	type Zone
} from './glucose.js';

export interface Profile {
	id: number;
	name: string;
	icon: string;
}

interface SnoozeResponse {
	active: boolean;
	snooze_until: string | null;
}

const REFRESH_MS = 30_000;
const DAY_REFRESH_MS = 10 * MINUTE;
const DENSE_MS = 5.9 * HOUR;

function toSamples(readings: readonly GlucoseReading[]): Sample[] {
	return readings
		.flatMap((r) =>
			r.sgv !== null && r.timestamp ? [{ t: new Date(r.timestamp).getTime(), v: r.sgv }] : []
		)
		.sort((a, b) => a.t - b.t);
}

export class Live {
	clock = $state(Date.now());
	loaded = $state(false);
	offline = $state(false);
	current = $state.raw<GlucoseReading | null>(null);
	logs = $state.raw<LogEntryReading[]>([]);
	alerts = $state.raw<SmartAlert[]>([]);
	profiles = $state.raw<Profile[]>([]);
	profileId = $state<number | null>(null);
	limits = $state.raw<Limits>({ critical_low: 54, low: 70, high: 180, critical_high: 250 });

	#day = $state.raw<Sample[]>([]);
	#recent = $state.raw<Sample[]>([]);
	#predictions = $state.raw<PredictionPoint[]>([]);
	#snoozeUntil = $state<number | null>(null);
	#noDataAfter = $state(15);
	#dayLoadedAt = 0;
	#refreshing: Promise<void> | null = null;

	samples = $derived.by(() => {
		const merged = mergeHistory(this.#day, this.#recent);
		const [now] = this.current ? toSamples([this.current]) : [];
		const last = merged[merged.length - 1];
		return now && (!last || now.t > last.t) ? [...merged, now] : merged;
	});
	last = $derived<Sample | undefined>(this.samples[this.samples.length - 1]);
	stale = $derived(
		this.loaded && (!this.last || this.clock - this.last.t > this.#noDataAfter * MINUTE)
	);
	zone = $derived<Zone>(this.stale || !this.last ? 'still' : zoneOf(this.last.v, this.limits));
	delta = $derived(deltaOf(this.samples));
	forecast = $derived(this.stale ? [] : forecastFrom(this.last, this.#predictions));
	snoozeUntil = $derived(
		this.#snoozeUntil !== null && this.#snoozeUntil > this.clock ? this.#snoozeUntil : null
	);
	profile = $derived(this.profiles.find((p) => p.id === this.profileId) ?? null);

	start(onUnauthorized: () => void): () => void {
		ensurePendingLogEntriesLoaded();
		apiFetch('/api/auth/me')
			.then((res) => {
				if (res.status === 401) onUnauthorized();
			})
			.catch(() => {});
		void this.refresh();
		void this.#loadProfiles().catch(() => {});

		const wake = () => {
			if (document.visibilityState !== 'visible') return;
			this.clock = Date.now();
			void this.refresh();
		};
		const tick = setInterval(() => (this.clock = Date.now()), 5000);
		const poll = setInterval(wake, REFRESH_MS);
		document.addEventListener('visibilitychange', wake);
		window.addEventListener('online', wake);
		return () => {
			clearInterval(tick);
			clearInterval(poll);
			document.removeEventListener('visibilitychange', wake);
			window.removeEventListener('online', wake);
		};
	}

	/** Nach geaenderten Einstellungen: laedt auch Grenzwerte und Profile neu. */
	reload(): void {
		this.#dayLoadedAt = 0;
		void this.refresh();
		void this.#loadProfiles().catch(() => {});
	}

	refresh(): Promise<void> {
		this.#refreshing ??= this.#load().finally(() => (this.#refreshing = null));
		return this.#refreshing;
	}

	async #load(): Promise<void> {
		const now = Date.now();
		const iso = (t: number) => new Date(t).toISOString();
		const loadDay = now - this.#dayLoadedAt > DAY_REFRESH_MS;
		try {
			await flushPendingLogEntries();
			const [current, recent, day, limits, logs] = await Promise.all([
				fetchCurrent(),
				fetchHistoryRange(iso(now - DENSE_MS), iso(now)),
				loadDay ? fetchHistoryRange(iso(now - 24 * HOUR), iso(now)) : null,
				loadDay ? fetchThresholds() : null,
				fetchLogsRange(iso(now - 24 * HOUR), iso(now))
			]);
			if (limits) {
				this.limits = limits;
				this.#noDataAfter = limits.no_data_after_minutes ?? 15;
			}
			if (day?.length) {
				this.#day = toSamples(day);
				this.#dayLoadedAt = now;
			}
			if (recent.length) this.#recent = toSamples(recent);
			if (current) this.current = current;
			this.logs = logs;
			this.offline = false;
			this.loaded = true;
			this.clock = Date.now();
		} catch {
			this.offline = true;
			this.loaded = true;
			return;
		}

		const [predictions, alerts, snooze] = await Promise.allSettled([
			Promise.all([fetchPrediction(30), fetchPrediction(60)]),
			fetchSmartAlerts(),
			apiFetch('/api/notifications/snooze').then((res) => (res.ok ? res.json() : null))
		]);
		if (predictions.status === 'fulfilled') {
			this.#predictions = predictions.value.flatMap((p) =>
				p?.status === 'ready' ? p.points.slice(-1) : []
			);
		}
		if (alerts.status === 'fulfilled') this.alerts = alerts.value;
		if (snooze.status === 'fulfilled' && snooze.value) this.#applySnooze(snooze.value);
	}

	async #loadProfiles(): Promise<void> {
		const [profiles, active] = await Promise.all([
			apiFetch('/api/notifications/profiles'),
			apiFetch('/api/notifications/active')
		]);
		if (profiles.ok) this.profiles = await profiles.json();
		if (active.ok) this.profileId = (await active.json()).profile_id;
	}

	#applySnooze(snooze: SnoozeResponse): void {
		this.#snoozeUntil =
			snooze.active && snooze.snooze_until ? new Date(snooze.snooze_until).getTime() : null;
		this.clock = Date.now();
	}

	async #send(path: string, method: string, body?: unknown): Promise<Response | null> {
		try {
			const res = await apiFetch(path, {
				method,
				headers: { 'Content-Type': 'application/json' },
				body: body === undefined ? undefined : JSON.stringify(body)
			});
			return res.ok ? res : null;
		} catch {
			return null;
		}
	}

	async snooze(minutes: number): Promise<boolean> {
		const res = await this.#send('/api/notifications/snooze', 'POST', { minutes });
		if (res) this.#applySnooze(await res.json());
		return res !== null;
	}

	async endSnooze(): Promise<boolean> {
		const res = await this.#send('/api/notifications/snooze', 'DELETE');
		if (res) this.#snoozeUntil = null;
		return res !== null;
	}

	async selectProfile(id: number): Promise<boolean> {
		const res = await this.#send('/api/notifications/active', 'PUT', { profile_id: id });
		if (res) this.profileId = id;
		return res !== null;
	}
}
