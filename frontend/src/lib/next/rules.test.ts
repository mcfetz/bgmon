import { describe, expect, it } from 'vitest';
import { mealInsulin } from '#lib/logDraft.js';
import type { LogEntry } from '#lib/api/log.js';
import {
	DEFAULT_FILTERS,
	editChanges,
	groupByDay,
	isEditable,
	rangeLabel,
	rangeOf
} from './history.js';
import {
	carbFactorExample,
	passwordProblem,
	thresholdProblem,
	toNumber,
	treatmentProblem
} from './rules.js';
import { shortestStock, stockItems, streakText } from './trends.js';

const NOW = new Date(2027, 0, 2, 16, 30).getTime();
const log = (changes: Partial<LogEntry>): LogEntry => ({
	id: 1,
	entry_type: 'carbs',
	value: 4,
	unit: 'KE',
	notes: null,
	created_at: new Date(2027, 0, 2, 12, 0).toISOString(),
	...changes
});

describe('history', () => {
	it('covers today until now and whole days before', () => {
		const today = rangeOf('day', 0, NOW);
		expect([today.hours, today.end.getTime(), rangeLabel('day', today, NOW)]).toEqual([
			24,
			NOW,
			'Heute'
		]);
		const before = rangeOf('day', 1, NOW);
		expect(before.end.getTime()).toBe(today.start.getTime());
		expect(rangeLabel('day', before, NOW)).toBe('Gestern');
	});

	it('lines weeks up without a gap', () => {
		expect(rangeOf('week', 1, NOW).full.getTime()).toBe(rangeOf('week', 0, NOW).start.getTime());
		expect(rangeLabel('week', rangeOf('week', 0, NOW), NOW)).toBe('27. Dez. bis 2. Jan.');
	});

	it('handles the day clocks change', () => {
		const march = new Date(2027, 2, 28, 20, 0).getTime();
		const range = rangeOf('day', 0, march);
		expect(range.full.getHours()).toBe(0);
		expect(range.start.getDate()).toBe(28);
	});

	it('groups by day and applies filters', () => {
		const yesterday = new Date(2027, 0, 1, 9, 0).toISOString();
		const groups = groupByDay(
			[log({}), log({ id: 2, entry_type: 'alarm' }), log({ id: 3, created_at: yesterday })],
			DEFAULT_FILTERS,
			NOW
		);
		expect(groups.map((g) => [g.label, g.logs.map((l) => l.id)])).toEqual([
			['Heute', [1]],
			['Gestern', [3]]
		]);
	});

	it('protects system notes, alarms and queued entries', () => {
		expect(isEditable(log({}))).toBe(true);
		expect(isEditable(log({ entry_type: 'note', notes: 'Sport' }))).toBe(true);
		expect(isEditable(log({ entry_type: 'note', notes: 'KE-Faktor von 1 auf 2' }))).toBe(false);
		expect(isEditable(log({ entry_type: 'alarm' }))).toBe(false);
		expect(isEditable(log({ sync_state: 'pending' }))).toBe(false);
	});

	it('sends only what changed', () => {
		const same = { value: '4', time: '12:00', notes: '' };
		expect(editChanges(log({}), same, NOW)).toEqual({ changes: {} });
		expect(editChanges(log({}), { ...same, value: '4,5', notes: 'Pasta' }, NOW)).toEqual({
			changes: { value: 4.5, notes: 'Pasta' }
		});
		expect(editChanges(log({}), { ...same, time: '11:45' }, NOW)).toEqual({
			changes: { timestamp: new Date(2027, 0, 2, 11, 45).toISOString() }
		});
	});

	it('rejects impossible edits', () => {
		const form = { value: '4', time: '12:00', notes: '' };
		expect(editChanges(log({}), { ...form, value: '' }, NOW)).toHaveProperty('error');
		expect(editChanges(log({}), { ...form, time: '23:00' }, NOW)).toHaveProperty('error');
		expect(
			editChanges(log({ entry_type: 'insulin' }), { ...form, value: '1,3' }, NOW)
		).toHaveProperty('error');
	});
});

describe('rules', () => {
	const ok = {
		critical_low: 54,
		low: 70,
		high: 180,
		critical_high: 250,
		no_data_after_minutes: 15
	};

	it('reads decimals with comma', () => {
		expect([toNumber('1,5'), toNumber(''), toNumber('x'), toNumber(3)]).toEqual([
			1.5,
			null,
			null,
			3
		]);
	});

	it('keeps alarm limits in order and in range', () => {
		expect(thresholdProblem(ok)).toBe('');
		expect(thresholdProblem({ ...ok, critical_low: 75 })).toContain('Kritisch tief');
		expect(thresholdProblem({ ...ok, low: null })).toContain('Tief');
		expect(thresholdProblem({ ...ok, high: 250 })).toContain('Hoch');
	});

	it('refuses factors that would break dose suggestions', () => {
		const form = { carbFactor: 1, correctionFactor: 50, actionHours: 4 };
		expect(treatmentProblem(form)).toBe('');
		expect(treatmentProblem({ ...form, carbFactor: 0 })).not.toBe('');
		expect(treatmentProblem({ ...form, correctionFactor: null })).not.toBe('');
	});

	it('explains the carb factor exactly as the app calculates it', () => {
		expect(mealInsulin(4, 1.3)).toBe(5);
		expect(carbFactorExample(1.3)).toContain('ergeben 5 Einheiten');
	});

	it('checks password changes only when something was typed', () => {
		expect(passwordProblem('', '', '')).toBe('');
		expect(passwordProblem('', 'geheim1', 'geheim1')).not.toBe('');
		expect(passwordProblem('alt', 'geheim1', 'geheim2')).not.toBe('');
		expect(passwordProblem('alt', 'geheim1', 'geheim1')).toBe('');
	});
});

describe('trends', () => {
	it('reads streaks as quarter hours', () => {
		expect([streakText(3), streakText(50), streakText(null)]).toEqual([
			'45 min',
			'12 Std. 30 min',
			'0 min'
		]);
	});

	it('finds the stock that runs out first', () => {
		const info = {
			configured: true,
			stock_units: 300,
			stock_set_at: '2027-01-01T10:00:00Z',
			consumed_since_set_at: 10,
			effective_stock: 290,
			low_stock_days: 14,
			days_left: 20,
			low_stock: false,
			usage_per_day: 14.5,
			avg_daily_units: 14.5,
			avg_daily_injections: 4,
			active_days: 14,
			lookback_days: 14
		};
		const items = stockItems({
			low_stock_days: 14,
			bolus: info,
			basal: { ...info, days_left: 9, low_stock: true },
			needles: { ...info, configured: false },
			sensors: null
		});
		expect(items.map((i) => i.name)).toEqual(['Schnellinsulin', 'Basalinsulin']);
		expect(shortestStock(items)?.name).toBe('Basalinsulin');
		expect(stockItems(null)).toEqual([]);
	});
});
