import { useQuery } from '@tanstack/react-query';
import { AlertTriangle, ChevronRight, DatabaseBackup, HardDrive, Plus, ShieldCheck } from 'lucide-react';
import { useState } from 'react';
import { Link } from 'react-router-dom';
import { useApi } from '@/hooks/useApi';
import { useAuth } from '@/app/AuthProvider';
import { useDocumentTitle } from '@/hooks/useDocumentTitle';
import { useDebouncedValue } from '@/hooks/useDebouncedValue';
import type { StorageStatus } from '@/types/api';
import { STORAGE_STATUSES } from '@/types/api';
import { enumLabel } from '@/lib/status';
import { formatBytes, formatNumber, formatRelative } from '@/lib/format';
import { PageHeader } from '@/components/ui/PageHeader';
import { Card, CardBody, CardHeader } from '@/components/ui/Card';
import { StatCard } from '@/components/ui/StatCard';
import { SearchField } from '@/components/ui/SearchField';
import { SelectInput } from '@/components/ui/Field';
import { Badge, StatusBadge } from '@/components/ui/Badge';
import { Progress } from '@/components/ui/Progress';
import { LoadingState } from '@/components/ui/LoadingState';
import { ErrorState } from '@/components/ui/ErrorState';
import { EmptyState } from '@/components/ui/EmptyState';
import { Pagination } from '@/components/ui/Pagination';
import { Notice } from '@/components/ui/Notice';
import { UsageBars } from '@/components/charts/DashboardCharts';
import { StorageFormModal } from '@/features/storage/StorageForm';

