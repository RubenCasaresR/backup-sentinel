import { AlertTriangle, RefreshCw } from 'lucide-react';
import { ApiError } from '@/api/client';

export function ErrorState({
  error,
  onRetry,
  title = 'No se pudo cargar la información',
}: {
  error: unknown;
  onRetry?: () => void;
  title?: string;
}) {
  const apiError = error instanceof ApiError ? error : null;
  const message = apiError?.message ?? (error instanceof Error ? error.message : 'Ocurrió un error inesperado.');
  return (
    <div className="flex flex-col items-center justify-center px-6 py-14 text-center" role="alert">
      <div className="flex h-12 w-12 items-center justify-center rounded-2xl bg-danger/10 text-danger">
        <AlertTriangle className="h-5 w-5" aria-hidden="true" />
      </div>
      <h3 className="mt-4 text-sm font-semibold text-ink">{title}</h3>
      <p className="mt-1 max-w-lg text-sm leading-6 text-muted">{message}</p>
      {apiError ? (
        <p className="mono mt-2 text-xs text-muted">
          {apiError.code}
          {apiError.requestId ? ` · request ${apiError.requestId}` : ''}
        </p>
      ) : null}
      {onRetry ? (
        <button type="button" className="btn-secondary mt-5" onClick={onRetry}>
          <RefreshCw className="h-4 w-4" aria-hidden="true" />
          Reintentar
        </button>
      ) : null}
    </div>
  );
}
