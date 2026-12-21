import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { Activity, AlertTriangle, CheckCircle2, Clock3, Database, HeartPulse, RefreshCw, ShieldAlert } from 'lucide-react';
import { useState } from 'react';
import { ApiError } from '@/api/client';
import { useApi } from '@/hooks/useApi';
import { useAuth } from '@/app/AuthProvider';
import { useDocumentTitle } from '@/hooks/useDocumentTitle';
import { enumLabel, statusTone } from '@/lib/status';
import { formatDateTime, formatNumber, formatRelative } from '@/lib/format';
import { PageHeader } from '@/components/ui/PageHeader';
import { Card, CardBody, CardHeader } from '@/components/ui/Card';
import { Badge, StatusBadge } from '@/components/ui/Badge';
import { Notice } from '@/components/ui/Notice';
import { LoadingState } from '@/components/ui/LoadingState';
import { ErrorState } from '@/components/ui/ErrorState';

export function MonitoringPage() {
  useDocumentTitle('Monitorización');
  const { api, mode } = useApi();
  const { hasPermission } = useAuth();
  const canCheck = hasPermission('monitoring.check');
  const queryClient = useQueryClient();
  const [checkError, setCheckError] = useState<string | null>(null);

  const summaryQuery = useQuery({
    queryKey: ['monitoring', mode, 'summary'],
    queryFn: () => api.getMonitoringSummary(),
  });
  const summary = summaryQuery.data;

  const checkMutation = useMutation({
    mutationFn: () => api.runMonitoringCheck(),
    onMutate: () => setCheckError(null),
    onSuccess: () => {
      void queryClient.invalidateQueries({ queryKey: ['monitoring'] });
      void queryClient.invalidateQueries({ queryKey: ['alerts'] });
      void queryClient.invalidateQueries({ queryKey: ['notifications'] });
      void queryClient.invalidateQueries({ queryKey: ['dashboard'] });
    },
    onError: (error) => setCheckError(error instanceof ApiError ? error.message : 'No fue posible ejecutar la comprobación.'),
  });

  if (summaryQuery.isLoading) return <LoadingState rows={8} />;
  if (summaryQuery.isError || !summary) {
    return (
      <div>
        <PageHeader eyebrow="Observabilidad" title="Monitorización" description="Estado de componentes, RPO y métricas persistidas." />
        <Card><ErrorState error={summaryQuery.error} onRetry={() => void summaryQuery.refetch()} /></Card>
      </div>
    );
  }

  const rpo = summary.rpo;
  const rpoTone = statusTone(rpo.overall_status);
  const healthy = summary.component_counts.HEALTHY ?? 0;
  const unavailable = summary.component_counts.UNAVAILABLE ?? 0;
  const unknown = summary.component_counts.UNKNOWN ?? 0;

  return (
    <div>
      <PageHeader
        eyebrow="Observabilidad"
        title="Monitorización"
        description="Salud de componentes, RPO y métricas derivadas de registros locales. La ausencia de datos se muestra como desconocida, nunca como saludable."
        actions={canCheck ? (
          <button type="button" className="btn-primary" onClick={() => checkMutation.mutate()} disabled={checkMutation.isPending}>
            <RefreshCw className={`h-4 w-4 ${checkMutation.isPending ? 'animate-spin' : ''}`} aria-hidden="true" />
            {checkMutation.isPending ? 'Comprobando…' : 'Comprobar ahora'}
          </button>
        ) : undefined}
      />

      <Notice tone="info" className="mb-6" title="Monitorización ligera y parcial">
        Solo la API y la base de datos local se comprueban de verdad. Los motores, agentes, almacenamiento y NEUBOX son simulados o desconocidos; no se realizan llamadas externas.
      </Notice>

      {checkError ? <Notice tone="danger" className="mb-6" title="La comprobación falló">{checkError}</Notice> : null}
      {checkMutation.data ? (
        <Notice
          tone={checkMutation.data.alerts_created > 0 ? 'warning' : 'success'}
          className="mb-6"
          title="Comprobación completada"
        >
          Componentes comprobados: {checkMutation.data.checked} · Alertas nuevas: {checkMutation.data.alerts_created} · Notificaciones: {checkMutation.data.notifications_created}
        </Notice>
      ) : null}

      <div className="mb-6 grid gap-4 sm:grid-cols-2 xl:grid-cols-4">
        <div className="card flex items-center gap-4 p-4">
          <span className={`rounded-xl p-2.5 ${statusTone(summary.overall_component_status) === 'success' ? 'bg-success/10 text-success' : statusTone(summary.overall_component_status) === 'danger' ? 'bg-danger/10 text-danger' : 'bg-warning/10 text-warning'}`}>
            <HeartPulse className="h-5 w-5" aria-hidden="true" />
          </span>
          <div><StatusBadge value={summary.overall_component_status} /><p className="mt-1 text-xs text-muted">Peor estado de componentes</p></div>
        </div>
        <div className="card flex items-center gap-4 p-4">
          <span className="rounded-xl bg-success/10 p-2.5 text-success"><CheckCircle2 className="h-5 w-5" aria-hidden="true" /></span>
          <div><p className="text-xl font-semibold text-ink">{healthy}</p><p className="text-xs text-muted">Componentes saludables</p></div>
        </div>
        <div className="card flex items-center gap-4 p-4">
          <span className="rounded-xl bg-danger/10 p-2.5 text-danger"><ShieldAlert className="h-5 w-5" aria-hidden="true" /></span>
          <div><p className="text-xl font-semibold text-ink">{unavailable}</p><p className="text-xs text-muted">No disponibles · {unknown} desconocidos</p></div>
        </div>
        <div className="card flex items-center gap-4 p-4">
          <span className={`rounded-xl p-2.5 ${rpoTone === 'success' ? 'bg-success/10 text-success' : rpoTone === 'danger' ? 'bg-danger/10 text-danger' : 'bg-warning/10 text-warning'}`}>
            <Clock3 className="h-5 w-5" aria-hidden="true" />
          </span>
          <div><StatusBadge value={rpo.overall_status} /><p className="mt-1 text-xs text-muted">RPO global · umbral {rpo.threshold_hours} h</p></div>
        </div>
      </div>

      <div className="mb-6 grid gap-6 xl:grid-cols-[minmax(0,1.2fr)_minmax(320px,0.8fr)]">
        <Card>
          <CardHeader
            title="Componentes"
            description="La comprobación local no certifica disponibilidad externa ni salud de producción."
            action={<Badge tone="info">{summary.components.length}</Badge>}
          />
          <div className="divide-y divide-line/70">
            {summary.components.map((component) => (
              <div key={component.component} className="flex items-start gap-3 px-5 py-3.5">
                <span className={`mt-1 h-2 w-2 shrink-0 rounded-full ${statusTone(component.status) === 'success' ? 'bg-success' : statusTone(component.status) === 'danger' ? 'bg-danger' : statusTone(component.status) === 'warning' ? 'bg-warning' : 'bg-muted'}`} aria-hidden="true" />
                <div className="min-w-0 flex-1">
                  <div className="flex flex-wrap items-center gap-2">
                    <p className="text-sm font-medium text-ink">{enumLabel(component.component)}</p>
                    <StatusBadge value={component.status} />
                    {component.simulated ? <Badge tone="info">Simulado</Badge> : <Badge tone="success">Local</Badge>}
                  </div>
                  <p className="mt-1 text-xs leading-5 text-muted">{component.reason}</p>
                  <p className="mt-1 text-[0.68rem] text-muted">
                    Fuente: {enumLabel(component.source)} · {component.checked_at ? formatRelative(component.checked_at) : 'Sin comprobación'}
                    {component.latency_ms !== null ? ` · ${component.latency_ms} ms` : ''}
                  </p>
                </div>
              </div>
            ))}
          </div>
        </Card>

        <div className="space-y-6">
          <Card>
            <CardHeader title="RPO por sistema" description="Edad del artefacto recuperable verificado más reciente." action={<StatusBadge value={rpo.overall_status} />} />
            {rpo.items.length ? (
              <ul className="divide-y divide-line/70">
                {rpo.items.map((item) => (
                  <li key={item.system_id} className="px-5 py-3.5">
                    <div className="flex flex-wrap items-center justify-between gap-2">
                      <p className="text-sm font-medium text-ink">{item.system_name}</p>
                      <StatusBadge value={item.status} />
                    </div>
                    <p className="mt-1 text-xs text-muted">{item.age_hours === null ? 'Sin edad calculable' : `${formatNumber(item.age_hours, 1)} h`} · {item.reason}</p>
                  </li>
                ))}
              </ul>
            ) : (
              <CardBody><p className="text-sm text-muted">No hay sistemas activos para calcular RPO.</p></CardBody>
            )}
          </Card>

          <Card>
            <CardHeader title="Métricas" description="Conteos de la base local; no son telemetría de producción." action={<Activity className="h-4 w-4 text-muted" aria-hidden="true" />} />
            <CardBody>
              <dl className="grid grid-cols-2 gap-4 text-sm">
                <div><dt className="text-xs text-muted">Sistemas</dt><dd className="mt-1 text-lg font-semibold text-ink">{summary.metrics.systems_active}/{summary.metrics.systems_total}</dd></div>
                <div><dt className="text-xs text-muted">Trabajos</dt><dd className="mt-1 text-lg font-semibold text-ink">{summary.metrics.jobs_total}</dd></div>
                <div><dt className="text-xs text-muted">Artefactos verificados</dt><dd className="mt-1 text-lg font-semibold text-ink">{summary.metrics.artifacts_verified}/{summary.metrics.artifacts_total}</dd></div>
                <div><dt className="text-xs text-muted">Cola</dt><dd className="mt-1 text-lg font-semibold text-ink">{summary.metrics.queue_total}</dd></div>
                <div><dt className="text-xs text-muted">Alertas abiertas</dt><dd className="mt-1 text-lg font-semibold text-ink">{summary.metrics.alerts_open}</dd></div>
                <div><dt className="text-xs text-muted">Notificaciones sin leer</dt><dd className="mt-1 text-lg font-semibold text-ink">{summary.metrics.notifications_unread}</dd></div>
              </dl>
              <p className="mt-4 flex items-center gap-2 text-[0.68rem] text-muted"><Database className="h-3.5 w-3.5" aria-hidden="true" />Generado {formatDateTime(summary.generated_at)}</p>
            </CardBody>
          </Card>
        </div>
      </div>

      <div className="flex items-start gap-3 rounded-xl border border-line bg-elevated/30 px-4 py-3 text-xs leading-5 text-muted">
        <AlertTriangle className="mt-0.5 h-4 w-4 shrink-0 text-warning" aria-hidden="true" />
        <p>Un componente «Saludable» aquí solo indica que su comprobación local respondió. No acredita el estado de NEUBOX, los motores de respaldo, los agentes ni ningún destino real.</p>
      </div>
    </div>
  );
}
