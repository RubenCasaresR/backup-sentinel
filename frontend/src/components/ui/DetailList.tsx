import type { ReactNode } from 'react';
import { cn } from '@/lib/cn';

export function DetailList({ children, className }: { children: ReactNode; className?: string }) {
  return <dl className={cn('grid gap-x-8 gap-y-4 sm:grid-cols-2', className)}>{children}</dl>;
}

export function DetailItem({
  label,
  children,
  mono = false,
  className,
}: {
  label: string;
  children: ReactNode;
  mono?: boolean;
  className?: string;
}) {
  return (
    <div className={className}>
      <dt className="text-[0.68rem] font-semibold uppercase tracking-[0.12em] text-muted">{label}</dt>
      <dd className={cn('mt-1 text-sm leading-6 text-ink', mono && 'mono break-all')}>{children}</dd>
    </div>
  );
}
