import { describe, expect, it } from 'vitest';
import { accentStyle } from './accent.js';

describe('accentStyle', () => {
	it('nimmt dunkle Schrift auf hellem Akzent', () => {
		expect(accentStyle('#ffff00')).toBe('--accent:#ffff00;--accent-ink:#101614');
	});

	it('nimmt weiße Schrift auf dunklem Akzent', () => {
		expect(accentStyle('#1b3a8f')).toBe('--accent:#1b3a8f;--accent-ink:#fff');
	});

	it('liefert nichts für ungültige Werte', () => {
		expect(accentStyle('rot')).toBe('');
		expect(accentStyle('#fff')).toBe('');
		expect(accentStyle(null)).toBe('');
	});
});
