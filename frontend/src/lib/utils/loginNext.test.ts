import { describe, expect, it } from 'vitest';
import { safeLoginTarget } from './loginNext';

describe('safeLoginTarget', () => {
	it('keeps a relative report path with its date range', () => {
		expect(safeLoginTarget('/report?start=2026-12-17&end=2026-12-30')).toBe(
			'/report?start=2026-12-17&end=2026-12-30'
		);
	});

	it('falls back to the dashboard when no target is given', () => {
		expect(safeLoginTarget(null)).toBe('/');
		expect(safeLoginTarget(undefined)).toBe('/');
		expect(safeLoginTarget('')).toBe('/');
	});

	it('rejects absolute and protocol-relative targets', () => {
		expect(safeLoginTarget('https://evil.example/report')).toBe('/');
		expect(safeLoginTarget('//evil.example/report')).toBe('/');
		expect(safeLoginTarget('/\\evil.example')).toBe('/');
		expect(safeLoginTarget('javascript:alert(1)')).toBe('/');
	});
});
