import test from 'node:test';
import assert from 'node:assert/strict';
import { formatWib } from './formatWib.js';

const defaultOptions = { day: 'numeric', month: 'short', year: 'numeric', hour: '2-digit', minute: '2-digit' };
const original = (value, options = defaultOptions) => {
  if (!value) return '—';
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return '—';
  return new Intl.DateTimeFormat('en-GB', { timeZone: 'Asia/Jakarta', hour12: false, ...options }).format(date);
};

test('WIB formatter preserves timestamp display, options and unavailable values', () => {
  const values = ['2026-11-26T17:00:00Z', '2026-11-27T05:58:00+07:00', 1795730400000, null, '', 'invalid'];
  const options = [undefined, { hour: '2-digit', minute: '2-digit' }, { day: 'numeric', month: 'short' }, { ...defaultOptions, second: '2-digit' }, { timeZone: 'UTC' }, { hour: 'numeric', hour12: true }];
  for (const value of values) for (const option of options) assert.equal(formatWib(value, option), original(value, option));
});

test('formatter reuse never mixes formats or time zones', () => {
  const date = '2026-11-26T17:30:00Z';
  for (let i = 0; i < 40; i++) {
    const options = i % 2 ? { hour: '2-digit', minute: '2-digit' } : { hour: '2-digit', minute: '2-digit', timeZone: 'UTC' };
    assert.equal(formatWib(date, options), original(date, options));
  }
  assert.throws(() => formatWib(date, { timeZone: 'Not/AZone' }), RangeError);
});
