import type { LogEntry, LogEntryType, LogEntryUpdate } from '#lib/api/log.js';
import { decimal, HOUR } from './glucose.js';

export type Span = 'day' | 'week';

export interface Range {
	start: Date;
	/** Ende des Fensters, auch wenn es in der Zukunft liegt. */
	full: Date;
	/** Ende fuer Abfragen: hoechstens jetzt. */
	end: Date;
	hours: number;
}

/** offset 0 = heute bzw. die letzten 7 Tage, 1 = davor, ... */
export function rangeOf(span: Span, offset: number, now: number): Range {
	const days = span === 'day' ? 1 : 7;
	const full = new Date(now);
	full.setHours(0, 0, 0, 0);
	full.setDate(full.getDate() + 1 - offset * days);
	const start = new Date(full);
	start.setDate(start.getDate() - days);
	return {
		start,
		full,
		end: new Date(Math.min(full.getTime(), now)),
		hours: (full.getTime() - start.getTime()) / HOUR
	};
}

const DAY: Intl.DateTimeFormatOptions = { weekday: 'long', day: 'numeric', month: 'long' };
const SHORT: Intl.DateTimeFormatOptions = { day: 'numeric', month: 'short' };

export function dayLabel(date: Date, now: number): string {
	const today = new Date(now);
	const yesterday = new Date(now);
	yesterday.setDate(yesterday.getDate() - 1);
	if (date.toDateString() === today.toDateString()) return 'Heute';
	if (date.toDateString() === yesterday.toDateString()) return 'Gestern';
	return date.toLocaleDateString('de-DE', DAY);
}

export function rangeLabel(span: Span, range: Range, now: number): string {
	if (span === 'day') return dayLabel(range.start, now);
	const last = new Date(range.full);
	last.setDate(last.getDate() - 1);
	return `${range.start.toLocaleDateString('de-DE', SHORT)} bis ${last.toLocaleDateString('de-DE', SHORT)}`;
}

export type Filters = Record<LogEntryType, boolean>;

export const DEFAULT_FILTERS: Filters = {
	carbs: true,
	insulin: true,
	basal: true,
	note: true,
	success: true,
	alarm: false
};

export const FILTER_LABEL: Record<LogEntryType, string> = {
	carbs: 'Mahlzeiten',
	insulin: 'Insulin',
	basal: 'Basal',
	note: 'Notizen',
	success: 'Erfolge',
	alarm: 'Alarme'
};

export interface DayGroup {
	label: string;
	logs: LogEntry[];
}

/** Erwartet absteigend sortierte Eintraege. */
export function groupByDay(logs: readonly LogEntry[], filters: Filters, now: number): DayGroup[] {
	const groups: DayGroup[] = [];
	for (const log of logs) {
		if (!filters[log.entry_type]) continue;
		const label = dayLabel(new Date(log.created_at), now);
		const group = groups[groups.length - 1];
		if (group?.label === label) group.logs.push(log);
		else groups.push({ label, logs: [log] });
	}
	return groups;
}

const AUTO_NOTES = [
	'SmartAlert:',
	'Kompressionstiefwert',
	'Basalrate von',
	'Basalrate auf',
	'KE-Faktor von',
	'KE-Faktor auf',
	'🤖 ML-Training',
	'Badge freigeschaltet',
	'Neuer Rekord-Streak',
	'Testanruf'
];

export function isPending(log: LogEntry): boolean {
	return log.sync_state !== undefined;
}

export function isEditable(log: LogEntry): boolean {
	if (isPending(log) || log.entry_type === 'alarm' || log.entry_type === 'success') return false;
	return log.entry_type !== 'note' || !AUTO_NOTES.some((p) => (log.notes ?? '').startsWith(p));
}

export function timeInput(iso: string): string {
	const date = new Date(iso);
	return `${String(date.getHours()).padStart(2, '0')}:${String(date.getMinutes()).padStart(2, '0')}`;
}

export interface EditForm {
	value: string;
	time: string;
	notes: string;
}

/** Liefert nur geaenderte Felder oder einen Fehlertext. */
export function editChanges(
	log: LogEntry,
	form: EditForm,
	now: number
): { changes: LogEntryUpdate } | { error: string } {
	const changes: LogEntryUpdate = {};

	if (log.entry_type !== 'note') {
		const value = form.value.trim() === '' ? NaN : Number(form.value.trim().replace(',', '.'));
		if (!Number.isFinite(value) || value <= 0)
			return { error: 'Bitte eine Menge über 0 eingeben.' };
		if (log.entry_type !== 'carbs' && !Number.isInteger(value * 2)) {
			return { error: 'Insulin geht nur in 0,5er-Schritten.' };
		}
		if (value !== log.value && form.value.trim() !== decimal(log.value)) changes.value = value;
	}

	const notes = form.notes.trim();
	if (log.entry_type === 'note' && notes === '')
		return { error: 'Die Notiz darf nicht leer sein.' };
	if (notes !== (log.notes ?? '')) changes.notes = notes || null;

	if (form.time && form.time !== timeInput(log.created_at)) {
		const [hours, minutes] = form.time.split(':').map(Number);
		const moved = new Date(log.created_at);
		moved.setHours(hours, minutes, 0, 0);
		if (moved.getTime() > now) return { error: 'Der Zeitpunkt liegt in der Zukunft.' };
		changes.timestamp = moved.toISOString();
	}
	return { changes };
}

export function insulinWindows(
	logs: readonly LogEntry[],
	actionHours: number
): { from: number; to: number }[] {
	return logs
		.filter((log) => log.entry_type === 'insulin' && log.value > 0)
		.map((log) => {
			const from = new Date(log.created_at).getTime();
			return { from, to: from + actionHours * HOUR };
		});
}
