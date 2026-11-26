import { parseRetryAfter } from './polling';

const API_BASE = (import.meta.env.VITE_API_BASE_URL || 'http://localhost:8002/api/v1').replace(/\/$/, '');

export function readSessionToken() {
  try { return sessionStorage.getItem('nitra_access_token'); } catch { return null; }
}

export class ApiError extends Error {
  constructor(message, status) { super(message); this.name = 'ApiError'; this.status = status; }
}

export async function api(path, { method = 'GET', body, signal, headers = {} } = {}) {
  const token = readSessionToken();
  // Bound read latency without retrying or timing out ambiguous write operations.
  const controller = method === 'GET' ? new AbortController() : null;
  let timedOut = false, timeout;
  const cancel = () => controller?.abort();
  if (controller) {
    if (signal?.aborted) cancel();
    else signal?.addEventListener('abort', cancel, { once: true });
    timeout = setTimeout(() => { timedOut = true; controller.abort(); }, 45000);
  }
  try {
    const response = await fetch(`${API_BASE}${path}`, {
      method,
      signal: controller?.signal || signal,
      cache: 'no-store',
      headers: {
        ...(body !== undefined ? { 'Content-Type': 'application/json' } : {}),
        ...(token ? { Authorization: `Bearer ${token}` } : {}),
        ...headers,
      },
      ...(body !== undefined ? { body: JSON.stringify(body) } : {}),
    });
    if (!response.ok) {
      let detail = '';
      try {
        const payload = await response.json();
        detail = typeof payload.detail === 'string' ? payload.detail : '';
      } catch {}
      if (response.status === 401 && token && token === readSessionToken() && !['/auth/login', '/auth/register'].includes(path)) window.dispatchEvent(new Event('nitra:expired'));
      const error = new ApiError(detail || (response.status === 401 ? 'Sign-in required to view live pond information.' : `Request failed (${response.status}).`), response.status);
      error.retryAfterMs = parseRetryAfter(response.headers.get('Retry-After'));
      throw error;
    }
    return response.status === 204 ? null : await response.json();
  } catch (error) {
    if (timedOut && !signal?.aborted && !error.status) throw new ApiError('The server is taking longer than expected. Try again shortly.', 408);
    throw error;
  } finally {
    if (controller) {
      clearTimeout(timeout);
      signal?.removeEventListener('abort', cancel);
    }
  }
}

const pondPath = (pondId) => `/ponds/${encodeURIComponent(pondId)}`;
const aeratorPath = (pondId, aeratorId) => `${pondPath(pondId)}/aerators/${encodeURIComponent(aeratorId)}`;

export const nitraApi = {
  me: (signal) => api('/auth/me', { signal }),
  ponds: (signal) => api('/ponds', { signal }),
  latestReadings: (id, signal) => api(`${pondPath(id)}/readings/latest`, { signal }),
  readings: (id, code, from, signal, to = new Date().toISOString()) => api(`${pondPath(id)}/readings?parameterCode=${encodeURIComponent(code)}&from=${encodeURIComponent(from)}&to=${encodeURIComponent(to)}&limit=100`, { signal }),
  predictions: (id, signal) => api(`${pondPath(id)}/predictions/latest`, { signal }),
  alerts: (id, signal) => api(`${pondPath(id)}/alerts?status=active`, { signal }),
  recommendations: (id, signal) => api(`${pondPath(id)}/recommendations`, { signal }),
  thresholds: (id, signal) => api(`${pondPath(id)}/thresholds`, { signal }),
  context: (id, signal) => api(`${pondPath(id)}/context`, { signal }),
  updateThresholds: (id, thresholds) => api(`${pondPath(id)}/thresholds`, { method: 'PATCH', body: { thresholds } }),
  updateContext: (id, body) => api(`${pondPath(id)}/context`, { method: 'PATCH', body }),
  devices: (id, signal) => api(`${pondPath(id)}/devices/status`, { signal }),
  operators: (signal) => api('/staff/operators', { signal }),
  recordReading: (id, body) => api(`${pondPath(id)}/readings`, { method: 'POST', body }),
  actions: (id, signal) => api(`${pondPath(id)}/actions?limit=50`, { signal }),
  myActions: (id, signal) => api(`${pondPath(id)}/actions?mine=true&limit=100`, { signal }),
  action: (id, actionId, signal) => api(`${pondPath(id)}/actions?actionId=${encodeURIComponent(actionId)}&limit=1`, { signal }),
  aerator: (id, aeratorId, signal) => api(`${aeratorPath(id, aeratorId)}/status`, { signal }),
  command: (id, aeratorId, commandId, signal) => api(`${aeratorPath(id, aeratorId)}/commands/${encodeURIComponent(commandId)}`, { signal }),
  createAction: (id, body) => api(`${pondPath(id)}/actions`, { method: 'POST', body }),
  updateAction: (id, actionId, body) => api(`${pondPath(id)}/actions/${encodeURIComponent(actionId)}`, { method: 'PATCH', body }),
  queueCommand: (id, aeratorId, body, idempotencyKey) => api(`${aeratorPath(id, aeratorId)}/commands`, {
    method: 'POST', body, headers: { 'Idempotency-Key': idempotencyKey },
  }),
};

export function formatWib(value, options = { day: 'numeric', month: 'short', year: 'numeric', hour: '2-digit', minute: '2-digit' }) {
  if (!value) return '—';
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return '—';
  return new Intl.DateTimeFormat('en-GB', { timeZone: 'Asia/Jakarta', hour12: false, ...options }).format(date);
}

export function safeNumber(value, decimals = 1) {
  return typeof value === 'number' && Number.isFinite(value) ? value.toFixed(decimals) : '—';
}

const thresholdFormatter = new Intl.NumberFormat('en-US', { minimumFractionDigits: 1, maximumFractionDigits: 3, useGrouping: false });
export const formatThreshold = value => thresholdFormatter.format(value);
