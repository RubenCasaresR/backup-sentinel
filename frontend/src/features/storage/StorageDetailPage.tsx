import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { ArrowLeft, Edit3, HardDrive, RefreshCw, ScanSearch, ShieldAlert, Wifi } from 'lucide-react';
import { useState } from 'react';
import { Link, useParams } from 'react-router-dom';
import { ApiError } from '@/api/client';
import { useApi } from '@/hooks/useApi';
import { useAuth } from '@/app/AuthProvider';
import { useDocumentTitle } from '@/hooks/useDocumentTitle';
import type { ReconciliationReport, StorageHealthScenario } from '@/types/api';
import { STORAGE_HEALTH_SCENARIOS } from '@/types/api';
import { enumLabel, statusTone } from '@/lib/status';
import { formatBytes, formatDateTime, formatRelative, shortId } from '@/lib/format';
import { PageHeader } from '@/components/ui/PageHeader';
import { Card, CardBody, CardHeader } from '@/components/ui/Card';
import { Badge, StatusBadge } from '@/components/ui/Badge';
import { DetailItem, DetailList } from '@/components/ui/DetailList';
import { Progress } from '@/components/ui/Progress';
import { Notice } from '@/components/ui/Notice';
import { LoadingState } from '@/components/ui/LoadingState';
import { ErrorState } from '@/components/ui/ErrorState';
import { CheckboxField, Field, TextInput } from '@/components/ui/Field';
import { StorageFormModal } from '@/features/storage/StorageForm';

