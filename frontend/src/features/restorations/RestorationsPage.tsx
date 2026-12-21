import { useQuery } from '@tanstack/react-query';
import { ChevronRight, Plus, RotateCcw } from 'lucide-react';
import { useState } from 'react';
import { Link, useNavigate, useSearchParams } from 'react-router-dom';
import { useApi } from '@/hooks/useApi';
import { useAuth } from '@/app/AuthProvider';
import { useDocumentTitle } from '@/hooks/useDocumentTitle';
import type { RestoreStatus } from '@/types/api';
import { RESTORE_STATUSES } from '@/types/api';
import { enumLabel } from '@/lib/status';
import { formatDateTime, shortId } from '@/lib/format';
import { PageHeader } from '@/components/ui/PageHeader';
import { Card } from '@/components/ui/Card';
import { SelectInput } from '@/components/ui/Field';
import { StatusBadge } from '@/components/ui/Badge';
import { LoadingState } from '@/components/ui/LoadingState';
import { ErrorState } from '@/components/ui/ErrorState';
import { EmptyState } from '@/components/ui/EmptyState';
import { Pagination } from '@/components/ui/Pagination';
import { RestoreFormModal } from '@/features/restorations/RestoreForm';

export function RestorationsPage() {
  useDocumentTitle('Restauración');
  const { api, mode } = useApi();
  const { hasPermission } = useAuth();
  const canWrite = hasPermission('restorations.write');
  const navigate = useNavigate();
  const [searchParams] = useSearchParams();
  const defaultArtifactId = searchParams.get('artifact') ?? undefined;
  const [page, setPage] = useState(1);
  const [status, setStatus] = useState<RestoreStatus | ''>('');
  const [createOpen, setCreateOpen] = useState(Boolean(defaultArtifactId) && canWrite);

  const query = useQuery({
    queryKey: ['restorations', mode, page, status],
    queryFn: () =>
      api.listRestorations({
        page,
        page_size: 15,
        status: status || undefined,
      }),
  });
  const backupsQuery = useQuery({
    queryKey: ['backups', mode, 'restore-list-names'],
    queryFn: () => api.listBackups({ page: 1, page_size: 100 }),
  });
  const systemsQuery = useQuery({
    queryKey: ['systems', mode, 'restore-list-names'],
    queryFn: () => api.listSystems({ page: 1, page_size: 100 }),
  });
  const backupsById = new Map(backupsQuery.data?.items.map((backup) => [backup.id, backup]) ?? []);
  const systemsById = new Map(systemsQuery.data?.items.map((system) => [system.id, system]) ?? []);

  return (
    <div>
      <PageHeader
        eyebrow="Recuperación"
        title="Restauraciones"
        description="Solicitudes y resultados simulados. Una solicitud no es una restauración real y esta consola no copia archivos ni monta destinos."
        actions={canWrite ? <button type="button" className="btn-primary" onClick={() => setCreateOpen(true)}><Plus className="h-4 w-4" aria-hidden="true" />Nueva solicitud</button> : undefined}
      />

      <Card>
        <div className="flex flex-col gap-3 border-b border-line p-4 sm:flex-row sm:items-center">
          <div className="sm:w-48">
            <label className="sr-only" htmlFor="restore-status-filter">Estado</label>
            <SelectInput id="restore-status-filter" value={status} onChange={(event) => { setStatus(event.target.value as RestoreStatus | ''); setPage(1); }}>
              <option value="">Todos los estados</option>
              {RESTORE_STATUSES.map((item) => <option key={item} value={item}>{enumLabel(item)}</option>)}
            </SelectInput>
          </div>
          <span className="text-xs text-muted sm:ml-auto">{query.data?.total ?? 0} solicitudes</span>
        </div>

        {query.isLoading ? <LoadingState /> : query.isError ? (
          <ErrorState error={query.error} onRetry={() => void query.refetch()} />
        ) : query.data?.items.length ? (
          <>
            <div className="table-shell">
              <table className="data-table min-w-[820px]">
                <thead><tr><th>Solicitud</th><th>Artefacto / sistema</th><th>Destino</th><th>Estado</th><th>Verificación</th><th>Solicitada</th><th aria-label="Abrir" /></tr></thead>
                <tbody>
                  {query.data.items.map((request) => {
                    const artifact = backupsById.get(request.backup_artifact_id);
                    return (
                      <tr key={request.id}>
                        <td>
                          <div className="flex items-center gap-3">
                            <span className="flex h-9 w-9 items-center justify-center rounded-xl bg-accent/10 text-accent"><RotateCcw className="h-4 w-4" aria-hidden="true" /></span>
                            <Link to={`/restorations/${request.id}`} className="font-semibold text-ink hover:text-accent">{shortId(request.id, 12)}</Link>
                          </div>
                        </td>
                        <td>
                          <p className="mono text-xs text-ink">{shortId(request.backup_artifact_id, 12)}</p>
                          <p className="mt-0.5 text-[0.68rem] text-muted">{artifact ? systemsById.get(artifact.system_id)?.name ?? 'Sistema' : 'Artefacto no disponible'}</p>
                        </td>
                        <td className="mono text-xs text-muted">{request.authorized_destination}</td>
                        <td><StatusBadge value={request.status} /></td>
                        <td><StatusBadge value={request.verification_result} /></td>
                        <td className="whitespace-nowrap text-muted">{formatDateTime(request.requested_at)}</td>
                        <td><Link to={`/restorations/${request.id}`} className="icon-button" aria-label="Abrir solicitud"><ChevronRight className="h-4 w-4" aria-hidden="true" /></Link></td>
                      </tr>
                    );
                  })}
                </tbody>
              </table>
            </div>
            {query.data ? <Pagination page={query.data.page} pages={query.data.pages} total={query.data.total} pageSize={query.data.page_size} onPageChange={setPage} /> : null}
          </>
        ) : (
          <EmptyState title="Sin solicitudes" description="No hay restauraciones que coincidan. Crea una solicitud demo desde un artefacto elegible." action={canWrite ? <button type="button" className="btn-secondary" onClick={() => setCreateOpen(true)}>Nueva solicitud</button> : undefined} />
        )}
      </Card>

      <RestoreFormModal
        open={createOpen}
        defaultArtifactId={defaultArtifactId}
        onClose={() => setCreateOpen(false)}
        onCreated={(request) => navigate(`/restorations/${request.id}`)}
      />
    </div>
  );
}
