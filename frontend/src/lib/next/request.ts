import { apiFetch } from '#lib/auth.js';

export type Result<T> = { ok: true; data: T } | { ok: false; error: string; status: number };

const MESSAGES: Record<string, string> = {
	'current password incorrect': 'Das aktuelle Passwort stimmt nicht.',
	'new password must be at least 6 characters': 'Das neue Passwort braucht mindestens 6 Zeichen.',
	'invalid email format': 'Das ist keine gültige E-Mail-Adresse.',
	'email already in use': 'Diese E-Mail-Adresse ist schon vergeben.',
	'from_number required': 'Bitte eine anrufende Nummer wählen.',
	'from_number and phone_number must differ':
		'Anrufende und angerufene Nummer müssen sich unterscheiden.',
	'no phone_number configured': 'Bitte zuerst eine Telefonnummer speichern.',
	'Twilio not configured on server': 'Anrufe sind auf diesem Server nicht eingerichtet.',
	'basal already logged today': 'Für diesen Tag ist schon Basal eingetragen.',
	'system notes cannot be edited': 'Automatische Notizen lassen sich nicht ändern.',
	'training already in progress': 'Es läuft bereits ein Training.',
	'evaluation already in progress': 'Es läuft bereits eine Auswertung.',
	'name required': 'Bitte einen Namen eingeben.',
	forbidden: 'Dafür fehlt dir die Berechtigung.'
};

export async function request<T = unknown>(
	path: string,
	method: 'GET' | 'POST' | 'PUT' | 'PATCH' | 'DELETE' = 'GET',
	body?: unknown
): Promise<Result<T>> {
	try {
		const res = await apiFetch(path, {
			method,
			...(body !== undefined && {
				headers: { 'Content-Type': 'application/json' },
				body: JSON.stringify(body)
			})
		});
		const data = await res.json().catch(() => null);
		if (res.ok) return { ok: true, data: data as T };
		const raw = typeof data?.error === 'string' ? data.error : '';
		return {
			ok: false,
			status: res.status,
			error: MESSAGES[raw] ?? (raw || `Das hat nicht geklappt (Fehler ${res.status}).`)
		};
	} catch {
		return { ok: false, status: 0, error: 'Keine Verbindung zum Server.' };
	}
}
