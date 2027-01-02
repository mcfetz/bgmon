import { createLog } from '#lib/api/log.js';
import {
	createPendingLogInputs,
	queuePendingLogEntries,
	type PendingLogInput
} from '#lib/stores/pendingLogs.js';

export interface SaveResult {
	saved: number;
	queued: number;
	error?: string;
}

const SAVE_ERRORS: Record<string, string> = {
	'basal already logged today': 'Basal ist heute schon eingetragen',
	'invalid value': 'Der Wert ist ungültig',
	'invalid notes': 'Die Notiz ist zu lang'
};

export async function saveLogEntries(
	entries: readonly Omit<PendingLogInput, 'group_id' | 'sequence'>[]
): Promise<SaveResult> {
	const queue = (from: number) =>
		queuePendingLogEntries(createPendingLogInputs(entries.slice(from))).length;

	if (!navigator.onLine) return { saved: 0, queued: queue(0) };

	for (let index = 0; index < entries.length; index += 1) {
		const entry = entries[index];
		try {
			const result = await createLog(
				entry.entry_type,
				entry.value,
				entry.unit,
				entry.notes ?? undefined,
				entry.created_at
			);
			if (!result.entry) {
				const error = result.error ?? 'Speichern fehlgeschlagen';
				return { saved: index, queued: 0, error: SAVE_ERRORS[error] ?? error };
			}
		} catch {
			return { saved: index, queued: queue(index) };
		}
	}

	return { saved: entries.length, queued: 0 };
}
