import { useQuery } from '@tanstack/react-query';
import {
  Activity,
  AlertTriangle,
  Archive,
  ArrowUpRight,
  Bell,
  Clock3,
  Gauge,
  HardDrive,
  RefreshCw,
  Server,
  ShieldCheck,
} from 'lucide-react';
import { Link } from 'react-router-dom';
import { useApi } from '@/hooks/useApi';
import { useDocumentTitle } from '@/hooks/useDocumentTitle';
import { PageHeader } from '@/components/ui/PageHeader';
import { Notice } from '@/components/ui/Notice';
import { StatCard } from '@/components/ui/StatCard';
import { Card, CardBody, CardHeader } from '@/components/ui/Card';
import { StatusBadge, Badge } from '@/components/ui/Badge';
import { ErrorState } from '@/components/ui/ErrorState';
import { LoadingState } from '@/components/ui/LoadingState';
import { Progress } from '@/components/ui/Progress';
import { EmptyState } from '@/components/ui/EmptyState';
import { BackupTrendChart, ResultDonut, type DonutDatum } from '@/components/charts/DashboardCharts';
import { enumLabel, statusTone } from '@/lib/status';
import { formatBytes, formatDateTime, formatNumber, formatRelative, shortId } from '@/lib/format';

const STATUS_COLORS: Record<string, string> = {
  COMPLETED: 'rgb(var(--color-success))',
  RUNNING: 'rgb(var(--color-info))',
  QUEUED: 'rgb(var(--color-warning))',
  FAILED: 'rgb(var(--color-danger))',
  BLOCKED: 'rgb(var(--color-danger))',
  REQUESTED: 'rgb(var(--color-accent))',
};

