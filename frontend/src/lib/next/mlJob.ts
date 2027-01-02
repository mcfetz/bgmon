import type { MlProgress } from '#lib/mlProgress.js';
import { request } from './request.js';

export type JobKind = 'train' | 'evaluate';

interface JobState extends Partial<MlProgress> {
	status: string;
	error?: string;
}

/** Startet Training oder Auswertung und meldet Fortschritt bis zum Ende. */
export async function runJob<T>(
	kind: JobKind,
	onProgress: (progress: MlProgress) => void,
	signal: AbortSignal
): Promise<{ ok: true; data: T } | { ok: false; error: string }> {
	const started = await request<{ job_id: string }>(`/api/settings/ml/${kind}`, 'POST');
	if (!started.ok) return started;

	while (!signal.aborted) {
		await new Promise((done) => setTimeout(done, 2000));
		if (signal.aborted) break;
		const state = await request<JobState>(`/api/settings/ml/${kind}/${started.data.job_id}`);
		if (!state.ok) return state;
		const {
			status,
			error,
			stage,
			done = 0,
			total = 0,
			elapsed_s = null,
			eta_s = null
		} = state.data;
		if (status === 'completed') return { ok: true, data: state.data as T };
		if (status === 'failed' || status === 'error') {
			return { ok: false, error: error ?? 'Der Lauf ist fehlgeschlagen.' };
		}
		if (stage) onProgress({ stage, done, total, elapsed_s, eta_s });
	}
	return { ok: false, error: '' };
}
