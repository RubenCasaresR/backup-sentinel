const DASH = '—';

function preference(key: string): string | null {
  try {
    return localStorage.getItem(key);
  } catch {
    return null;
  }
}

export function formatNumber(value: number | null | undefined, maximumFractionDigits = 0): string {
  if (value === null || value === undefined || !Number.isFinite(value)) return DASH;
  return new Intl.NumberFormat('es-MX', { maximumFractionDigits }).format(value);
}

export function formatBytes(value: number | null | undefined, decimals = 2): string {
  if (value === null || value === undefined || !Number.isFinite(value)) return DASH;
  const binary = preference('bs-units') !== 'decimal';
  const base = binary ? 1024 : 1000;
  const units = binary
    ? ['B', 'KiB', 'MiB', 'GiB', 'TiB', 'PiB']
    : ['B', 'KB', 'MB', 'GB', 'TB', 'PB'];
  const absolute = Math.abs(value);
  const index = absolute === 0 ? 0 : Math.min(Math.floor(Math.log(absolute) / Math.log(base)), units.length - 1);
  const amount = value / base ** index;
  const digits = index === 0 ? 0 : decimals;
  return `${new Intl.NumberFormat('es-MX', { maximumFractionDigits: digits }).format(amount)} ${units[index]}`;
}

export function formatPercent(value: number | null | undefined, decimals = 1): string {
  if (value === null || value === undefined || !Number.isFinite(value)) return DASH;
  return `${formatNumber(value, decimals)}%`;
}

function dateStyle(): 'medium' | 'long' {
  return preference('bs-date-format') === 'long' ? 'long' : 'medium';
}

export function formatDate(value: string | null | undefined): string {
  if (!value) return DASH;
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return DASH;
  return new Intl.DateTimeFormat('es-MX', {
    day: '2-digit',
    month: dateStyle() === 'long' ? 'long' : 'short',
    year: 'numeric',
  }).format(date);
}

export function formatDateTime(value: string | null | undefined): string {
  if (!value) return DASH;
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return DASH;
  return new Intl.DateTimeFormat('es-MX', {
    day: '2-digit',
    month: dateStyle() === 'long' ? 'long' : 'short',
    year: 'numeric',
    hour: '2-digit',
    minute: '2-digit',
    hour12: false,
  }).format(date);
}

export function formatRelative(value: string | null | undefined): string {
  if (!value) return DASH;
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return DASH;
  const seconds = Math.round((date.getTime() - Date.now()) / 1000);
  const formatter = new Intl.RelativeTimeFormat('es-MX', { numeric: 'auto' });
  const thresholds: Array<[Intl.RelativeTimeFormatUnit, number]> = [
    ['year', 60 * 60 * 24 * 365],
    ['month', 60 * 60 * 24 * 30],
    ['day', 60 * 60 * 24],
    ['hour', 60 * 60],
    ['minute', 60],
    ['second', 1],
  ];
  for (const [unit, factor] of thresholds) {
    if (Math.abs(seconds) >= factor || unit === 'second') {
      return formatter.format(Math.round(seconds / factor), unit);
    }
  }
  return DASH;
}

export function formatDuration(start: string | null | undefined, end: string | null | undefined): string {
  if (!start || !end) return DASH;
  const startDate = new Date(start).getTime();
  const endDate = new Date(end).getTime();
  if (!Number.isFinite(startDate) || !Number.isFinite(endDate) || endDate < startDate) return DASH;
  const totalSeconds = Math.round((endDate - startDate) / 1000);
  if (totalSeconds < 60) return `${totalSeconds} s`;
  const minutes = Math.floor(totalSeconds / 60);
  const seconds = totalSeconds % 60;
  if (minutes < 60) return `${minutes} min ${seconds} s`;
  const hours = Math.floor(minutes / 60);
  return `${hours} h ${minutes % 60} min`;
}

export function shortId(value: string | null | undefined, length = 8): string {
  if (!value) return DASH;
  return value.length <= length ? value : value.slice(0, length);
}

export function humanizeToken(value: string): string {
  return value
    .replace(/[._-]+/g, ' ')
    .replace(/\b\w/g, (letter) => letter.toUpperCase());
}

export function percentage(used: number | null, total: number | null): number | null {
  if (used === null || total === null || total <= 0) return null;
  return Math.round((used / total) * 1000) / 10;
}

export function safeJson(value: unknown): string {
  try {
    return JSON.stringify(value, null, 2);
  } catch {
    return 'No disponible';
  }
}
