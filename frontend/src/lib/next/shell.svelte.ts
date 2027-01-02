import { createContext, type Snippet } from 'svelte';
import type { Zone } from './glucose.js';
import { Live } from './live.svelte.js';

/** Gemeinsamer Zustand der Huelle: Live-Daten, offenes Blatt, Meldung. */
export class Shell {
	readonly live = new Live();
	sheet = $state.raw<{ label: string; content: Snippet } | null>(null);
	entryOpen = $state(false);
	saved = $state(0);
	toast = $state('');
	tabsHeight = $state(0);
	/** Seiten ohne Live-Daten setzen ihre Farbe selbst. */
	zone = $state<Zone | null>(null);
	#timer: ReturnType<typeof setTimeout> | undefined;

	open(label: string, content: Snippet): void {
		this.entryOpen = false;
		this.sheet = { label, content };
	}

	openEntry(): void {
		this.sheet = null;
		this.entryOpen = true;
	}

	close = (): void => {
		this.sheet = null;
		this.entryOpen = false;
	};

	say(message: string): void {
		this.toast = message;
		clearTimeout(this.#timer);
		this.#timer = setTimeout(() => (this.toast = ''), 2400);
	}
}

export const [getShell, setShell] = createContext<Shell>();
