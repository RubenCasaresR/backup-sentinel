import type { ReactNode } from 'react';
import { cn } from '@/lib/cn';
import { enumLabel, statusTone, type Tone } from '@/lib/status';

const TONE_CLASSES: Record<Tone, string> = {
  neutral: 'border-line bg-elevated/80 text-muted',
  info: 'border-info/25 bg-info/10 text-info',
  success: 'border-success/25 bg-success/10 text-success',
  warning: 'border-warning/25 bg-warning/10 text-warning',
  danger: 'border-danger/25 bg-danger/10 text-danger',
  accent: 'border-accent/25 bg-accent/10 text-accent',
};

const DOT_CLASSES: Record<Tone, string> = {
  neutral: 'bg-muted',
  info: 'bg-info',
  success: 'bg-success',
  warning: 'bg-warning',
  danger: 'bg-danger',
  accent: 'bg-accent',
};

export function Badge({
  children,
  tone = 'neutral',
  dot = false,
  className,
}: {
  children: ReactNode;
  tone?: Tone;
  dot?: boolean;
  className?: string;
}) {
  return (
    <span className={cn('chip', TONE_CLASSES[tone], className)}>
      {dot ? <span className={cn('h-1.5 w-1.5 rounded-full', DOT_CLASSES[tone])} aria-hidden="true" /> : null}
      {children}
    </span>
  );
}

export function StatusBadge({ value, className }: { value: string | null | undefined; className?: string }) {
  return (
    <Badge tone={statusTone(value)} dot className={className}>
      {enumLabel(value)}
    </Badge>
  );
}

export function BooleanBadge({ value, trueLabel = 'Sí', falseLabel = 'No' }: { value: boolean; trueLabel?: string; falseLabel?: string }) {
  return (
    <Badge tone={value ? 'success' : 'neutral'} dot>
      {value ? trueLabel : falseLabel}
    </Badge>
  );
}

export function ModeBadge({ mode }: { mode: 'MOCK' | 'LOCAL DEMO' }) {
  return (
    <Badge tone={mode === 'MOCK' ? 'info' : 'accent'} dot>
      {mode}
    </Badge>
  );
}
