import { LockKeyhole, ShieldCheck } from 'lucide-react';
import { useApi } from '@/hooks/useApi';
import { Badge } from '@/components/ui/Badge';
import { APP_VERSION } from '@/lib/version';

export function FooterStatus() {
  const { label, mode } = useApi();
  return (
    <footer className="mt-auto border-t border-line bg-sidebar/55 px-4 py-3 backdrop-blur-sm sm:px-6 lg:px-8">
      <div className="mx-auto flex max-w-[1600px] flex-col gap-2 text-[0.68rem] text-muted sm:flex-row sm:items-center sm:justify-between">
        <div className="flex flex-wrap items-center gap-x-4 gap-y-1">
          <span className="inline-flex items-center gap-1.5 font-medium text-ink">
            <ShieldCheck className="h-3.5 w-3.5 text-success" aria-hidden="true" />
            Backup Sentinel {APP_VERSION}
          </span>
          <span>Modo {label}</span>
          <Badge tone={mode === 'mock' ? 'info' : 'success'} dot>
            {mode === 'mock' ? 'Sin API' : 'API loopback'}
          </Badge>
        </div>
        <div className="flex flex-wrap items-center gap-x-4 gap-y-1">
          <span className="inline-flex items-center gap-1.5">
            <LockKeyhole className="h-3.5 w-3.5" aria-hidden="true" />
            Sin credenciales ni operaciones reales
          </span>
          <span>Solo 127.0.0.1</span>
          <span>Local Development Preview</span>
        </div>
      </div>
    </footer>
  );
}
