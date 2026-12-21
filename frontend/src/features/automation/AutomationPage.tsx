import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import {
  AlertTriangle,
  CalendarClock,
  CheckCircle2,
  Clock3,
  ListChecks,
  Play,
  Plus,
  RefreshCw,
  TimerReset,
  Workflow,
} from 'lucide-react';
import { useState } from 'react';
import { ApiError } from '@/api/client';
import { useApi } from '@/hooks/useApi';
import { useAuth } from '@/app/AuthProvider';
import { useDocumentTitle } from '@/hooks/useDocumentTitle';
import type { BackupSchedule } from '@/types/api';
import { enumLabel } from '@/lib/status';
import { formatDateTime, formatRelative, shortId } from '@/lib/format';
import { PageHeader } from '@/components/ui/PageHeader';
import { Card, CardHeader } from '@/components/ui/Card';
import { Badge, StatusBadge } from '@/components/ui/Badge';
import { Notice } from '@/components/ui/Notice';
import { LoadingState } from '@/components/ui/LoadingState';
import { ErrorState } from '@/components/ui/ErrorState';
import { EmptyState } from '@/components/ui/EmptyState';
import { ScheduleFormModal } from '@/features/automation/ScheduleForm';

function scheduleTiming(schedule: BackupSchedule): string {
  if (schedule.kind === 'MANUAL') return 'Solo manual';
  if (schedule.kind === 'INTERVAL') return `Cada ${schedule.interval_minutes ?? '—'} min`;
  const days = ['lunes', 'martes', 'miércoles', 'jueves', 'viernes', 'sábado', 'domingo'];
  if (schedule.kind === 'WEEKLY') return `${days[schedule.weekday ?? 0] ?? '—'} ${schedule.local_time ?? ''}`.trim();
  if (schedule.kind === 'MONTHLY') return `Día ${schedule.day_of_month ?? '—'} · ${schedule.local_time ?? ''}`.trim();
  return schedule.local_time ?? '—';
}

