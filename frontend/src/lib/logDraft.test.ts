import { describe, expect, it } from 'vitest';
import { buildLogEntries, draftHasValue, type DraftValue, type LogDraft } from './logDraft.js';

const AT = '2027-01-02T14:21:00.000Z';
const empty = (): DraftValue => ({ value: '', correctionValue: '', notes: '' });

function draft(changes: Record<string, Partial<DraftValue>>): LogDraft {
	const base: LogDraft = { carbs: empty(), insulin: empty(), basal: empty(), note: empty() };
	for (const [type, change] of Object.entries(changes)) {
		base[type] = { ...base[type], ...change };
	}
	return base;
}

describe('buildLogEntries', () => {
	it('keeps the correction dose alongside entries from other tabs', () => {
		const entries = buildLogEntries(
			draft({ carbs: { value: 4 }, insulin: { value: 5, correctionValue: 1.5 } }),
			AT,
			214
		);

		expect(entries.map((e) => [e.entry_type, e.value, e.notes])).toEqual([
			['carbs', 4, null],
			['insulin', 5, null],
			['insulin', 1.5, 'Korrektur: BG 214 → Ziel 100']
		]);
	});

	it('saves a correction on its own without a zero insulin entry', () => {
		const entries = buildLogEntries(draft({ insulin: { correctionValue: 2 } }), AT, null);

		expect(entries).toEqual([
			{ entry_type: 'insulin', value: 2, unit: 'U', notes: 'Korrektur', created_at: AT }
		]);
	});

	it('writes notes with value 0 and no unit', () => {
		expect(buildLogEntries(draft({ note: { notes: 'Sport' } }), AT, 120)).toEqual([
			{ entry_type: 'note', value: 0, unit: '', notes: 'Sport', created_at: AT }
		]);
	});

	it('returns nothing for an empty draft', () => {
		expect(buildLogEntries(draft({}), AT, 120)).toEqual([]);
	});
});

describe('draftHasValue', () => {
	it('counts a correction only for insulin', () => {
		expect(draftHasValue('insulin', { ...empty(), correctionValue: 1 })).toBe(true);
		expect(draftHasValue('basal', { ...empty(), correctionValue: 1 })).toBe(false);
	});
});
