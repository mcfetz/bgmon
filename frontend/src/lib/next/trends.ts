import type { StatsData } from '#lib/api/dashboard.js';
import type { DashboardStatTile } from '#lib/dashboardTiles.js';
import { decimal } from './glucose.js';

export const TILE_LABEL: Record<DashboardStatTile, string> = {
	tir: 'Zeit im Zielbereich',
	gmi: 'GMI',
	'min-mean-max': 'Tiefster, mittlerer, höchster Wert',
	prediction: 'Prognose',
	'daily-score': 'Tagesscore',
	streak: 'Serie',
	badges: 'Abzeichen',
	readings: 'Messwerte',
	'insulin-stock': 'Vorrat'
};

/** Reihenfolge auf der Seite Trends. */
export const TILE_ORDER = Object.keys(TILE_LABEL) as DashboardStatTile[];

/** Das Backend zaehlt Serien in Viertelstunden, auch wenn das Feld *_hours heisst. */
export function streakText(quarters: number | null | undefined): string {
	const minutes = (quarters ?? 0) * 15;
	const hours = Math.floor(minutes / 60);
	return hours ? `${hours} Std. ${minutes % 60} min` : `${minutes} min`;
}

export function dateTimeText(iso: string | null | undefined): string {
	const date = new Date(iso ?? NaN);
	if (Number.isNaN(date.getTime())) return 'noch keine';
	return date.toLocaleString('de-DE', {
		day: 'numeric',
		month: 'short',
		hour: '2-digit',
		minute: '2-digit'
	});
}

export function accuracyText(mae: number | null): string {
	if (mae === null) return '';
	const level = mae < 15 ? 'gut' : mae < 30 ? 'mittel' : mae < 50 ? 'eingeschränkt' : 'ungenau';
	return `Genauigkeit ${level}, im Schnitt ${Math.round(mae)} mg/dL daneben`;
}

export interface StockItem {
	name: string;
	days: number | null;
	low: boolean;
	rows: [label: string, value: string][];
}

/** Vereinheitlicht die vier Vorratsarten. Nicht hinterlegte Vorraete fehlen in der Liste. */
export function stockItems(stock: StatsData['insulin_stock']): StockItem[] {
	if (!stock) return [];
	const date = (iso: string | null) =>
		iso ? new Date(iso).toLocaleDateString('de-DE', { day: 'numeric', month: 'short' }) : '';
	const amount = (value: number | null, unit: string) =>
		value === null ? 'unbekannt' : `${decimal(value)} ${unit}`;
	const build = (
		name: string,
		unit: string,
		info:
			| {
					configured: boolean;
					days_left: number | null;
					low_stock: boolean;
					low_stock_days: number;
					effective_stock: number | null;
					stock_units: number | null;
					stock_set_at: string | null;
					usage_per_day: number;
			  }
			| null
			| undefined,
		usage: string
	): StockItem[] =>
		info?.configured
			? [
					{
						name,
						days: info.days_left,
						low: info.low_stock,
						rows: [
							['Noch da', amount(info.effective_stock, unit)],
							['Gezählt', `${amount(info.stock_units, unit)}, ${date(info.stock_set_at)}`],
							['Verbrauch', usage],
							['Warnung', `unter ${info.low_stock_days} Tagen`]
						]
					}
				]
			: [];
	const perDay = (value: number, unit: string) => `etwa ${decimal(value)} ${unit} am Tag`;
	return [
		...build('Schnellinsulin', 'U', stock.bolus, perDay(stock.bolus?.usage_per_day ?? 0, 'U')),
		...build('Basalinsulin', 'U', stock.basal, perDay(stock.basal?.usage_per_day ?? 0, 'U')),
		...build(
			'Spritzenköpfe',
			'Stück',
			stock.needles,
			perDay(stock.needles?.avg_daily_injections ?? 0, 'Stück')
		),
		...build(
			'Sensoren',
			'Stück',
			stock.sensors,
			`etwa ${stock.sensors?.lifetime_days ?? 14} Tage je Sensor`
		)
	];
}

/** Der Vorrat, der zuerst ausgeht. */
export function shortestStock(items: readonly StockItem[]): StockItem | null {
	return items.reduce<StockItem | null>(
		(min, item) => (item.days !== null && (min?.days ?? Infinity) > item.days ? item : min),
		null
	);
}

export interface Tip {
	text: string;
	points: string;
}

export function scoreTips(score: StatsData['daily_score']): Tip[] {
	if (!score) return [];
	const earned = new Map(score.breakdown.map((b) => [b.label, b.count ?? 0]));
	const tips: Tip[] = [];
	if ((earned.get('Einträge erfasst') ?? 0) < 5) {
		tips.push({ text: 'Mahlzeiten und Insulin eintragen', points: '+2 je Eintrag' });
	}
	if (!earned.has('Alle 3 Typen')) tips.push({ text: 'Auch Basal eintragen', points: '+10' });
	if (!earned.has('Pünktlich (< 15 Min)')) {
		tips.push({ text: 'Insulin binnen 15 min nach dem Essen eintragen', points: '+3 je Treffer' });
	}
	if (!earned.has('TIR ≥ 90%')) {
		tips.push(
			earned.has('TIR ≥ 80%')
				? { text: '90 % im Zielbereich schaffen', points: '+10' }
				: { text: '80 % im Zielbereich schaffen', points: '+15' }
		);
	}
	if (!earned.has('Neuer Rekord!'))
		tips.push({ text: 'Eigene Rekordserie brechen', points: '+20' });
	return tips;
}
