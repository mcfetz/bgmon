import { describe, expect, it } from 'vitest';
import { printIsUnavailable, type PrintEnvironment } from './printSupport';

const IPHONE_UA =
	'Mozilla/5.0 (iPhone; CPU iPhone OS 27_3 like Mac OS X) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/27.3 Mobile/15E148 Safari/604.1';

function env(overrides: Partial<PrintEnvironment> = {}): PrintEnvironment {
	return {
		userAgent: IPHONE_UA,
		platform: 'iPhone',
		maxTouchPoints: 5,
		standalone: undefined,
		displayModeStandalone: false,
		...overrides
	};
}

describe('print support', () => {
	it('blocks printing in the iOS home-screen app (navigator.standalone)', () => {
		expect(printIsUnavailable(env({ standalone: true }))).toBe(true);
	});

	it('blocks printing when only the standalone display mode reports it', () => {
		expect(printIsUnavailable(env({ displayModeStandalone: true }))).toBe(true);
	});

	it('allows printing in iOS Safari', () => {
		expect(printIsUnavailable(env({ standalone: false }))).toBe(false);
	});

	it('allows printing on desktop browsers', () => {
		const desktop = env({
			userAgent:
				'Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/605.1.15 Safari/605.1.15',
			platform: 'MacIntel',
			maxTouchPoints: 0,
			standalone: true,
			displayModeStandalone: true
		});
		expect(printIsUnavailable(desktop)).toBe(false);
	});

	it('treats iPadOS with desktop user agent as iOS', () => {
		const ipad = env({
			userAgent:
				'Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/605.1.15 Safari/605.1.15',
			platform: 'MacIntel',
			maxTouchPoints: 5,
			standalone: true
		});
		expect(printIsUnavailable(ipad)).toBe(true);
	});
});
