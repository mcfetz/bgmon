import type { PendingLogEntryType, PendingLogInput } from '#lib/stores/pendingLogs.js';

export const TARGET_BG = 100;

export interface DraftValue {
	value: number | '';
	correctionValue: number | '';
	notes: string;
}

export type LogDraft = Record<string, DraftValue>;

const DRAFT_UNITS: Record<PendingLogEntryType, string> = {
	carbs: 'KE',
	insulin: 'U',
	basal: 'U',
	note: ''
};

const DRAFT_TYPES: readonly PendingLogEntryType[] = ['carbs', 'insulin', 'basal', 'note'];

function hasCorrection(draft: DraftValue): boolean {
	return draft.correctionValue !== '' && Number(draft.correctionValue) > 0;
}

export function draftHasValue(type: string, draft: DraftValue): boolean {
	if (type === 'note') return draft.notes.trim() !== '';
	if (type === 'insulin' && hasCorrection(draft)) return true;
	return draft.value !== '' && draft.value !== 0;
}

export function buildLogEntries(
	draft: LogDraft,
	timestamp: string,
	currentBg: number | null
): Omit<PendingLogInput, 'group_id' | 'sequence'>[] {
	const entries: Omit<PendingLogInput, 'group_id' | 'sequence'>[] = [];

	for (const type of DRAFT_TYPES) {
		const data = draft[type];
		if (!data || !draftHasValue(type, data)) continue;
		if (type === 'insulin' && Number(data.value) === 0) continue;
		entries.push({
			entry_type: type,
			value: type === 'note' ? 0 : Number(data.value),
			unit: DRAFT_UNITS[type],
			notes: data.notes || null,
			created_at: timestamp
		});
	}

	const insulin = draft.insulin;
	if (insulin && hasCorrection(insulin)) {
		entries.push({
			entry_type: 'insulin',
			value: Number(insulin.correctionValue),
			unit: DRAFT_UNITS.insulin,
			notes: currentBg !== null ? `Korrektur: BG ${currentBg} → Ziel ${TARGET_BG}` : 'Korrektur',
			created_at: timestamp
		});
	}

	return entries;
}

export function emptyDraft(): LogDraft {
	const blank = (): DraftValue => ({ value: '', correctionValue: '', notes: '' });
	return { carbs: blank(), insulin: blank(), basal: blank(), note: blank() };
}

export function withoutSaved(
	draft: LogDraft,
	entries: readonly { entry_type: string }[],
	saved: number
): LogDraft {
	const correctionIndex = hasCorrection(draft.insulin) ? entries.length - 1 : -1;
	const next = structuredClone(draft);
	entries.slice(0, saved).forEach((entry, index) => {
		if (index === correctionIndex) {
			next.insulin.correctionValue = '';
			return;
		}
		next[entry.entry_type].value = '';
		next[entry.entry_type].notes = '';
	});
	return next;
}

export function mealInsulin(ke: number | '', carbFactor: number | null): number | null {
	if (ke === '' || ke <= 0 || carbFactor === null) return null;
	return Math.round(ke * carbFactor * 2) / 2;
}

export function correctionInsulin(
	currentBg: number | null,
	correctionFactor: number,
	mealSuggestion: number | null,
	mealDose: number | ''
): number | null {
	if (currentBg === null || correctionFactor <= 0 || currentBg <= TARGET_BG) return null;
	const correction = Math.round(((currentBg - TARGET_BG) / correctionFactor) * 2) / 2;
	const total = (mealSuggestion ?? 0) + correction;
	return Math.max(0, Math.round((total - (mealDose === '' ? 0 : mealDose)) * 2) / 2);
}
