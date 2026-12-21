import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { Activity, KeyRound, LogIn, MonitorSmartphone, ShieldAlert, ShieldCheck, Users } from 'lucide-react';
import { ApiError } from '@/api/client';
import { useApi } from '@/hooks/useApi';
import { useAuth } from '@/app/AuthProvider';
import { useDocumentTitle } from '@/hooks/useDocumentTitle';
import { enumLabel } from '@/lib/status';
import { formatDateTime } from '@/lib/format';
import { PageHeader } from '@/components/ui/PageHeader';
import { Card, CardBody, CardHeader } from '@/components/ui/Card';
import { Badge, StatusBadge } from '@/components/ui/Badge';
import { StatCard } from '@/components/ui/StatCard';
import { Notice } from '@/components/ui/Notice';
import { LoadingState } from '@/components/ui/LoadingState';
import { ErrorState } from '@/components/ui/ErrorState';
import { EmptyState } from '@/components/ui/EmptyState';

export function SecurityPage() {
  useDocumentTitle('Centro de seguridad');
  const { api, mode } = useApi();
  const { user: currentUser, logout, hasPermission } = useAuth();
  const canRevoke = hasPermission('sessions.revoke');
  const queryClient = useQueryClient();

  const summaryQuery = useQuery({
    queryKey: ['security', mode, 'summary'],
    queryFn: () => api.getSecuritySummary(),
    staleTime: 15_000,
  });
  const sessionsQuery = useQuery({
    queryKey: ['security', mode, 'sessions'],
    queryFn: () => api.listSecuritySessions({ page: 1, page_size: 50 }),
  });
  const eventsQuery = useQuery({
    queryKey: ['security', mode, 'events'],
    queryFn: () => api.listSecurityEvents(50),
    staleTime: 15_000,
  });

  const revokeMutation = useMutation({
    mutationFn: (id: string) => api.revokeSecuritySession(id),
    onSuccess: () => {
      void queryClient.invalidateQueries({ queryKey: ['security'] });
    },
  });

  const summary = summaryQuery.data;

  return (
    <div>
      <PageHeader
        eyebrow="Autenticación y control"
        title="Centro de seguridad"
        description="Resumen de identidades, sesiones, intentos de acceso y eventos de seguridad. Las operaciones reales continúan bloqueadas."
        actions={<Badge tone="danger"><ShieldAlert className="h-3.5 w-3.5" aria-hidden="true" />Solo simulación</Badge>}
      />

      <Notice tone="warning" className="mb-6" title="Aprobación no equivale a ejecución">
        Backup Sentinel registra aprobaciones y auditoría, pero no incluye un endpoint para ejecutar restauraciones, borrados, replicación o limpieza remota real.
      </Notice>

      {summaryQuery.isLoading ? <LoadingState /> : summaryQuery.isError ? (
        <ErrorState error={summaryQuery.error} onRetry={() => void summaryQuery.refetch()} />
      ) : summary ? (
        <div className="grid gap-4 sm:grid-cols-2 xl:grid-cols-4">
          <StatCard label="Usuarios activos" value={summary.users_active} hint={`${summary.users_total} cuentas · ${summary.users_locked} bloqueadas`} icon={Users} tone="accent" />
          <StatCard label="Sesiones activas" value={summary.sessions_active} hint="Sesiones administrativas vigentes" icon={MonitorSmartphone} tone="info" />
          <StatCard label="Accesos correctos" value={summary.successful_logins_24h} hint={`${summary.failed_logins_24h} intentos fallidos en 24 h`} icon={LogIn} tone="success" />
          <StatCard label="Aprobaciones pendientes" value={summary.pending_approvals} hint="Nunca habilitan ejecución real" icon={KeyRound} tone="warning" />
        </div>
      ) : null}

      <div className="mt-6 grid gap-6 xl:grid-cols-5">
        <Card className="xl:col-span-3">
          <CardHeader
            title="Sesiones administrativas"
            description="Tokens opacos con hash en servidor; cookies HttpOnly y CSRF de doble envío."
            action={sessionsQuery.data ? <Badge tone="neutral">{sessionsQuery.data.total} sesiones</Badge> : null}
          />
          {sessionsQuery.isLoading ? <LoadingState /> : sessionsQuery.isError ? (
            <ErrorState error={sessionsQuery.error} onRetry={() => void sessionsQuery.refetch()} />
          ) : sessionsQuery.data?.items.length ? (
            <div className="table-shell">
              <table className="data-table min-w-[760px]">
                <thead><tr><th>Usuario</th><th>Estado</th><th>Creada</th><th>Última actividad</th><th>Expira</th><th aria-label="Acciones" /></tr></thead>
                <tbody>
                  {sessionsQuery.data.items.map((session) => (
                    <tr key={session.id}>
                      <td>
                        <div className="flex items-center gap-2">
                          <span className="font-medium text-ink">{session.username}</span>
                          {session.current ? <Badge tone="accent">Actual</Badge> : null}
                        </div>
                        <p className="mono mt-0.5 text-[0.62rem] text-muted">{session.id}</p>
                      </td>
                      <td><StatusBadge value={session.status} /></td>
                      <td className="whitespace-nowrap text-xs text-muted">{formatDateTime(session.created_at)}</td>
                      <td className="whitespace-nowrap text-xs text-muted">{formatDateTime(session.last_seen_at)}</td>
                      <td className="whitespace-nowrap text-xs text-muted">{formatDateTime(session.expires_at)}</td>
                      <td className="text-right">
                        {session.status === 'ACTIVE' ? (
                          session.current ? (
                            <button
                              type="button"
                              className="btn-secondary !px-2.5 !py-1.5 text-xs"
                              onClick={() => {
                                if (window.confirm('¿Cerrar tu sesión actual?')) void logout();
                              }}
                            >
                              Cerrar sesión
                            </button>
                          ) : canRevoke ? (
                            <button
                              type="button"
                              className="btn-secondary !px-2.5 !py-1.5 text-xs"
                              disabled={revokeMutation.isPending}
                              onClick={() => revokeMutation.mutate(session.id)}
                            >
                              Revocar
                            </button>
                          ) : null
                        ) : <span className="text-xs text-muted">{session.revoke_reason ?? '—'}</span>}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          ) : (
            <EmptyState title="Sin sesiones" description="No hay sesiones administrativas registradas." />
          )}
          {revokeMutation.isError ? (
            <div className="border-t border-line p-4">
              <Notice tone="danger">{revokeMutation.error instanceof ApiError ? revokeMutation.error.message : 'No fue posible revocar la sesión.'}</Notice>
            </div>
          ) : null}
        </Card>

        <Card className="xl:col-span-2">
          <CardHeader title="Eventos recientes" description="Logins, bloqueos y acciones sensibles registradas por el backend." action={<Activity className="h-4 w-4 text-muted" aria-hidden="true" />} />
          {eventsQuery.isLoading ? <LoadingState /> : eventsQuery.isError ? (
            <ErrorState error={eventsQuery.error} onRetry={() => void eventsQuery.refetch()} />
          ) : eventsQuery.data?.length ? (
            <ul className="divide-y divide-line">
              {eventsQuery.data.map((event) => (
                <li key={event.id} className="px-5 py-3">
                  <div className="flex items-start justify-between gap-3">
                    <div className="min-w-0">
                      <p className="truncate text-sm font-medium text-ink">{event.action}</p>
                      <p className="mt-0.5 truncate text-xs text-muted">{event.actor || 'sistema'} · {event.category}</p>
                    </div>
                    <StatusBadge value={event.outcome} />
                  </div>
                  <p className="mt-1 text-[0.68rem] text-muted">{formatDateTime(event.occurred_at)}</p>
                </li>
              ))}
            </ul>
          ) : (
            <EmptyState title="Sin eventos" description="No hay eventos de seguridad disponibles." />
          )}
        </Card>
      </div>

      {summary ? (
        <Card className="mt-6">
          <CardBody className="flex flex-wrap items-center gap-3 text-xs text-muted">
            <ShieldCheck className="h-4 w-4 text-success" aria-hidden="true" />
            <span>{enumLabel(currentUser?.status)} · {currentUser?.roles.join(', ')}</span>
            <span className="text-line">|</span>
            <span>Operaciones reales: <strong className="text-danger">deshabilitadas</strong></span>
            <span className="text-line">|</span>
            <span>Eventos de auditoría 24 h: {summary.audit_events_24h}</span>
            <span className="text-line">|</span>
            <span>Generado {formatDateTime(summary.generated_at)}</span>
          </CardBody>
        </Card>
      ) : null}
    </div>
  );
}