export function DashboardPage() {
  useDocumentTitle('Dashboard');
  const { api, mode } = useApi();
  const summaryQuery = useQuery({
    queryKey: ['dashboard', mode],
    queryFn: () => api.getDashboard(),
  });
  const backupsQuery = useQuery({
    queryKey: ['backups', mode, 'dashboard-total'],
    queryFn: () => api.listBackups({ page: 1, page_size: 1 }),
  });
  const alertsQuery = useQuery({
    queryKey: ['alerts', mode, 'dashboard-open'],
    queryFn: () => api.listAlerts({ page: 1, page_size: 5, status: 'OPEN' }),
  });

  const summary = summaryQuery.data;
  const resultData: DonutDatum[] = summary
    ? Object.entries(
        summary.recent_executions.reduce<Record<string, number>>((accumulator, execution) => {
          accumulator[execution.status] = (accumulator[execution.status] ?? 0) + 1;
          return accumulator;
        }, {}),
      ).map(([status, count]) => ({
        name: enumLabel(status),
        value: count,
        color: STATUS_COLORS[status] ?? 'rgb(var(--color-muted))',
      }))
    : [];

  const usage =
    summary?.storage.configured_capacity_bytes && summary.storage.used_bytes !== null
      ? (summary.storage.used_bytes / summary.storage.configured_capacity_bytes) * 100
      : null;

  return (
    <div>
      <PageHeader
        eyebrow="Centro de control"
        title="Estado de la protección"
        description="Una vista consolidada de los sistemas administrados, la actividad simulada y la capacidad declarada. Ningún dato representa una operación real."
        actions={
          <button
            type="button"
            className="btn-secondary"
            onClick={() => {
              void summaryQuery.refetch();
              void backupsQuery.refetch();
              void alertsQuery.refetch();
            }}
            disabled={summaryQuery.isFetching}
          >
            <RefreshCw className={summaryQuery.isFetching ? 'h-4 w-4 animate-spin' : 'h-4 w-4'} aria-hidden="true" />
            Actualizar
          </button>
        }
      />

      <Notice tone="info" className="mb-6" title="Entorno de demostración">
        {summary?.notes[0] ?? 'Los datos y resultados son simulados; no se conectan servidores ni almacenamiento real.'}{' '}
        <span className="font-medium">Modo {mode === 'mock' ? 'MOCK' : 'LOCAL DEMO'}.</span>
      </Notice>

      {summaryQuery.isLoading ? (
        <LoadingState rows={8} />
      ) : summaryQuery.isError || !summary ? (
        <Card>
          <ErrorState error={summaryQuery.error} onRetry={() => void summaryQuery.refetch()} />
        </Card>
      ) : (
        <div className="space-y-6">
          <div className="grid gap-4 sm:grid-cols-2 xl:grid-cols-4">
            <StatCard
              label="Sistemas activos"
              value={`${summary.systems_active}/${summary.systems_total}`}
              hint={`${summary.systems_without_recent_backup_count} sin respaldo verificado reciente`}
              icon={Server}
              tone="accent"
              footer={<Link to="/systems" className="link text-xs">Revisar sistemas</Link>}
            />
            <StatCard
              label="Respaldos verificados"
              value={formatNumber(summary.verified_backups)}
              hint={`${summary.pending_verification} pendientes de verificación`}
              icon={ShieldCheck}
              tone="success"
              footer={<Link to="/backups" className="link text-xs">Abrir catálogo</Link>}
            />
            <StatCard
              label="Respaldos catalogados"
              value={formatNumber(backupsQuery.data?.total ?? null)}
              hint="Artefactos visibles en el catálogo local"
              icon={Archive}
              tone="info"
              footer={<Link to="/backups" className="link text-xs">Ver respaldos</Link>}
            />
            <StatCard
              label="Trabajos pendientes"
              value={formatNumber(summary.pending_jobs)}
              hint={`${summary.failed_jobs} trabajos fallidos`}
              icon={Clock3}
              tone="warning"
              footer={<Link to="/jobs" className="link text-xs">Ver cola de trabajos</Link>}
            />
            <StatCard
              label="Alertas abiertas"
              value={formatNumber(summary.open_alerts)}
              hint="Alertas locales que requieren revisión"
              icon={Bell}
              tone={summary.open_alerts > 0 ? 'danger' : 'success'}
              footer={<Link to="/alerts" className="link text-xs">Revisar alertas</Link>}
            />
            <StatCard
              label="Capacidad configurada"
              value={formatBytes(summary.storage.configured_capacity_bytes)}
              hint={summary.storage.capacity_verified ? 'Capacidad verificada' : 'Capacidad declarada, no medida'}
              icon={HardDrive}
              tone="accent"
            />
            <StatCard
              label="Capacidad disponible"
              value={formatBytes(summary.storage.available_bytes)}
              hint="Calculada con datos simulados/configurados"
              icon={Gauge}
              tone="info"
            />
            <StatCard
              label="Espacio utilizado"
              value={formatBytes(summary.storage.used_bytes)}
              hint={`${formatBytes(summary.storage.verified_bytes)} en respaldos verificados`}
              icon={AlertTriangle}
              tone="warning"
              footer={<Progress value={usage} showValue label="Uso total" />}
            />
          </div>

          <div className="grid gap-6 xl:grid-cols-[minmax(0,1.55fr)_minmax(320px,0.75fr)]">
            <Card>
              <CardHeader
                title="Actividad de respaldos"
                description="Trabajos completados y artefactos creados durante los últimos siete días."
                action={<Badge tone="info">Simulado</Badge>}
              />
              <CardBody>
                <BackupTrendChart data={summary.trends} />
              </CardBody>
            </Card>
            <Card>
              <CardHeader
                title="Consumo de almacenamiento"
                description={summary.storage.note}
              />
              <CardBody className="space-y-5">
                <div className="flex items-end justify-between gap-4">
                  <div>
                    <p className="text-3xl font-semibold text-ink">{formatBytes(summary.storage.used_bytes)}</p>
                    <p className="mt-1 text-xs text-muted">de {formatBytes(summary.storage.configured_capacity_bytes)} configurados</p>
                  </div>
                  <Badge tone={summary.storage.capacity_verified ? 'success' : 'warning'}>
                    {summary.storage.capacity_verified ? 'Verificada' : 'No medida'}
                  </Badge>
                </div>
                <Progress value={usage} showValue label="Uso de capacidad" />
                <div className="grid grid-cols-2 gap-3 border-t border-line pt-4 text-sm">
                  <div>
                    <p className="text-xs text-muted">Disponible</p>
                    <p className="mt-1 font-semibold text-ink">{formatBytes(summary.storage.available_bytes)}</p>
                  </div>
                  <div>
                    <p className="text-xs text-muted">Verificado</p>
                    <p className="mt-1 font-semibold text-ink">{formatBytes(summary.storage.verified_bytes)}</p>
                  </div>
                </div>
                <Link to="/storage" className="link inline-flex items-center gap-1 text-xs">
                  Administrar almacenamiento <ArrowUpRight className="h-3.5 w-3.5" aria-hidden="true" />
                </Link>
              </CardBody>
            </Card>
          </div>

          <div className="grid gap-6 xl:grid-cols-3">
            <Card>
              <CardHeader title="Distribución de resultados" description="Estados observados en las ejecuciones recientes." />
              <CardBody>
                {resultData.length ? <ResultDonut data={resultData} totalLabel="ejecuciones" /> : <EmptyState title="Sin ejecuciones recientes" />}
              </CardBody>
            </Card>

            <Card className="xl:col-span-2">
              <CardHeader
                title="Sistemas que requieren atención"
                description="Sistemas activos sin un respaldo verificado en los últimos siete días."
                action={<Badge tone={summary.systems_without_recent_backup_count ? 'warning' : 'success'}>{summary.systems_without_recent_backup_count}</Badge>}
              />
              {summary.systems_without_recent_backup.length ? (
                <div className="divide-y divide-line/70">
                  {summary.systems_without_recent_backup.map((system) => (
                    <div key={system.id} className="flex flex-wrap items-center justify-between gap-3 px-5 py-3.5">
                      <div className="min-w-0">
                        <Link to={`/systems/${system.id}`} className="text-sm font-semibold text-ink hover:text-accent">
                          {system.name}
                        </Link>
                        <p className="mt-0.5 text-xs text-muted">
                          Último respaldo verificado: {system.last_verified_backup_at ? formatRelative(system.last_verified_backup_at) : 'sin registro'}
                        </p>
                      </div>
                      <StatusBadge value={system.last_verified_backup_at ? 'STALE' : 'MISSING'} />
                    </div>
                  ))}
                </div>
              ) : (
                <EmptyState title="Sin pendientes críticos" description="Todos los sistemas activos tienen actividad reciente en los datos demo." />
              )}
            </Card>
          </div>

          <div className="grid gap-6 xl:grid-cols-[minmax(0,1.45fr)_minmax(320px,0.8fr)]">
            <Card>
              <CardHeader
                title="Últimos trabajos"
                description="Ejecuciones simuladas más recientes registradas por la API."
                action={<Link to="/jobs" className="link text-xs">Ver todos</Link>}
              />
              <div className="table-shell">
                <table className="data-table min-w-[680px]">
                  <thead>
                    <tr>
                      <th>Sistema</th>
                      <th>Tipo</th>
                      <th>Estado</th>
                      <th>Solicitado</th>
                    </tr>
                  </thead>
                  <tbody>
                    {summary.recent_executions.map((execution) => (
                      <tr key={execution.id}>
                        <td>
                          <Link to={`/jobs/${execution.id}`} className="font-medium text-ink hover:text-accent">
                            {execution.system_name}
                          </Link>
                          <p className="mono mt-0.5 text-[0.68rem] text-muted">{shortId(execution.id)}</p>
                        </td>
                        <td>{enumLabel(execution.job_type)}</td>
                        <td><StatusBadge value={execution.status} /></td>
                        <td className="whitespace-nowrap text-muted">{formatDateTime(execution.requested_at)}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </Card>

            <div className="space-y-6">
              <Card>
                <CardHeader title="Alertas recientes" action={<Link to="/alerts" className="link text-xs">Todas</Link>} />
                {alertsQuery.isLoading ? (
                  <LoadingState rows={3} />
                ) : alertsQuery.isError ? (
                  <div className="p-5 text-sm text-muted">No fue posible cargar las alertas recientes.</div>
                ) : alertsQuery.data?.items.length ? (
                  <div className="divide-y divide-line/70">
                    {alertsQuery.data.items.map((alert) => (
                      <Link key={alert.id} to={`/alerts/${alert.id}`} className="block px-5 py-3.5 transition hover:bg-elevated/50">
                        <div className="flex items-center gap-2">
                          <Badge tone={statusTone(alert.severity)} dot>{enumLabel(alert.severity)}</Badge>
                          <span className="text-[0.68rem] text-muted">{formatRelative(alert.created_at)}</span>
                        </div>
                        <p className="mt-1.5 text-sm font-medium text-ink">{alert.title}</p>
                      </Link>
                    ))}
                  </div>
                ) : (
                  <EmptyState title="Sin alertas abiertas" description="No hay alertas OPEN en los datos actuales." />
                )}
              </Card>

              <Card>
                <CardHeader title="Actividad administrativa" action={<Link to="/audit" className="link text-xs">Auditoría</Link>} />
                <div className="divide-y divide-line/70">
                  {summary.activity.slice(0, 4).map((event) => (
                    <div key={event.id} className="flex gap-3 px-5 py-3.5">
                      <div className="mt-0.5 flex h-7 w-7 shrink-0 items-center justify-center rounded-lg bg-elevated text-muted">
                        <Activity className="h-3.5 w-3.5" aria-hidden="true" />
                      </div>
                      <div className="min-w-0">
                        <p className="truncate text-xs font-semibold text-ink">{event.action}</p>
                        <p className="mt-0.5 text-[0.68rem] text-muted">{event.actor} · {formatRelative(event.occurred_at)}</p>
                      </div>
                      <StatusBadge value={event.outcome} className="ml-auto shrink-0" />
                    </div>
                  ))}
                </div>
              </Card>
            </div>
          </div>
        </div>
      )}
    </div>
  );
}
