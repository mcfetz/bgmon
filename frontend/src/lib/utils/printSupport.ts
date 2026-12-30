/**
 * iOS liefert `window.print()` nur in Safari aus. Als Home-Screen-App (display-mode
 * standalone) ist der Aufruf ein No-Op: der Klick passiert, aber es oeffnet sich kein
 * Druckdialog. Diese Helfer erkennen das, damit die Berichtsseite einen Hinweis zeigen
 * kann statt eines toten Buttons.
 */
export interface PrintEnvironment {
	userAgent: string;
	platform: string;
	maxTouchPoints: number;
	standalone: boolean | undefined;
	displayModeStandalone: boolean;
}

export function readPrintEnvironment(
	win: Pick<Window, 'matchMedia'> | undefined = typeof window === 'undefined' ? undefined : window,
	nav: Pick<Navigator, 'userAgent' | 'platform' | 'maxTouchPoints'> & {
		standalone?: boolean;
	} = typeof navigator === 'undefined'
		? { userAgent: '', platform: '', maxTouchPoints: 0 }
		: navigator
): PrintEnvironment {
	return {
		userAgent: nav.userAgent,
		platform: nav.platform,
		maxTouchPoints: nav.maxTouchPoints ?? 0,
		standalone: nav.standalone,
		displayModeStandalone: win?.matchMedia?.('(display-mode: standalone)').matches === true
	};
}

export function isIosDevice(env: PrintEnvironment): boolean {
	return (
		/iPad|iPhone|iPod/.test(env.userAgent) ||
		(env.platform === 'MacIntel' && env.maxTouchPoints > 1)
	);
}

/** True, wenn der Klick auf "Drucken" auf iOS wirkungslos bliebe (Home-Screen-App). */
export function printIsUnavailable(env: PrintEnvironment): boolean {
	if (!isIosDevice(env)) return false;
	return env.standalone === true || env.displayModeStandalone;
}
