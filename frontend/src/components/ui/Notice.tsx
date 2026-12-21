import { AlertTriangle, CheckCircle2, Info, ShieldAlert } from 'lucide-react';
import type { ReactNode } from 'react';
import { cn } from '@/lib/cn';

type NoticeTone = 'info' | 'success' | 'warning' | 'danger';

const STYLES: Record<NoticeTone, { wrapper: string; icon: typeof Info }> = {
  info: { wrapper: 'border-info/25 bg-info/10 text-info', icon: Info },
  success: { wrapper: 'border-success/25 bg-success/10 text-success', icon: CheckCircle2 },
  warning: { wrapper: 'border-warning/25 bg-warning/10 text-warning', icon: AlertTriangle },
  danger: { wrapper: 'border-danger/25 bg-danger/10 text-danger', icon: ShieldAlert },
};

export function Notice({
  tone = 'info',
  title,
  children,
  className,
}: {
  tone?: NoticeTone;
  title?: ReactNode;
  children: ReactNode;
  className?: string;
}) {
  const { wrapper, icon: Icon } = STYLES[tone];
  return (
    <div className={cn('notice', wrapper, className)} role={tone === 'danger' ? 'alert' : 'status'}>
      <Icon className="mt-0.5 h-4 w-4 shrink-0" aria-hidden="true" />
      <div className="min-w-0">
        {title ? <p className="font-semibold">{title}</p> : null}
        <div className={cn('leading-6', title ? 'mt-1' : undefined)}>{children}</div>
      </div>
    </div>
  );
}
