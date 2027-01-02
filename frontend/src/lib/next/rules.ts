import { decimal } from './glucose.js';

/** Zahl aus einem Eingabefeld, Komma erlaubt. Leer oder ungueltig ergibt null. */
export function toNumber(text: string | number | null | undefined): number | null {
	const raw = String(text ?? '')
		.trim()
		.replace(',', '.');
	if (raw === '') return null;
	const value = Number(raw);
	return Number.isFinite(value) ? value : null;
}

export interface ThresholdForm {
	critical_low: number | null;
	low: number | null;
	high: number | null;
	critical_high: number | null;
	no_data_after_minutes: number | null;
}

const LIMITS: [key: keyof ThresholdForm, name: string, min: number, max: number][] = [
	['critical_low', 'Kritisch tief', 30, 100],
	['low', 'Tief', 50, 120],
	['high', 'Hoch', 140, 250],
	['critical_high', 'Kritisch hoch', 180, 350],
	['no_data_after_minutes', 'Keine neuen Werte', 1, 600]
];

export function thresholdProblem(form: ThresholdForm): string {
	for (const [key, name, min, max] of LIMITS) {
		const value = form[key];
		if (value === null || value < min || value > max) {
			return `${name}: bitte ${min} bis ${max} eingeben.`;
		}
		if (!Number.isInteger(value)) return `${name}: bitte eine ganze Zahl eingeben.`;
	}
	if (form.critical_low! >= form.low!) return 'Kritisch tief muss unter Tief liegen.';
	if (form.high! >= form.critical_high!) return 'Hoch muss unter Kritisch hoch liegen.';
	return '';
}

export interface TreatmentForm {
	carbFactor: number | null;
	correctionFactor: number | null;
	actionHours: number | null;
}

/** Diese Werte steuern die Insulin-Vorschlaege. Unplausibles wird nicht gespeichert. */
export function treatmentProblem(form: TreatmentForm): string {
	const { carbFactor, correctionFactor, actionHours } = form;
	if (carbFactor === null || carbFactor < 0.1 || carbFactor > 10) {
		return 'KE-Faktor: bitte 0,1 bis 10 eingeben.';
	}
	if (correctionFactor === null || correctionFactor < 5 || correctionFactor > 400) {
		return 'Korrekturfaktor: bitte 5 bis 400 eingeben.';
	}
	if (actionHours === null || actionHours < 1 || actionHours > 12) {
		return 'Wirkdauer: bitte 1 bis 12 Stunden eingeben.';
	}
	return '';
}

/** 1 KE = 10 g. Der Faktor ist Einheiten je KE, nicht je Gramm. */
export function carbFactorExample(factor: number | null): string {
	if (factor === null || factor <= 0) return 'Einheiten Insulin je KE (10 g Kohlenhydrate).';
	return `Einheiten Insulin je KE. Beispiel: 4 KE (40 g) ergeben ${decimal(Math.round(4 * factor * 2) / 2)} Einheiten.`;
}

export function correctionExample(factor: number | null): string {
	if (factor === null || factor <= 0) return 'So viele mg/dL senkt eine Einheit Insulin.';
	return `So viele mg/dL senkt eine Einheit. Beispiel: 2 Einheiten senken um ${decimal(2 * factor)} mg/dL.`;
}

export function stockProblem(
	values: Record<string, number | null>,
	wholeNumbers: readonly string[]
): string {
	for (const [name, value] of Object.entries(values)) {
		if (value === null) continue;
		if (value < 0) return `${name}: bitte keine negative Zahl.`;
		if (wholeNumbers.includes(name) && !Number.isInteger(value)) {
			return `${name}: bitte eine ganze Zahl eingeben.`;
		}
	}
	return '';
}

export function passwordProblem(current: string, next: string, repeat: string): string {
	if (!next && !repeat && !current) return '';
	if (!current) return 'Bitte das aktuelle Passwort eingeben.';
	if (next.length < 6) return 'Das neue Passwort braucht mindestens 6 Zeichen.';
	if (next !== repeat) return 'Die neuen Passwörter stimmen nicht überein.';
	return '';
}
