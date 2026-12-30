/**
 * Ziel nach dem Login: nur relative, gleiche Herkunft-Pfade erlauben (`/report?start=...`),
 * damit ein manipulierter `next`-Parameter kein Open Redirect wird.
 */
export function safeLoginTarget(value: string | null | undefined): string {
	if (typeof value !== 'string') return '/';
	const target = value.trim();
	if (!target.startsWith('/') || target.startsWith('//') || target.startsWith('/\\')) return '/';
	return target;
}