export function StoragePage() {
  useDocumentTitle('Almacenamiento');
  const { api, mode } = useApi();
  const { hasPermission } = useAuth();
  const canWrite = hasPermission('storage.write');
  const [page, setPage] = useState(1);
  const [search, setSearch] = useState('');
  const [status, setStatus] = useState<StorageStatus | ''>('');
  const [createOpen, setCreateOpen] = useState(false);
  const debouncedSearch = useDebouncedValue(search);

  const summaryQuery = useQuery({
    queryKey: ['storage-summary', mode],
    queryFn: () => api.getStorageSummary(),
  });
  const usageQuery = useQuery({
    queryKey: ['storage-usage', mode],
    queryFn: () => api.getStorageUsageBySystem(),
  });
  const listQuery = useQuery({
    queryKey: ['storage', mode, page, debouncedSearch, status],
    queryFn: () =>
      api.listStorage({
        page,
        page_size: 10,
        search: debouncedSearch || undefined,
        status: status || undefined,
      }),
  });
  const summary = summaryQuery.data;
  const usageData = usageQuery.data?.items.map((item) => ({
    name: item.system_name,
    total: item.total_bytes,
    verified: item.primary_bytes,
  })) ?? [];

  return (
    <div>
      <PageHeader
        eyebrow="Almacenamiento"
        title="Capacidad y salud"
        description="Ubicaciones declaradas, capacidad configurada y escenarios de salud simulados. No se accede a discos, rutas físicas ni dispositivos reales."
        actions={canWrite ? <button type="button" className="btn-primary" onClick={() => setCreateOpen(true)}><Plus className="h-4 w-4" aria-hidden="true" />Nueva ubicación</button> : undefined}
      />

      {summaryQuery.isLoading ? <LoadingState rows={4} /> : summaryQuery.isError || !summary ? (
        <Card><ErrorState error={summaryQuery.error} onRetry={() => void summaryQuery.refetch()} /></Card>
      ) : (
        <>
          <Notice tone="info" className="mb-6" title="Capacidad no medida">
            {summary.notes[0] ?? 'La capacidad es configurada y simulada.'} La UI no presenta esta información como discos verificados.
          </Notice>
          <div className="mb-6 grid gap-4 sm:grid-cols-2 xl:grid-cols-4">
            <StatCard label="Ubicaciones" value={`${summary.locations_available}/${summary.locations_total}`} hint={`${summary.disconnected_locations} desconectadas`} icon={HardDrive} tone="accent" />
            <StatCard label="Espacio utilizado" value={formatBytes(summary.used_bytes)} hint={`${summary.usage_percent.toFixed(1)}% de la capacidad`} icon={DatabaseBackup} tone="warning" footer={<Progress value={summary.usage_percent} label="Uso agregado" />} />
            <StatCard label="Copias verificadas" value={`${formatNumber(summary.verified_copies)}/${formatNumber(summary.copies_total)}`} hint={`${summary.pending_verification} verificaciones pendientes`} icon={ShieldCheck} tone="success" />
            <StatCard label="Alertas / retención" value={`${formatNumber(summary.open_alerts)} / ${formatNumber(summary.retention_candidates)}`} hint={`${formatBytes(summary.reclaimable_bytes)} potencialmente reclamables`} icon={AlertTriangle} tone={summary.open_alerts > 0 ? 'danger' : 'info'} />
          </div>
        </>
      )}

      <div className="grid gap-6 xl:grid-cols-[minmax(0,1.1fr)_minmax(320px,0.65fr)]">
        <Card>
          <CardHeader title="Uso por sistema" description="Distribución declarada del almacenamiento en los datos actuales." action={<Badge tone="info">Simulado</Badge>} />
          <CardBody>
            {usageQuery.isLoading ? <LoadingState rows={4} /> : usageQuery.isError ? (
              <p className="text-sm text-muted">No fue posible cargar el uso por sistema.</p>
            ) : usageData.length ? <UsageBars data={usageData} /> : <EmptyState title="Sin uso registrado" description="Aún no hay sistemas con respaldos en el catálogo." />}
          </CardBody>
        </Card>

        <Card>
          <CardHeader title="Integridad del catálogo" description="Resumen de copias y artefactos de demostración." />
          <CardBody className="space-y-4">
            <div className="grid grid-cols-2 gap-4">
              <Metric label="Respaldos" value={summary?.backups_total} />
              <Metric label="Copias" value={summary?.copies_total} />
              <Metric label="Corruptos" value={summary?.corrupt_backups} danger />
              <Metric label="Pendientes" value={summary?.pending_verification} />
            </div>
            <div className="border-t border-line pt-4 text-xs leading-5 text-muted">
              El conteo de corruptos se basa en el estado del catálogo demo, no en una verificación de bytes.
            </div>
          </CardBody>
        </Card>
      </div>

      <Card className="mt-6">
        <div className="flex flex-col gap-3 border-b border-line p-4 sm:flex-row sm:items-center">
          <SearchField value={search} onChange={(value) => { setSearch(value); setPage(1); }} placeholder="Buscar ubicación, alias o referencia…" />
          <div className="sm:w-48">
            <label className="sr-only" htmlFor="storage-status-filter">Estado de almacenamiento</label>
            <SelectInput id="storage-status-filter" value={status} onChange={(event) => { setStatus(event.target.value as StorageStatus | ''); setPage(1); }}>
              <option value="">Todos los estados</option>
              {STORAGE_STATUSES.map((item) => <option key={item} value={item}>{enumLabel(item)}</option>)}
            </SelectInput>
          </div>
          <span className="text-xs text-muted sm:ml-auto">{listQuery.data?.total ?? 0} ubicaciones</span>
        </div>

        {listQuery.isLoading ? <LoadingState /> : listQuery.isError ? (
          <ErrorState error={listQuery.error} onRetry={() => void listQuery.refetch()} />
        ) : listQuery.data?.items.length ? (
          <>
            <div className="grid gap-4 p-4 lg:grid-cols-2 2xl:grid-cols-3">
              {listQuery.data.items.map((location) => {
                const total = location.total_bytes ?? location.configured_capacity_bytes;
                const usage = total && location.used_bytes !== null ? (location.used_bytes / total) * 100 : null;
                return (
                  <Link key={location.id} to={`/storage/${location.id}`} className="group rounded-2xl border border-line bg-elevated/30 p-4 transition hover:border-accent/35 hover:bg-elevated/60">
                    <div className="flex items-start justify-between gap-3">
                      <span className="flex h-10 w-10 items-center justify-center rounded-xl bg-info/10 text-info"><HardDrive className="h-4 w-4" aria-hidden="true" /></span>
                      <div className="flex items-center gap-2">
                        {location.is_primary ? <Badge tone="accent">Principal</Badge> : null}
                        <StatusBadge value={location.status} />
                      </div>
                    </div>
                    <h3 className="mt-4 text-sm font-semibold text-ink group-hover:text-accent">{location.name}</h3>
                    <p className="mono mt-1 text-[0.68rem] text-muted">{location.root_alias} · {location.location_reference}</p>
                    <div className="mt-4 space-y-2">
                      <div className="flex justify-between text-xs text-muted"><span>Uso</span><span className="font-semibold text-ink">{formatBytes(location.used_bytes)} / {formatBytes(total)}</span></div>
                      <Progress value={usage} showValue={false} />
                    </div>
                    <div className="mt-4 flex items-center justify-between border-t border-line/70 pt-3 text-[0.68rem] text-muted">
                      <span>{location.capacity_verified ? 'Capacidad verificada' : 'Capacidad configurada'}</span>
                      <span className="inline-flex items-center gap-1">Abrir <ChevronRight className="h-3.5 w-3.5" aria-hidden="true" /></span>
                    </div>
                  </Link>
                );
              })}
            </div>
            {listQuery.data ? <Pagination page={listQuery.data.page} pages={listQuery.data.pages} total={listQuery.data.total} pageSize={listQuery.data.page_size} onPageChange={setPage} /> : null}
          </>
        ) : (
          <EmptyState title="Sin ubicaciones" description="No hay ubicaciones que coincidan con los filtros." action={canWrite ? <button type="button" className="btn-secondary" onClick={() => setCreateOpen(true)}>Crear ubicación</button> : undefined} />
        )}
      </Card>

      {summary ? (
        <p className="mt-4 text-xs text-muted">
          Resumen generado {formatRelative(summary.generated_at)}. Capacidad verificada: {summary.capacity_verified ? 'sí' : 'no'} · Modo {mode === 'mock' ? 'MOCK' : 'LOCAL DEMO'}.
        </p>
      ) : null}

      <StorageFormModal open={createOpen} onClose={() => setCreateOpen(false)} />
    </div>
  );
}

function Metric({ label, value, danger = false }: { label: string; value?: number; danger?: boolean }) {
  return (
    <div className="rounded-xl border border-line bg-elevated/35 p-3">
      <p className="text-[0.65rem] font-semibold uppercase tracking-wide text-muted">{label}</p>
      <p className={danger ? 'mt-1 text-xl font-semibold text-danger' : 'mt-1 text-xl font-semibold text-ink'}>{formatNumber(value ?? 0)}</p>
    </div>
  );
}
