import { cn } from '@/lib/cn';
import { formatPercent } from '@/lib/format';

export function Progress({
  value,
  label,
  tone = 'auto',
  showValue = true,
}: {
  value: number | null;
  label?: string;
  tone?: 'auto' | 'accent' | 'success' | 'warning' | 'danger';
  showValue?: boolean;
}) {
  const safe = Math.min(100, Math.max(0, value ?? 0));
  const resolved =
    tone === 'auto'
      ? safe >= 90
        ? 'danger'
        : safe >= 75
          ? 'warning'
          : 'success'
      : tone;
  const colors = {
    accent: 'bg-accent',
    success: 'bg-success',
    warning: 'bg-warning',
    danger: 'bg-danger',
  };
  return (
    <div>
      {label || showValue ? (
        <div className="mb-2 flex items-center justify-between gap-3 text-xs">
          {label ? <span className="font-medium text-muted">{label}</span> : <span />}
          {showValue ? <span className="font-semibold text-ink">{formatPercent(value)}</span> : null}
        </div>
      ) : null}
      <div className="h-2 overflow-hidden rounded-full bg-elevated" role="progressbar" aria-valuenow={Math.round(safe)} aria-valuemin={0} aria-valuemax={100}>
        <div className={cn('h-full rounded-full transition-all duration-500', colors[resolved])} style={{ width: `${safe}%` }} />
      </div>
    </div>
  );
}
