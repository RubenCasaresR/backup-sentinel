import { cn } from '@/lib/cn';

export function LoadingState({ rows = 5, className }: { rows?: number; className?: string }) {
  return (
    <div className={cn('space-y-3 p-5', className)} aria-label="Cargando" aria-busy="true">
      {Array.from({ length: rows }, (_, index) => (
        <div key={index} className="flex items-center gap-4">
          <div className="skeleton h-9 w-9 shrink-0 rounded-xl" />
          <div className="min-w-0 flex-1 space-y-2">
            <div className="skeleton h-3.5" style={{ width: `${48 + ((index * 13) % 35)}%` }} />
            <div className="skeleton h-3 w-1/3" />
          </div>
          <div className="skeleton h-7 w-20" />
        </div>
      ))}
    </div>
  );
}

export function PageLoading() {
  return (
    <div className="space-y-6 page-enter">
      <div className="space-y-3">
        <div className="skeleton h-3 w-28" />
        <div className="skeleton h-8 w-80 max-w-full" />
        <div className="skeleton h-4 w-[36rem] max-w-full" />
      </div>
      <div className="grid gap-4 sm:grid-cols-2 xl:grid-cols-4">
        {Array.from({ length: 4 }, (_, index) => (
          <div key={index} className="panel h-32 p-5">
            <div className="skeleton h-3 w-24" />
            <div className="skeleton mt-5 h-8 w-20" />
            <div className="skeleton mt-3 h-3 w-32" />
          </div>
        ))}
      </div>
      <div className="panel h-80" />
    </div>
  );
}
