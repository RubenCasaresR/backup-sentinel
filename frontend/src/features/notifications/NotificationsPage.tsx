import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { Bell, BellRing, CheckCheck, ChevronRight, MailOpen } from 'lucide-react';
import { useState } from 'react';
import { Link } from 'react-router-dom';
import { useApi } from '@/hooks/useApi';
import { useAuth } from '@/app/AuthProvider';
import { useDocumentTitle } from '@/hooks/useDocumentTitle';
import type { AlertSeverity, NotificationStatus } from '@/types/api';
import { ALERT_SEVERITIES, NOTIFICATION_STATUSES } from '@/types/api';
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

export function NotificationsPage() {
  useDocumentTitle('Notificaciones');
  const { api, mode } = useApi();
  const { hasPermission } = useAuth();
  const canWrite = hasPermission('notifications.write');
  const queryClient = useQueryClient();
  const [page, setPage] = useState(1);
  const [status, setStatus] = useState<NotificationStatus | ''>('UNREAD');
  const [severity, setSeverity] = useState<AlertSeverity | ''>('');
  const [readError, setReadError] = useState<string | null>(null);

  const query = useQuery({
    queryKey: ['notifications', mode, page, status, severity],
    queryFn: () =>
      api.listNotifications({
        page,
        page_size: 20,
        status: status || undefined,
        severity: severity || undefined,
      }),
  });

  const readMutation = useMutation({
    mutationFn: (id: string) => api.markNotificationRead(id),
    onMutate: () => setReadError(null),
    onSuccess: () => {
      void queryClient.invalidateQueries({ queryKey: ['notifications'] });
      void queryClient.invalidateQueries({ queryKey: ['monitoring'] });
      void queryClient.invalidateQueries({ queryKey: ['automation'] });
    },
    onError: () => setReadError('No fue posible marcar la notificación como leída.'),
  });

  const unreadVisible = query.data?.items.filter((notification) => notification.status === 'UNREAD').length ?? 0;

  return (
    <div>
      <PageHeader
        eyebrow="Observabilidad"
        title="Notificaciones"
        description="Bandeja local generada por alertas y comprobaciones. No se envían correos, SMS ni mensajes externos."
      />

      <Notice tone="info" className="mb-6" title="Solo almacenamiento local">
        Las notificaciones usan el canal IN_APP y el estado de entrega STORED_LOCAL. No existe integración de correo ni webhook; marcar como leída no modifica la alerta asociada.
      </Notice>

      <div className="mb-6 grid gap-4 sm:grid-cols-3">
        <div className="card flex items-center gap-4 p-4">
          <span className="rounded-xl bg-info/10 p-2.5 text-info"><Bell className="h-5 w-5" aria-hidden="true" /></span>
          <div><p className="text-xl font-semibold text-ink">{query.data?.total ?? 0}</p><p className="text-xs text-muted">Notificaciones filtradas</p></div>
        </div>
        <div className="card flex items-center gap-4 p-4">
          <span className="rounded-xl bg-warning/10 p-2.5 text-warning"><BellRing className="h-5 w-5" aria-hidden="true" /></span>
          <div><p className="text-xl font-semibold text-ink">{unreadVisible}</p><p className="text-xs text-muted">Sin leer en esta página</p></div>
        </div>
        <div className="card flex items-center gap-4 p-4">
          <span className="rounded-xl bg-success/10 p-2.5 text-success"><CheckCheck className="h-5 w-5" aria-hidden="true" /></span>
          <div><p className="text-xl font-semibold text-ink">{status === 'READ' ? query.data?.total ?? 0 : '—'}</p><p className="text-xs text-muted">Leídas con el filtro actual</p></div>
        </div>
      </div>

      {readError ? <Notice tone="danger" className="mb-6" title="No se actualizó la notificación">{readError}</Notice> : null}

      <Card>
        <div className="flex flex-col gap-3 border-b border-line p-4 sm:flex-row sm:items-center">
          <div className="flex flex-1 flex-col gap-3 sm:flex-row">
            <div className="sm:w-44">
              <label className="sr-only" htmlFor="notification-status">Estado</label>
              <SelectInput
                id="notification-status"
                value={status}
                onChange={(event) => {
                  setStatus(event.target.value as NotificationStatus | '');
                  setPage(1);
                }}
              >
                <option value="">Todas</option>
                {NOTIFICATION_STATUSES.map((item) => <option key={item} value={item}>{enumLabel(item)}</option>)}
              </SelectInput>
            </div>
            <div className="sm:w-44">
              <label className="sr-only" htmlFor="notification-severity">Severidad</label>
              <SelectInput
                id="notification-severity"
                value={severity}
                onChange={(event) => {
                  setSeverity(event.target.value as AlertSeverity | '');
                  setPage(1);
                }}
              >
                <option value="">Todas las severidades</option>
                {ALERT_SEVERITIES.map((item) => <option key={item} value={item}>{enumLabel(item)}</option>)}
              </SelectInput>
            </div>
          </div>
          <span className="text-xs text-muted">{query.data?.total ?? 0} notificaciones</span>
        </div>

        {query.isLoading ? <LoadingState /> : query.isError ? (
          <ErrorState error={query.error} onRetry={() => void query.refetch()} />
        ) : query.data?.items.length ? (
          <>
            <ul className="divide-y divide-line/70">
              {query.data.items.map((notification) => {
                const unread = notification.status === 'UNREAD';
                return (
                  <li key={notification.id} className={unread ? 'bg-elevated/20' : undefined}>
                    <div className="flex gap-4 px-5 py-4">
                      <span className={`mt-1 flex h-9 w-9 shrink-0 items-center justify-center rounded-xl border ${statusTone(notification.severity) === 'danger' ? 'border-danger/20 bg-danger/10 text-danger' : statusTone(notification.severity) === 'warning' ? 'border-warning/20 bg-warning/10 text-warning' : 'border-info/20 bg-info/10 text-info'}`}>
                        {unread ? <BellRing className="h-4 w-4" aria-hidden="true" /> : <MailOpen className="h-4 w-4" aria-hidden="true" />}
                      </span>
                      <div className="min-w-0 flex-1">
                        <div className="flex flex-wrap items-center gap-2">
                          <p className={`text-sm ${unread ? 'font-semibold text-ink' : 'font-medium text-muted'}`}>{notification.title}</p>
                          <StatusBadge value={notification.severity} />
                          <StatusBadge value={notification.status} />
                          <Badge tone="neutral">{notification.channel}</Badge>
                        </div>
                        <p className="mt-1 text-xs leading-5 text-muted">{notification.message}</p>
                        <div className="mt-2 flex flex-wrap items-center gap-3 text-[0.68rem] text-muted">
                          <span>{formatDateTime(notification.created_at)}</span>
                          <span>{notification.delivery_status}</span>
                          {notification.alert_id ? (
                            <Link to={`/alerts/${notification.alert_id}`} className="link inline-flex items-center gap-0.5">
                              Ver alerta <ChevronRight className="h-3 w-3" aria-hidden="true" />
                            </Link>
                          ) : null}
                        </div>
                      </div>
                      <div className="shrink-0">
                        {unread ? (
                          canWrite ? (
                            <button
                              type="button"
                              className="btn-secondary whitespace-nowrap px-3 py-1.5 text-xs"
                              disabled={readMutation.isPending}
                              onClick={() => readMutation.mutate(notification.id)}
                            >
                              Marcar leída
                            </button>
                          ) : null
                        ) : (
                          <span className="text-[0.68rem] text-muted">Leída {formatDateTime(notification.read_at)}</span>
                        )}
                      </div>
                    </div>
                  </li>
                );
              })}
            </ul>
            {query.data ? <Pagination page={query.data.page} pages={query.data.pages} total={query.data.total} pageSize={query.data.page_size} onPageChange={setPage} /> : null}
          </>
        ) : (
          <EmptyState title="Sin notificaciones" description="No hay notificaciones que coincidan con el filtro. Esto no demuestra que no existan alertas." />
        )}
      </Card>
    </div>
  );
}