export function StorageDetailPage() {
  const { locationId = '' } = useParams();
  const storageId = locationId;
  const { api, mode } = useApi();
  const { hasPermission } = useAuth();
  const canWrite = hasPermission('storage.write');
  const canReconcile = hasPermission('storage.reconcile');
  const queryClient = useQueryClient();
  const [editOpen, setEditOpen] = useState(false);
  const [scenario, setScenario] = useState<StorageHealthScenario | ''>('');
  const [includeOrphans, setIncludeOrphans] = useState(true);
  const [maxFiles, setMaxFiles] = useState('1000');
  const [report, setReport] = useState<ReconciliationReport | null>(null);
  const [reconcileError, setReconcileError] = useState<string | null>(null);
  useDocumentTitle('Detalle de almacenamiento');

  const storageQuery = useQuery({
    queryKey: ['storage-location', mode, storageId],
    queryFn: () => api.getStorage(storageId),
    enabled: Boolean(storageId),
  });
  const location = storageQuery.data;
  const capacityQuery = useQuery({
    queryKey: ['storage-capacity', mode, storageId],
    queryFn: () => api.getStorageCapacity(storageId),
    enabled: Boolean(storageId),
  });
  const healthQuery = useQuery({
    queryKey: ['storage-health', mode, storageId, scenario],
    queryFn: () => api.getStorageHealth(storageId, scenario || undefined),
    enabled: Boolean(storageId),
  });
  const alertsQuery = useQuery({
    queryKey: ['storage-alerts', mode, storageId],
    queryFn: () => api.listStorageAlerts({ page: 1, page_size: 10, storage_location_id: storageId }),
    enabled: Boolean(storageId),
  });
  const reconcileMutation = useMutation({
    mutationFn: () =>
      api.previewReconciliation({
        storage_location_id: storageId,
        include_orphans: includeOrphans,
        max_files: Math.max(1, Math.min(2000, Number(maxFiles) || 1000)),
      }),
    onSuccess: (result) => {
      setReport(result);
      setReconcileError(null);
      void queryClient.invalidateQueries({ queryKey: ['storage-summary'] });
    },
    onError: (error) => setReconcileError(error instanceof ApiError ? error.message : 'No fue posible ejecutar la reconciliación.'),
  });

  if (storageQuery.isLoading) return <LoadingState rows={8} />;
  if (storageQuery.isError || !location) {
    return (
      <div>
        <Link to="/storage" className="link mb-5 inline-flex items-center gap-1 text-xs"><ArrowLeft className="h-3.5 w-3.5" aria-hidden="true" />Volver a almacenamiento</Link>
        <Card><ErrorState error={storageQuery.error} onRetry={() => void storageQuery.refetch()} /></Card>
      </div>
    );
  }

  const capacity = capacityQuery.data;
  const health = healthQuery.data;

  return (
    <div>
      <PageHeader
        eyebrow="Ubicación de almacenamiento"
        title={location.name}
        description={`${enumLabel(location.storage_type)} · ${location.location_reference}`}
        actions={
          <>
            <Link to="/storage" className="btn-secondary"><ArrowLeft className="h-4 w-4" aria-hidden="true" />Volver</Link>
            {canWrite ? <button type="button" className="btn-primary" onClick={() => setEditOpen(true)}><Edit3 className="h-4 w-4" aria-hidden="true" />Editar metadatos</button> : null}
          </>
        }
      />

      <div className="mb-6 flex flex-wrap items-center gap-2">
        <StatusBadge value={location.status} />
        {location.is_primary ? <Badge tone="accent">Principal</Badge> : null}
        <Badge tone={location.read_only ? 'warning' : 'neutral'}>{location.read_only ? 'Solo lectura' : 'Escritura declarada'}</Badge>
        <Badge tone={location.capacity_verified ? 'success' : 'warning'}>{location.capacity_verified ? 'Capacidad verificada' : 'Capacidad configurada'}</Badge>
        <span className="mono text-xs text-muted">{shortId(location.id, 12)}</span>
      </div>

      <Notice tone="warning" className="mb-6" title="Almacenamiento simulado">
        Ningún valor de esta ficha se obtuvo de un disco físico. La salud y la capacidad son escenarios y metadatos de demostración.
      </Notice>

      <div className="grid gap-6 xl:grid-cols-[minmax(0,1.05fr)_minmax(320px,0.75fr)]">
        <Card>
          <CardHeader title="Capacidad" description="Capacidad configurada y uso calculado con datos demo." action={<HardDrive className="h-4 w-4 text-muted" aria-hidden="true" />} />
          <CardBody className="space-y-5">
            {capacityQuery.isLoading ? <LoadingState rows={3} /> : capacityQuery.isError ? (
              <p className="text-sm text-muted">No fue posible cargar la capacidad.</p>
            ) : capacity ? (
              <>
                <div className="flex items-end justify-between gap-4">
                  <div>
                    <p className="text-3xl font-semibold text-ink">{formatBytes(capacity.used_bytes)}</p>
                    <p className="mt-1 text-xs text-muted">de {formatBytes(capacity.total_bytes)} · {formatBytes(capacity.available_bytes)} disponibles</p>
                  </div>
                  <Badge tone={statusTone(capacity.level)}>{capacity.level}</Badge>
                </div>
                <Progress value={capacity.usage_percent} showValue label="Uso de la ubicación" />
                <div className="grid gap-3 sm:grid-cols-3">
                  <Metric label="Respaldos" value={formatBytes(capacity.backup_bytes)} />
                  <Metric label="Reservado" value={formatBytes(capacity.reserved_bytes)} />
                  <Metric label="Mínimo libre" value={formatBytes(capacity.minimum_free_bytes)} />
                </div>
                <p className="text-xs text-muted">{capacity.note} Fuente: {enumLabel(capacity.source)} · {formatDateTime(capacity.observed_at)}</p>
              </>
            ) : null}
          </CardBody>
        </Card>

        <Card>
          <CardHeader title="Salud simulada" description="Selecciona un escenario de demostración; no comprueba un dispositivo." action={<Wifi className="h-4 w-4 text-muted" aria-hidden="true" />} />
          <CardBody className="space-y-4">
            <div className="flex flex-wrap gap-1.5">
              <button type="button" className={scenario === '' ? 'tab tab-active' : 'tab'} onClick={() => setScenario('')}>Actual</button>
              {STORAGE_HEALTH_SCENARIOS.map((item) => (
                <button key={item} type="button" className={scenario === item ? 'tab tab-active' : 'tab'} onClick={() => setScenario(item)}>{enumLabel(item)}</button>
              ))}
            </div>
            {healthQuery.isLoading ? <LoadingState rows={2} /> : healthQuery.isError ? (
              <p className="text-sm text-muted">No fue posible cargar la salud simulada.</p>
            ) : health ? (
              <div className="space-y-3">
                <div className="flex flex-wrap items-center gap-2">
                  <StatusBadge value={health.status} />
                  <Badge tone={health.connected ? 'success' : 'danger'}>{health.connected ? 'Conectado' : 'Desconectado'}</Badge>
                  <Badge tone={health.writes_allowed ? 'success' : 'warning'}>{health.writes_allowed ? 'Escritura permitida' : 'Escritura no permitida'}</Badge>
                </div>
                <DetailList className="grid-cols-2 sm:grid-cols-2">
                  <DetailItem label="Montado">{health.mounted ? 'Sí' : 'No'}</DetailItem>
                  <DetailItem label="Solo lectura">{health.read_only ? 'Sí' : 'No'}</DetailItem>
                  <DetailItem label="Dispositivo">{health.device_identity ?? '—'}</DetailItem>
                  <DetailItem label="Identidad verificada">{health.device_identity_verified ? 'Sí' : 'No'}</DetailItem>
                </DetailList>
                {health.reasons.length ? (
                  <ul className="space-y-1 rounded-xl border border-warning/20 bg-warning/5 p-3 text-xs text-warning">
                    {health.reasons.map((reason) => <li key={reason}>• {reason}</li>)}
                  </ul>
                ) : null}
                <p className="text-[0.68rem] text-muted">Comprobado {formatRelative(health.checked_at)} · escenario {health.scenario ?? 'declarado'}.</p>
              </div>
            ) : null}
          </CardBody>
        </Card>
      </div>

      <div className="mt-6 grid gap-6 xl:grid-cols-[minmax(0,0.9fr)_minmax(320px,0.65fr)]">
        <Card>
          <CardHeader title="Ficha de la ubicación" />
          <CardBody>
            <DetailList>
              <DetailItem label="Nombre">{location.name}</DetailItem>
              <DetailItem label="Tipo">{enumLabel(location.storage_type)}</DetailItem>
              <DetailItem label="Alias raíz" mono>{location.root_alias}</DetailItem>
              <DetailItem label="Referencia" mono>{location.location_reference}</DetailItem>
              <DetailItem label="Capacidad configurada">{formatBytes(location.configured_capacity_bytes)}</DetailItem>
              <DetailItem label="Capacidad total">{formatBytes(location.total_bytes)}</DetailItem>
              <DetailItem label="Uso">{formatBytes(location.used_bytes)}</DetailItem>
              <DetailItem label="Respaldos">{formatBytes(location.backup_bytes)}</DetailItem>
              <DetailItem label="Umbrales">{location.warning_percent}% / {location.critical_percent}% / {location.block_percent}%</DetailItem>
              <DetailItem label="Dispositivo" mono>{location.device_identity ?? 'No declarado'}</DetailItem>
              <DetailItem label="Última revisión">{location.last_checked_at ? formatDateTime(location.last_checked_at) : 'Nunca'}</DetailItem>
              <DetailItem label="Modo">{enumLabel(location.operation_mode)}</DetailItem>
            </DetailList>
          </CardBody>
        </Card>

        <Card>
          <CardHeader title="Alertas de la ubicación" description={`${alertsQuery.data?.total ?? 0} alertas`} action={<ShieldAlert className="h-4 w-4 text-muted" aria-hidden="true" />} />
          {alertsQuery.isLoading ? <LoadingState rows={2} /> : alertsQuery.isError ? (
            <p className="px-5 py-6 text-sm text-muted">No fue posible cargar las alertas.</p>
          ) : alertsQuery.data?.items.length ? (
            <div className="divide-y divide-line/70">
              {alertsQuery.data.items.map((alert) => (
                <Link key={alert.id} to={`/alerts/${alert.id}`} className="block px-5 py-3.5 transition hover:bg-elevated/50">
                  <div className="flex items-center justify-between gap-2"><Badge tone={statusTone(alert.severity)}>{enumLabel(alert.severity)}</Badge><StatusBadge value={alert.status} /></div>
                  <p className="mt-1.5 text-sm font-medium text-ink">{alert.title}</p>
                </Link>
              ))}
            </div>
          ) : <p className="px-5 py-6 text-sm text-muted">Sin alertas para esta ubicación.</p>}
        </Card>
      </div>

      <Card className="mt-6">
        <CardHeader title="Reconciliación no destructiva" description="Compara catálogo y referencias de demostración. No modifica archivos ni repara copias." action={<ScanSearch className="h-4 w-4 text-muted" aria-hidden="true" />} />
        <CardBody className="space-y-5">
          <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-3">
            <CheckboxField label="Incluir huérfanos" description="Añade referencias sin entrada en catálogo." checked={includeOrphans} onChange={setIncludeOrphans} />
            <Field label="Máximo de archivos" htmlFor="reconcile-max" hint="Entre 1 y 2000.">
              <TextInput id="reconcile-max" type="number" min={1} max={2000} value={maxFiles} onChange={(event) => setMaxFiles(event.target.value)} />
            </Field>
            <div className="flex items-end">
              {canReconcile ? (
                <button type="button" className="btn-secondary w-full" onClick={() => reconcileMutation.mutate()} disabled={reconcileMutation.isPending}>
                  <RefreshCw className={reconcileMutation.isPending ? 'h-4 w-4 animate-spin' : 'h-4 w-4'} aria-hidden="true" />
                  {reconcileMutation.isPending ? 'Reconciliando…' : 'Ejecutar vista previa'}
                </button>
              ) : null}
            </div>
          </div>

          {reconcileError ? <Notice tone="danger" title="La reconciliación falló">{reconcileError}</Notice> : null}
          {report ? <ReconciliationResult report={report} /> : (
            <div className="rounded-xl border border-line bg-elevated/25 px-4 py-5 text-sm text-muted">
              Ejecuta una vista previa para revisar discrepancias conocidas del catálogo demo. El resultado no repara ni elimina nada.
            </div>
          )}
        </CardBody>
      </Card>

      <StorageFormModal open={editOpen} location={location} onClose={() => setEditOpen(false)} />
    </div>
  );
}

