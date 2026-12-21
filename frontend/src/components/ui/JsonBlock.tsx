import { safeJson } from '@/lib/format';

export function JsonBlock({ value, label }: { value: unknown; label?: string }) {
  return (
    <div>
      {label ? <p className="field-label">{label}</p> : null}
      <pre className="mono max-h-80 overflow-auto rounded-xl border border-line bg-canvas/80 p-4 text-xs leading-5 text-muted">
        {safeJson(value)}
      </pre>
    </div>
  );
}
