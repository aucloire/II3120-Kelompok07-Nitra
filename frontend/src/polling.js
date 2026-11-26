// A single serial polling loop. The caller owns its data and error state.
export function isTransient(error) {
  return error instanceof TypeError || [408, 429, 500, 502, 503, 504].includes(error?.status);
}

export function retryDelay(error, failures, interval) {
  const backoff = Math.min(120000, interval * 2 ** Math.min(failures, 8));
  return Math.max(backoff, Number.isFinite(error?.retryAfterMs) ? error.retryAfterMs : 0);
}

export function parseRetryAfter(value, now = Date.now()) {
  if (!value) return undefined;
  if (/^\d+$/.test(value)) return Number(value) * 1000;
  const date = Date.parse(value);
  return Number.isFinite(date) ? Math.max(0, date - now) : undefined;
}

export function startPolling(task, { interval, document: page = document,
  now = Date.now, setTimer = setTimeout, clearTimer = clearTimeout } = {}) {
  const controller = new AbortController();
  let timer, running = false, stopped = false, failures = 0, retryAt = 0;
  const clear = () => { if (timer !== undefined) clearTimer(timer); timer = undefined; };
  function schedule(delay) {
    clear();
    if (!stopped && !page.hidden) timer = setTimer(run, Math.min(delay, 2147483647));
  }
  async function run() {
    clear();
    if (stopped || running || page.hidden) return;
    if (retryAt > now()) { schedule(retryAt - now()); return; }
    running = true;
    let delay = interval;
    try {
      const next = await task(controller.signal);
      if (next === null) { stopped = true; return; }
      if (typeof next === 'number') delay = next;
      failures = 0;
      retryAt = 0;
    } catch (error) {
      if (controller.signal.aborted) return;
      if (!isTransient(error)) { stopped = true; return; }
      failures += 1;
      delay = retryDelay(error, failures, interval);
      retryAt = now() + delay;
    } finally {
      running = false;
      if (!stopped && !controller.signal.aborted) schedule(delay);
    }
  }
  function visibility() {
    if (page.hidden) clear();
    else if (!running && !stopped) run();
  }
  page.addEventListener('visibilitychange', visibility);
  run();
  return () => {
    stopped = true;
    clear();
    controller.abort();
    page.removeEventListener('visibilitychange', visibility);
  };
}
