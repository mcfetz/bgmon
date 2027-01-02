/** Haelt den Bildschirm an. Der Browser gibt die Sperre beim Verlassen der App frei. */
export class WakeLock {
	active = $state(false);
	#lock: WakeLockSentinel | null = null;

	get supported(): boolean {
		return 'wakeLock' in navigator;
	}

	async set(on: boolean): Promise<void> {
		this.active = on;
		if (!on) {
			await this.#lock?.release();
			this.#lock = null;
			return;
		}
		try {
			const lock = await navigator.wakeLock.request('screen');
			if (this.active) this.#lock = lock;
			else await lock.release();
		} catch {
			this.active = false;
		}
	}

	/** In onMount aufrufen: holt die Sperre nach der Rueckkehr in die App zurueck. */
	watch(): () => void {
		const renew = () => {
			if (this.active && document.visibilityState === 'visible') void this.set(true);
		};
		document.addEventListener('visibilitychange', renew);
		return () => {
			document.removeEventListener('visibilitychange', renew);
			void this.set(false);
		};
	}
}