export function AutomationPage() {
  useDocumentTitle('Automatización');
  const { api, mode } = useApi();
  const { hasPermission } = useAuth();
  const canWrite = hasPermission('automation.write');
  const canRun = hasPermission('automation.run');
  const queryClient = useQueryClient();
  const [createOpen, setCreateOpen] = useState(false);
  const [runError, setRunError] = useState<string | null>(null);

  const summaryQuery = useQuery({
    queryKey: ['automation', mode, 'summary'],
    queryFn: () => api.getAutomationSummary(),
  });
  const schedulesQuery = useQuery({
    queryKey: ['schedules', mode, 'automation-page'],
    queryFn: () => api.listSchedules({ page: 1, page_size: 50 }),
  });
  const upcomingQuery = useQuery({
    queryKey: ['schedules', mode, 'upcoming'],
    queryFn: () => api.listUpcomingSchedules(8),
  });
  const historyQuery = useQuery({
    queryKey: ['automation', mode, 'history'],
    queryFn: () => api.listAutomationHistory({ page: 1, page_size: 8 }),
  });
  const jobsQuery = useQuery({
    queryKey: ['automation', mode, 'jobs'],
    queryFn: () => api.listAutomationJobs({ page: 1, page_size: 10 }),
  });
  const systemsQuery = useQuery({
    queryKey: ['systems', mode, 'automation-names'],
    queryFn: () => api.listSystems({ page: 1, page_size: 100 }),
  });
  const systemNames = new Map(systemsQuery.data?.items.map((system) => [system.id, system.name]) ?? []);
  const summary = summaryQuery.data;

  const runMutation = useMutation({
    mutationFn: () => api.runAutomationOnce(),
    onMutate: () => setRunError(null),
    onSuccess: () => {
      void queryClient.invalidateQueries({ queryKey: ['automation'] });
      void queryClient.invalidateQueries({ queryKey: ['schedules'] });
      void queryClient.invalidateQueries({ queryKey: ['alerts'] });
      void queryClient.invalidateQueries({ queryKey: ['notifications'] });
      void queryClient.invalidateQueries({ queryKey: ['dashboard'] });
    },
    onError: (error) => setRunError(error instanceof ApiError ? error.message : 'No fue posible ejecutar el tick manual.'),
  });

  const toggleMutation = useMutation({
    mutationFn: ({ id, enabled }: { id: string; enabled: boolean }) => api.updateSchedule(id, { enabled }),
    onSuccess: () => {
      void queryClient.invalidateQueries({ queryKey: ['schedules'] });
      void queryClient.invalidateQueries({ queryKey: ['automation'] });
    },
  });

  return (
    <div>
      <PageHeader
        eyebrow="Protección"
        title="Automatización"
        description="Schedules persistidos, cola con leasing y ejecución manual de ticks. No hay daemon ni trabajos en segundo plano."
        actions={
          <>
            {canWrite ? (
              <button type="button" className="btn-secondary" onClick={() => setCreateOpen(true)}>
                <Plus className="h-4 w-4" aria-hidden="true" />Nuevo schedule
              </button>
            ) : null}
            {canRun ? (
              <button type="button" className="btn-primary" onClick={() => runMutation.mutate()} disabled={runMutation.isPending}>
                <Play className="h-4 w-4" aria-hidden="true" />{runMutation.isPending ? 'Ejecutando…' : 'Ejecutar tick'}
              </button>
            ) : null}
          </>
        }
      />

      <Notice tone="warning" className="mb-6" title="Automatización simulada y de un solo proceso">
        Los schedules se evalúan solo al pulsar «Ejecutar tick». La cola recupera leases vencidos, pero ninguna tarea contacta sistemas reales ni ejecuta respaldos reales.
      </Notice>

      {runError ? <Notice tone="danger" className="mb-6" title="El tick falló">{runError}</Notice> : null}
      {runMutation.data ? (
        <Notice tone={runMutation.data.processed > 0 ? 'success' : 'info'} className="mb-6" title="Resultado del tick manual">
          Programados vencidos: {runMutation.data.due_schedules} · Encolados: {runMutation.data.enqueued} · Procesados: {runMutation.data.processed}
          {runMutation.data.result ? ` · Resultado: ${runMutation.data.result}` : ''}
        </Notice>
      ) : null}

      {summaryQuery.isLoading ? <LoadingState rows={3} /> : summaryQuery.isError ? (
        <Card className="mb-6"><ErrorState error={summaryQuery.error} onRetry={() => void summaryQuery.refetch()} /></Card>
      ) : summary ? (
        <div className="mb-6 grid gap-4 sm:grid-cols-2 xl:grid-cols-4">
          <div className="card flex items-center gap-4 p-4">
            <span className="rounded-xl bg-info/10 p-2.5 text-info"><CalendarClock className="h-5 w-5" aria-hidden="true" /></span>
            <div><p className="text-xl font-semibold text-ink">{summary.schedules_enabled}</p><p className="text-xs text-muted">Schedules habilitados</p></div>
          </div>
          <div className="card flex items-center gap-4 p-4">
            <span className="rounded-xl bg-warning/10 p-2.5 text-warning"><Clock3 className="h-5 w-5" aria-hidden="true" /></span>
            <div><p className="text-xl font-semibold text-ink">{summary.schedules_due}</p><p className="text-xs text-muted">Vencidos sin tick</p></div>
          </div>
          <div className="card flex items-center gap-4 p-4">
            <span className="rounded-xl bg-accent/10 p-2.5 text-accent"><ListChecks className="h-5 w-5" aria-hidden="true" /></span>
            <div><p className="text-xl font-semibold text-ink">{summary.queue_queued + summary.queue_running}</p><p className="text-xs text-muted">En cola o ejecutando</p></div>
          </div>
          <div className="card flex items-center gap-4 p-4">
            <span className="rounded-xl bg-success/10 p-2.5 text-success"><CheckCircle2 className="h-5 w-5" aria-hidden="true" /></span>
            <div><p className="text-xl font-semibold text-ink">{summary.occurrences_completed}</p><p className="text-xs text-muted">Ocurrencias completadas</p></div>
          </div>
        </div>
      ) : null}

      <div className="mb-6 grid gap-6 xl:grid-cols-2">
        <Card>
          <CardHeader title="Próximas ejecuciones" description="Calculadas por el backend desde la definición persistida." action={<TimerReset className="h-4 w-4 text-muted" aria-hidden="true" />} />
          {upcomingQuery.isLoading ? <LoadingState rows={4} /> : upcomingQuery.isError ? (
            <ErrorState error={upcomingQuery.error} onRetry={() => void upcomingQuery.refetch()} />
          ) : upcomingQuery.data?.length ? (
            <ul className="divide-y divide-line/70">
              {upcomingQuery.data.map((schedule) => (
                <li key={schedule.id} className="flex items-center justify-between gap-4 px-5 py-3.5">
                  <div className="min-w-0">
                    <p className="truncate text-sm font-medium text-ink">{schedule.name}</p>
                    <p className="mt-0.5 text-xs text-muted">{scheduleTiming(schedule)} · {schedule.timezone}</p>
                  </div>
                  <div className="shrink-0 text-right">
                    <p className="text-xs font-medium text-ink">{formatRelative(schedule.next_run_at)}</p>
                    <p className="mt-0.5 text-[0.68rem] text-muted">{formatDateTime(schedule.next_run_at)}</p>
                  </div>
                </li>
              ))}
            </ul>
          ) : (
            <EmptyState title="Sin próximas ejecuciones" description="No hay schedules habilitados con una fecha futura." />
          )}
        </Card>

        <Card>
          <CardHeader title="Últimas ocurrencias" description="Historial persistido de evaluaciones de schedule." action={<RefreshCw className="h-4 w-4 text-muted" aria-hidden="true" />} />
          {historyQuery.isLoading ? <LoadingState rows={4} /> : historyQuery.isError ? (
            <ErrorState error={historyQuery.error} onRetry={() => void historyQuery.refetch()} />
          ) : historyQuery.data?.items.length ? (
            <ul className="divide-y divide-line/70">
              {historyQuery.data.items.map((item) => (
                <li key={item.occurrence_id} className="px-5 py-3.5">
                  <div className="flex flex-wrap items-center gap-2">
                    <p className="text-sm font-medium text-ink">{item.schedule_name}</p>
                    <StatusBadge value={item.occurrence_status} />
                    {item.recovered ? <Badge tone="info">Recuperada</Badge> : null}
                  </div>
                  <p className="mt-1 text-xs text-muted">
                    {enumLabel(item.task_type)} · programada {formatDateTime(item.scheduled_for)} · intentos {item.attempt_count}
                    {item.result ? ` · ${item.result}` : ''}
                  </p>
                </li>
              ))}
            </ul>
          ) : (
            <EmptyState title="Sin ocurrencias" description="Todavía no se ha evaluado ningún schedule." />
          )}
        </Card>
      </div>

      <Card className="mb-6">
        <CardHeader
          title="Schedules"
          description="La habilitación y el tipo se guardan en la base local. Los cambios no inician ejecuciones inmediatas."
          action={<Badge tone="info">{schedulesQuery.data?.total ?? 0}</Badge>}
        />
        {schedulesQuery.isLoading ? <LoadingState /> : schedulesQuery.isError ? (
          <ErrorState error={schedulesQuery.error} onRetry={() => void schedulesQuery.refetch()} />
        ) : schedulesQuery.data?.items.length ? (
          <div className="table-shell">
            <table className="data-table min-w-[960px]">
              <thead><tr><th>Schedule</th><th>Sistema</th><th>Cadencia</th><th>Tarea</th><th>Próximo</th><th>Estado</th><th>Último</th><th aria-label="Acciones" /></tr></thead>
              <tbody>
                {schedulesQuery.data.items.map((schedule) => (
                  <tr key={schedule.id}>
                    <td>
                      <p className="font-semibold text-ink">{schedule.name}</p>
                      <p className="mono mt-0.5 text-[0.68rem] text-muted">{shortId(schedule.id, 12)}</p>
                    </td>
                    <td className="max-w-40 truncate text-muted">{systemNames.get(schedule.system_id) ?? shortId(schedule.system_id)}</td>
                    <td><p className="text-ink">{enumLabel(schedule.kind)}</p><p className="mt-0.5 text-[0.68rem] text-muted">{scheduleTiming(schedule)} · {schedule.timezone}</p></td>
                    <td>{enumLabel(schedule.task_type)}</td>
                    <td className="whitespace-nowrap text-muted">{schedule.next_run_at ? formatDateTime(schedule.next_run_at) : '—'}</td>
                    <td><StatusBadge value={schedule.enabled ? 'ACTIVE' : 'DISABLED'} /></td>
                    <td className="whitespace-nowrap text-muted">{formatDateTime(schedule.last_run_at)}</td>
                    <td>
                      {canWrite ? (
                        <button
                          type="button"
                          className="btn-secondary"
                          disabled={toggleMutation.isPending}
                          onClick={() => toggleMutation.mutate({ id: schedule.id, enabled: !schedule.enabled })}
                        >
                          {schedule.enabled ? 'Deshabilitar' : 'Habilitar'}
                        </button>
                      ) : null}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        ) : (
          <EmptyState title="Sin schedules" description="Crea un schedule para que el tick manual pueda evaluarlo." action={canWrite ? <button type="button" className="btn-primary" onClick={() => setCreateOpen(true)}>Nuevo schedule</button> : undefined} />
        )}
      </Card>

      <Card>
        <CardHeader
          title="Cola de trabajos"
          description="Orden por prioridad y disponibilidad. Los estados DEAD_LETTER no se reintentan."
          action={<Workflow className="h-4 w-4 text-muted" aria-hidden="true" />}
        />
        {jobsQuery.isLoading ? <LoadingState /> : jobsQuery.isError ? (
          <ErrorState error={jobsQuery.error} onRetry={() => void jobsQuery.refetch()} />
        ) : jobsQuery.data?.items.length ? (
          <div className="table-shell">
            <table className="data-table min-w-[920px]">
              <thead><tr><th>Trabajo</th><th>Tarea</th><th>Estado</th><th>Prioridad</th><th>Intentos</th><th>Recuperaciones</th><th>Disponible</th><th>Último error</th></tr></thead>
              <tbody>
                {jobsQuery.data.items.map((job) => (
                  <tr key={job.id}>
                    <td><span className="mono text-xs text-ink">{shortId(job.id, 12)}</span><p className="mt-0.5 text-[0.68rem] text-muted">{job.is_simulated ? 'Simulado' : 'Real'}</p></td>
                    <td>{enumLabel(job.task_type)}</td>
                    <td><StatusBadge value={job.status} /></td>
                    <td><Badge tone={job.priority >= 80 ? 'warning' : 'neutral'}>{job.priority}</Badge></td>
                    <td className="text-muted">{job.attempts}/{job.max_attempts}</td>
                    <td className="text-muted">{job.recovery_count}</td>
                    <td className="whitespace-nowrap text-muted">{formatDateTime(job.available_at)}</td>
                    <td className="max-w-64 truncate text-muted" title={job.last_error ?? undefined}>{job.last_error ?? job.last_error_code ?? '—'}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        ) : (
          <EmptyState title="Cola vacía" description="No hay trabajos persistidos para mostrar." />
        )}
      </Card>

      <div className="mt-6 flex items-start gap-3 rounded-xl border border-line bg-elevated/30 px-4 py-3 text-xs leading-5 text-muted">
        <AlertTriangle className="mt-0.5 h-4 w-4 shrink-0 text-warning" aria-hidden="true" />
        <p>El tick manual no demuestra que la automatización esté operativa en producción. Faltan daemon, bloqueo distribuido, autenticación y validación con motores reales.</p>
      </div>

      <ScheduleFormModal open={createOpen} onClose={() => setCreateOpen(false)} />
    </div>
  );
}
