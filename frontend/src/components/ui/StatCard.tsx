import type { LucideIcon } from 'lucide-react';
import type { ReactNode } from 'react';
import { cn } from '@/lib/cn';

export function StatCard({
  label,
  value,
  hint,
  icon: Icon,
  tone = 'accent',
  footer,
}: {
  label: string;
  value: ReactNode;
  hint?: ReactNode;
  icon: LucideIcon;
  tone?: 'accent' | 'success' | 'warning' | 'danger' | 'info';
  footer?: ReactNode;
}) {
  const toneClass = {
    accent: 'bg-accent/10 text-accent ring-accent/15',
    success: 'bg-success/10 text-success ring-success/15',
    warning: 'bg-warning/10 text-warning ring-warning/15',
    danger: 'bg-danger/10 text-danger ring-danger/15',
    info: 'bg-info/10 text-info ring-info/15',
  }[tone];
  return (
    <div className="panel relative overflow-hidden p-5">
      <div className="flex items-start justify-between gap-4">
        <div className="min-w-0">
          <p className="text-xs font-semibold uppercase tracking-[0.13em] text-muted">{label}</p>
          <p className="mt-3 text-3xl font-semibold tracking-tight text-ink">{value}</p>
          {hint ? <div className="mt-2 text-xs leading-5 text-muted">{hint}</div> : null}
        </div>
        <div className={cn('flex h-11 w-11 shrink-0 items-center justify-center rounded-2xl ring-1', toneClass)}>
          <Icon className="h-5 w-5" aria-hidden="true" />
        </div>
      </div>
      {footer ? <div className="mt-4 border-t border-line/70 pt-3">{footer}</div> : null}
    </div>
  );
}
