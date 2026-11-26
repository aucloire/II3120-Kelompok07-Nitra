const defaultOptions = { day: 'numeric', month: 'short', year: 'numeric', hour: '2-digit', minute: '2-digit' };
const formatters = new Map();
const MAX_FORMATTERS = 16;

export function formatWib(value, options = defaultOptions) {
  if (!value) return '—';
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return '—';
  const settings = { timeZone: 'Asia/Jakarta', hour12: false, ...options };
  // All dashboard call sites use plain primitive Intl options. Avoid caching
  // unusual values whose coercion could differ from their serialized value.
  if (Object.values(settings).some(v => v !== undefined && typeof v !== 'string' && typeof v !== 'boolean')) {
    return new Intl.DateTimeFormat('en-GB', settings).format(date);
  }
  const key = JSON.stringify(settings);
  let formatter = formatters.get(key);
  if (!formatter) {
    formatter = new Intl.DateTimeFormat('en-GB', settings);
    if (formatters.size >= MAX_FORMATTERS) formatters.delete(formatters.keys().next().value);
    formatters.set(key, formatter);
  }
  return formatter.format(date);
}
