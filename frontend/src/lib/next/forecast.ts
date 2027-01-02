import { fetchPrediction } from '#lib/api/dashboard.js';

export interface Horizon {
	minutes: number;
	value: number | null;
	mae: number | null;
}

/** Prognosen fuer 30, 60 und 120 Minuten. Der Zielwert ist jeweils der letzte Punkt des Pfads. */
export function fetchHorizons(): Promise<Horizon[]> {
	return Promise.all(
		[30, 60, 120].map(async (minutes) => {
			const result = await fetchPrediction(minutes).catch(() => null);
			if (result?.status !== 'ready') return { minutes, value: null, mae: null };
			const last = result.points.at(-1);
			return {
				minutes,
				value: last ? Math.round(last.predicted_sgv) : null,
				mae: result.model_mae ?? null
			};
		})
	);
}
