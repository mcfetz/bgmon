import { describe, expect, it } from 'vitest';
import type { LogEntryReading } from '#lib/api/dashboard.js';
import {
	ageText,
	deltaOf,
	forecastFrom,
	gapLimit,
	hourTicks,
	isInGap,
	marksFrom,
	mergeHistory,
	MINUTE,
	sampleAt,
	smoothPath,
	splitGaps,
	zoneOf,
	type Sample
} from './glucose.js';

const limits = { critical_low: 54, low: 70, high: 180, critical_high: 250 };
const at = (minutes: number, v: number): Sample => ({ t: minutes * MINUTE, v });

describe('zoneOf', () => {
	it('matches the boundaries of the classic dashboard', () => {
		expect([54, 55, 70, 71, 179, 180, 249, 250].map((v) => zoneOf(v, limits))).toEqual([
			'crit',
			'low',
			'low',
			'ok',
			'ok',
			'high',
			'high',
			'peak'
		]);
	});

	it('uses personal limits', () => {
		expect(zoneOf(160, { ...limits, high: 150 })).toBe('high');
	});
});

describe('samples', () => {
	it('interpolates between readings and clamps outside', () => {
		const samples = [at(0, 100), at(10, 120)];
		expect(sampleAt(samples, 5 * MINUTE)).toBe(110);
		expect(sampleAt(samples, 99 * MINUTE)).toBe(120);
		expect(sampleAt([], 0)).toBeNull();
	});

	it('does not bridge sensor gaps', () => {
		const samples = [at(0, 100), at(5, 101), at(10, 102), at(60, 140), at(65, 141)];
		const gap = gapLimit(samples);
		expect(splitGaps(samples, gap).map((part) => part.length)).toEqual([3, 2]);
		expect(isInGap(samples, 30 * MINUTE, gap)).toBe(true);
		expect(isInGap(samples, 7 * MINUTE, gap)).toBe(false);
	});

	it('takes the delta over about five minutes', () => {
		expect(deltaOf([at(0, 100), at(5, 110), at(9, 118), at(10, 120)])).toBe(10);
		expect(deltaOf([at(0, 100), at(30, 120)])).toBeNull();
	});

	it('prefers the dense recent readings over the day overview', () => {
		const merged = mergeHistory([at(0, 1), at(5, 2), at(10, 3)], [at(5, 20), at(6, 21)]);
		expect(merged.map((s) => s.v)).toEqual([1, 20, 21]);
	});
});

describe('forecastFrom', () => {
	it('starts at the last reading and ignores points in the past', () => {
		const point = (minutes: number, sgv: number) => ({
			timestamp: new Date(minutes * MINUTE).toISOString(),
			predicted_sgv: sgv,
			lower_bound: sgv - 10,
			upper_bound: null
		});
		expect(forecastFrom(at(10, 120), [point(40, 140), point(5, 90)])).toEqual([
			{ t: 10 * MINUTE, v: 120, lo: 120, hi: 120 },
			{ t: 40 * MINUTE, v: 140, lo: 130, hi: 140 }
		]);
		expect(forecastFrom(at(10, 120), [])).toEqual([]);
	});
});

describe('smoothPath', () => {
	it('never overshoots a peak', () => {
		const d = smoothPath([
			[0, 100],
			[10, 20],
			[20, 100]
		]);
		const ys = [...d.matchAll(/,(-?[\d.]+)/g)].map((m) => Number(m[1]));
		expect(Math.min(...ys)).toBe(20);
	});

	it('handles empty and single points', () => {
		expect(smoothPath([])).toBe('');
		expect(smoothPath([[1, 2]])).toBe('M1.0,2.0');
	});
});

describe('labels', () => {
	const log = (
		minutes: number,
		entry_type: LogEntryReading['entry_type'],
		value: number,
		unit = 'U'
	) => ({
		id: minutes,
		entry_type,
		value,
		unit,
		notes: null,
		created_at: new Date(minutes * MINUTE).toISOString()
	});

	it('groups a meal with its insulin and skips alarms', () => {
		expect(
			marksFrom([
				log(5, 'insulin', 5),
				log(0, 'carbs', 4.5, 'KE'),
				log(6, 'alarm', 60),
				log(90, 'basal', 12)
			])
		).toEqual([
			{ t: 0, label: '4,5 KE, 5 U' },
			{ t: 90 * MINUTE, label: 'Basal 12 U' }
		]);
	});

	it('places ticks on full hours', () => {
		const from = new Date(2027, 0, 2, 9, 20).getTime();
		const to = new Date(2027, 0, 2, 15, 0).getTime();
		expect(hourTicks(from, to, 2).map((t) => new Date(t).getHours())).toEqual([10, 12, 14]);
	});

	it('words the age of a reading', () => {
		expect([20_000, 3 * MINUTE, 130 * MINUTE].map(ageText)).toEqual([
			'gerade eben',
			'vor 3 min',
			'vor 2 Std.'
		]);
	});
});
