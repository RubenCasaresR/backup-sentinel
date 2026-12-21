import { useQuery } from '@tanstack/react-query';
import { AlertTriangle, Bell, ChevronRight, Info } from 'lucide-react';
import { useState } from 'react';
import { Link } from 'react-router-dom';
import { useApi } from '@/hooks/useApi';
import { useDocumentTitle } from '@/hooks/useDocumentTitle';
import type { AlertSeverity, AlertStatus } from '@/types/api';
import { ALERT_SEVERITIES, ALERT_STATUSES } from '@/types/api';
import { enumLabel, statusTone } from '@/lib/status';
import { formatDateTime } from '@/lib/format';
import { PageHeader } from '@/components/ui/PageHeader';
import { Card } from '@/components/ui/Card';
import { Badge, StatusBadge } from '@/components/ui/Badge';
import { SelectInput } from '@/components/ui/Field';
import { Notice } from '@/components/ui/Notice';
import { LoadingState } from '@/components/ui/LoadingState';
import { ErrorState } from '@/components/ui/ErrorState';
import { EmptyState } from '@/components/ui/EmptyState';
import { Pagination } from '@/components/ui/Pagination';

export function AlertsPage() {
  useDocumentTitle('Alertas');
  const { api, mode } = useApi();
  const [page, setPage] = useState(1);
  const [status, setStatus] = useState<AlertStatus | ''>('OPEN');
  const [severity, setSeverity] = useState<AlertSeverity | ''>('');

  const alertsQuery = useQuery({
    queryKey: ['alerts', mode, page, status, severity],
    queryFn: () => api.listAlerts({ page, page_size: 12, status: status || undefined, severity: severity || undefined }),
  });
  const systemsQuery = useQuery({
    queryKey: ['systems', mode, 'alert-names'],
    queryFn: () => api.listSystems({ page: 1, page_size: 100 }),
  });
  const storageQuery = useQuery({
    queryKey: ['storage', mode, 'alert-names'],
    queryFn: () => api.listStorage({ page: 1, page_size: 100 }),
  });
  const systemsById = new Map(systemsQuery.data?.items.map((system) => [system.id, system]) ?? []);
  const storageById = new Map(storageQuery.data?.items.map((location) => [location.id, location]) ?? []);

  const openCount = alertsQuery.data?.items.filter((alert) => alert.status === 'OPEN').length ?? 0;
  const criticalCount = alertsQuery.data?.items.filter((alert) => alert.severity === 'CRITICAL' && alert.status !== 'RESOLVED').length ?? 0;

  return (
    <div>
      <PageHeader
        title="Alertas"
        eyebrow="Observabilidad"
        description="Alertas de demostración sobre sistemas, trabajos y almacenamiento. No representan incidentes reales ni activan notificaciones externas."
      />

      <div className="mb-6 grid gap-4 sm:grid-cols-3">
        <div className="card flex items-center gap-4 p-4"><span className="rounded-xl bg-warning/10 p-2.5 text-warning"><Bell className="h-5 w-5" aria-hidden="true" /></span><div><p className="text-xl font-semibold text-ink">{openCount}</p><p className="text-xs text-muted">Abiertas en esta página</p></div></div>
        <div className="card flex items-center gap-4 p-4"><span className="rounded-xl bg-danger/10 p-2.5 text-danger"><AlertTriangle className="h-5 w-5" aria-hidden="true" /></span><div><p className="text-xl font-semibold text-ink">{criticalCount}</p><p className="text-xs text-muted">Críticas visibles</p></div></div>
        <div className="card flex items-center gap-4 p-4"><span className="rounded-xl bg-info/10 p-2.5 text-info"><Info className="h-5 w-5" aria-hidden="true" /></span><div><p className="text-xl font-semibold text-ink">{alertsQuery.data?.total ?? 0}</p><p className="text-xs text-muted">Total filtrado</p></div></div>
      </div>

      <Notice tone="info" className="mb-6" title="Gestión local de alertas">
        La API permite reconocer y resolver alertas locales con evidencia. El cambio queda auditado en SQLite; no ejecuta runbooks ni contacta sistemas reales.
      </Notice>

      <Card>
        <div className="flex flex-col gap-3 border-b border-line p-4 sm:flex-row sm:items-center">
          <div className="flex flex-1 flex-col gap-3 sm:flex-row">
            <div className="sm:w-44">
              <label className="sr-only" htmlFor="alert-status">Estado</label>
              <SelectInput id="alert-status" value={status} onChange={(event) => { setStatus(event.target.value as AlertStatus | ''); setPage(1); }}>
                <option value="">Todos los estados</option>
                {ALERT_STATUSES.map((item) => <option key={item} value={item}>{enumLabel(item)}</option>)}
              </SelectInput>
            </div>
            <div className="sm:w-44">
              <label className="sr-only" htmlFor="alert-severity">Severidad</label>
              <SelectInput id="alert-severity" value={severity} onChange={(event) => { setSeverity(event.target.value as AlertSeverity | ''); setPage(1); }}>
                <option value="">Todas las severidades</option>
                {ALERT_SEVERITIES.map((item) => <option key={item} value={item}>{enumLabel(item)}</option>)}
              </SelectInput>
            </div>
          </div>
          <span className="text-xs text-muted">{alertsQuery.data?.total ?? 0} alertas</span>
        </div>

        {alertsQuery.isLoading ? <LoadingState /> : alertsQuery.isError ? (
          <ErrorState error={alertsQuery.error} onRetry={() => void alertsQuery.refetch()} />
        ) : alertsQuery.data?.items.length ? (
          <>
            <ul className="divide-y divide-line/70">
              {alertsQuery.data.items.map((alert) => {
                const system = alert.system_id ? systemsById.get(alert.system_id) : null;
                const storage = alert.storage_location_id ? storageById.get(alert.storage_location_id) : null;
                return (
                  <li key={alert.id}>
                    <Link to={`/alerts/${alert.id}`} className="flex gap-4 px-5 py-4 transition hover:bg-elevated/40">
                      <span className={`mt-1 flex h-9 w-9 shrink-0 items-center justify-center rounded-xl border ${statusTone(alert.severity) === 'danger' ? 'border-danger/20 bg-danger/10 text-danger' : statusTone(alert.severity) === 'warning' ? 'border-warning/20 bg-warning/10 text-warning' : 'border-info/20 bg-info/10 text-info'}`}>
                        <AlertTriangle className="h-4 w-4" aria-hidden="true" />
                      </span>
                      <div className="min-w-0 flex-1">
                        <div className="flex flex-wrap items-center gap-2">
                          <p className="text-sm font-semibold text-ink">{alert.title}</p>
                          <StatusBadge value={alert.severity} />
                          <StatusBadge value={alert.status} />
                        </div>
                        <p className="mt-1 line-clamp-2 text-xs leading-5 text-muted">{alert.message}</p>
                        <div className="mt-2 flex flex-wrap items-center gap-x-3 gap-y-1 text-[0.68rem] text-muted">
                          <Badge tone="neutral">{alert.category}</Badge>
                          {system ? <span>Sistema: {system.name}</span> : null}
                          {storage ? <span>Almacenamiento: {storage.name}</span> : null}
                          <span>{formatDateTime(alert.created_at)}</span>
                        </div>
                      </div>
                      <ChevronRight className="mt-2 h-4 w-4 shrink-0 text-muted" aria-hidden="true" />
                    </Link>
                  </li>
                );
              })}
            </ul>
            {alertsQuery.data ? <Pagination page={alertsQuery.data.page} pages={alertsQuery.data.pages} total={alertsQuery.data.total} pageSize={alertsQuery.data.page_size} onPageChange={setPage} /> : null}
          </>
        ) : (
          <EmptyState title="Sin alertas" description="No hay alertas que coincidan con los filtros. Esto no demuestra que el entorno esté sano." />
        )}
      </Card>
    </div>
  );
}
