import { test } from 'node:test';
import assert from 'node:assert/strict';
import { startPolling, retryDelay, parseRetryAfter } from './polling.js';
import { advanceRefresh, INITIAL_REFRESH, CONTEXT_INTERVAL_MS } from './dashboardRefresh.js';

function harness() {
  const page = new EventTarget();
  page.hidden = false;
  let time = 0, id = 0;
  const timers = new Map();
  const options = { interval: 30000, document: page, now: () => time,
    setTimer(fn, delay) { timers.set(++id, { fn, delay }); return id; },
    clearTimer(key) { timers.delete(key); } };
  const settle = async () => { await Promise.resolve(); await Promise.resolve(); };
  return { page, options, timers, settle,
    visibility(hidden) { page.hidden = hidden; page.dispatchEvent(new Event('visibilitychange')); },
    async tick() {
      assert.equal(timers.size, 1);
      const [key, { fn, delay }] = timers.entries().next().value;
      timers.delete(key); time += delay; fn(); await settle();
    } };
}

test('serial polling pauses while hidden and refreshes once on visibility', async () => {
  const h = harness(); let calls = 0, resolve;
  const stop = startPolling(() => { calls++; return new Promise(r => { resolve = r; }); }, h.options);
  h.visibility(true); h.visibility(false);
  assert.equal(calls, 1);
  resolve(); await h.settle();
  assert.equal(h.timers.size, 1);
  h.visibility(true); assert.equal(h.timers.size, 0);
  h.visibility(false); assert.equal(calls, 2);
  stop(); resolve(); await h.settle(); assert.equal(h.timers.size, 0);
});

test('transient errors back off and honor Retry-After even after focus', async () => {
  const h = harness(); let calls = 0;
  const stop = startPolling(async () => {
    calls++; if (calls === 1) throw Object.assign(new Error('rate limited'), { status: 429, retryAfterMs: 90000 });
  }, h.options);
  await h.settle(); assert.equal([...h.timers.values()][0].delay, 90000);
  h.visibility(true); h.visibility(false); assert.equal(calls, 1);
  await h.tick(); assert.equal(calls, 2);
  assert.equal([...h.timers.values()][0].delay, 30000); stop();
});

test('auth errors stop retries and cleanup aborts pending work', async () => {
  const h = harness(); let signal;
  const stop = startPolling(async s => { signal = s; throw Object.assign(new Error('denied'), { status: 403 }); }, h.options);
  await h.settle(); assert.equal(h.timers.size, 0);
  h.visibility(true); h.visibility(false); assert.equal(h.timers.size, 0);
  stop(); assert.equal(signal.aborted, true);
});

test('adaptive interval and terminal result', async () => {
  const h = harness(); let calls = 0;
  const stop = startPolling(async () => ++calls === 1 ? 5000 : null, h.options);
  await h.settle(); assert.equal([...h.timers.values()][0].delay, 5000);
  await h.tick(); assert.equal(h.timers.size, 0); stop();
});

test('Retry-After supports seconds and HTTP dates, and backoff is capped', () => {
  assert.equal(parseRetryAfter('90'), 90000);
  assert.equal(parseRetryAfter('Thu, 01 Jan 1970 00:01:00 GMT', 0), 60000);
  assert.equal(parseRetryAfter('invalid'), undefined);
  assert.equal(retryDelay({}, 100, 30000), 120000);
  assert.equal(retryDelay({ retryAfterMs: 240000 }, 100, 30000), 240000);
});


test('mutation refresh generations only advance affected groups', () => {
  const expected = {
    all: ['ponds', 'monitoring', 'history', 'context', 'aerator'],
    activity: ['monitoring', 'aerator'],
    reading: ['monitoring', 'history', 'aerator'],
    thresholds: ['monitoring', 'aerator'],
    context: ['context'], history: ['history'], aerator: ['aerator'],
  };
  for (const [scope, changed] of Object.entries(expected)) {
    const next = advanceRefresh(INITIAL_REFRESH, scope);
    assert.deepEqual(Object.keys(next).filter(key => next[key] === 1), Object.keys(INITIAL_REFRESH).filter(key => changed.includes(key)));
    assert.ok(Object.values(INITIAL_REFRESH).every(value => value === 0));
  }
  const combined = advanceRefresh(advanceRefresh(INITIAL_REFRESH, 'thresholds'), 'context');
  assert.deepEqual(combined, { ponds: 0, monitoring: 1, history: 0, context: 1, aerator: 1 });
  assert.throws(() => advanceRefresh(INITIAL_REFRESH, 'unknown'));
});

test('cultivation context failure does not delay the monitoring loop', async () => {
  const live = harness(), context = harness();
  let liveCalls = 0, contextCalls = 0;
  const stopLive = startPolling(async () => { liveCalls++; }, live.options);
  const stopContext = startPolling(async () => {
    contextCalls++;
    if (contextCalls === 1) throw Object.assign(new Error('rate limited'), { status: 429, retryAfterMs: 240000 });
  }, { ...context.options, interval: CONTEXT_INTERVAL_MS });
  await live.settle(); await context.settle();
  assert.equal([...context.timers.values()][0].delay, 240000);
  for (let i = 0; i < 4; i++) await live.tick();
  assert.equal(liveCalls, 5); assert.equal(contextCalls, 1);
  await context.tick();
  assert.equal(contextCalls, 2);
  assert.equal([...context.timers.values()][0].delay, 120000);
  stopContext(); stopLive();
});
