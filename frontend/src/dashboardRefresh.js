// Independent refresh generations; writes still require explicit user confirmation.
export const CONTEXT_INTERVAL_MS = 120000;
export const INITIAL_REFRESH = Object.freeze({ ponds: 0, monitoring: 0, history: 0, context: 0, aerator: 0 });
const SCOPES = {
  all: Object.keys(INITIAL_REFRESH),
  activity: ['monitoring', 'aerator'],
  reading: ['monitoring', 'history', 'aerator'],
  telemetry: ['monitoring', 'history'],
  thresholds: ['monitoring', 'aerator'],
  context: ['context'],
  history: ['history'],
  aerator: ['aerator'],
};

export function advanceRefresh(previous, scope) {
  if (!Object.hasOwn(SCOPES, scope)) throw new Error(`Unknown refresh scope: ${scope}`);
  const next = { ...previous };
  for (const key of SCOPES[scope]) next[key] += 1;
  return next;
}
