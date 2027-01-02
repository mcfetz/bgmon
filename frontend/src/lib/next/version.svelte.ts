import { request } from './request.js';

const CHECK_MS = 5 * 60_000;

/** Merkt sich die Version beim Start und meldet, wenn der Server eine andere ausliefert. */
export class VersionWatch {
	changed = $state(false);
	#first: string | null = null;

	start(): () => void {
		const check = async () => {
			if (document.visibilityState !== 'visible') return;
			const result = await request<{ version?: string }>('/api/version');
			if (!result.ok || !result.data?.version) return;
			this.#first ??= result.data.version;
			this.changed = result.data.version !== this.#first;
		};
		void check();
		const poll = setInterval(check, CHECK_MS);
		document.addEventListener('visibilitychange', check);
		return () => {
			clearInterval(poll);
			document.removeEventListener('visibilitychange', check);
		};
	}
}
