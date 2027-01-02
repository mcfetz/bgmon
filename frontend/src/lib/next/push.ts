import { request, type Result } from './request.js';

/** Push braucht HTTPS und auf dem iPhone die installierte App. */
export function pushSupported(): boolean {
	return 'serviceWorker' in navigator && 'PushManager' in window;
}

function toBytes(base64Url: string): ArrayBuffer {
	const padding = '='.repeat((4 - (base64Url.length % 4)) % 4);
	const raw = atob((base64Url + padding).replace(/-/g, '+').replace(/_/g, '/'));
	return Uint8Array.from(raw, (char) => char.charCodeAt(0)).buffer;
}

function toBase64(buffer: ArrayBuffer | null): string {
	return buffer ? btoa(String.fromCharCode(...new Uint8Array(buffer))) : '';
}

async function registration(): Promise<ServiceWorkerRegistration> {
	return Promise.race([
		navigator.serviceWorker.ready,
		new Promise<never>((_, reject) =>
			setTimeout(() => reject(new Error('service worker not ready')), 4000)
		)
	]);
}

export async function pushActive(): Promise<boolean> {
	try {
		return (await (await registration()).pushManager.getSubscription()) !== null;
	} catch {
		return false;
	}
}

/** Muss direkt aus einem Tipp aufgerufen werden, sonst fragt iOS nicht nach der Erlaubnis. */
export async function enablePush(publicKey: string): Promise<Result<unknown>> {
	try {
		const subscription = await (
			await registration()
		).pushManager.subscribe({ userVisibleOnly: true, applicationServerKey: toBytes(publicKey) });
		const result = await request('/api/alarms/subscribe', 'POST', {
			endpoint: subscription.endpoint,
			p256dh: toBase64(subscription.getKey('p256dh')),
			auth: toBase64(subscription.getKey('auth'))
		});
		if (!result.ok) await subscription.unsubscribe();
		return result;
	} catch {
		return { ok: false, status: 0, error: 'Push wurde nicht erlaubt oder ist blockiert.' };
	}
}

export async function disablePush(): Promise<Result<unknown>> {
	try {
		const subscription = await (await registration()).pushManager.getSubscription();
		if (!subscription) return { ok: true, data: null };
		const { endpoint } = subscription;
		await subscription.unsubscribe();
		return await request('/api/alarms/unsubscribe', 'POST', { endpoint });
	} catch {
		return { ok: false, status: 0, error: 'Push ließ sich nicht ausschalten.' };
	}
}