function Metric({ label, value }: { label: string; value: string }) {
  return (
    <div className="rounded-xl border border-line bg-elevated/35 p-3">
      <p className="text-[0.65rem] font-semibold uppercase tracking-wide text-muted">{label}</p>
      <p className="mt-1 text-sm font-semibold text-ink">{value}</p>
    </div>
  );
}

function ReconciliationResult({ report }: { report: ReconciliationReport }) {
  const summary = report.summary as Record<string, unknown>;
  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-center gap-2">
        <StatusBadge value={report.status} />
        <Badge tone="info">{report.issues.length} incidencias</Badge>
        <span className="text-xs text-muted">Generado {formatDateTime(report.created_at)} · simulado</span>
      </div>
      <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
        {Object.entries(summary)
          .filter(([key]) => ['locations_checked', 'artifacts_checked', 'copies_checked', 'orphan_files', 'issues'].includes(key))
          .map(([key, value]) => <Metric key={key} label={key.replaceAll('_', ' ')} value={String(value)} />)}
      </div>
      {report.issues.length ? (
        <div className="table-shell rounded-xl border border-line">
          <table className="data-table min-w-[760px]">
            <thead><tr><th>Tipo</th><th>Severidad</th><th>Referencia</th><th>Mensaje</th></tr></thead>
            <tbody>
              {report.issues.map((issue, index) => (
                <tr key={`${issue.type}-${issue.reference}-${index}`}>
                  <td className="mono text-xs">{issue.type}</td>
                  <td><Badge tone={statusTone(issue.severity.toUpperCase())}>{enumLabel(issue.severity)}</Badge></td>
                  <td className="mono max-w-48 truncate text-xs text-muted">{issue.reference ?? '—'}</td>
                  <td className="text-muted">{issue.message}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      ) : <Notice tone="success">No se encontraron incidencias en el alcance simulado.</Notice>}
    </div>
  );
}
