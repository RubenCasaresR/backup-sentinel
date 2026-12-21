import { useQuery } from '@tanstack/react-query';
import { ArrowLeft, Archive, Bell, Bot, Edit3, ExternalLink, Workflow } from 'lucide-react';
import { useState } from 'react';
import { Link, useParams } from 'react-router-dom';
import { useApi } from '@/hooks/useApi';
import { useAuth } from '@/app/AuthProvider';
import { useDocumentTitle } from '@/hooks/useDocumentTitle';
import { PageHeader } from '@/components/ui/PageHeader';
import { Card, CardBody, CardHeader } from '@/components/ui/Card';
import { Badge, StatusBadge } from '@/components/ui/Badge';
import { DetailItem, DetailList } from '@/components/ui/DetailList';
import { ErrorState } from '@/components/ui/ErrorState';
import { LoadingState } from '@/components/ui/LoadingState';
import { Notice } from '@/components/ui/Notice';
import { SystemFormModal } from '@/features/systems/SystemForm';
import { enumLabel } from '@/lib/status';
import { formatBytes, formatDateTime, formatRelative, shortId } from '@/lib/format';

export function SystemDetailPage() {
  const { systemId = '' } = useParams();
  const { api, mode } = useApi();
  const { hasPermission } = useAuth();
  const canWrite = hasPermission('systems.write');
  const [editOpen, setEditOpen] = useState(false);
  useDocumentTitle('Detalle de sistema');

  const systemQuery = useQuery({
    queryKey: ['system', mode, systemId],
    queryFn: () => api.getSystem(systemId),
    enabled: Boolean(systemId),
  });
  const system = systemQuery.data;
  const accountQuery = useQuery({
    queryKey: ['account', mode, system?.hosting_account_id],
    queryFn: () => api.getAccount(system!.hosting_account_id),
    enabled: Boolean(system?.hosting_account_id),
  });
  const policiesQuery = useQuery({
    queryKey: ['policies', mode, 'system', systemId],
    queryFn: () => api.listPolicies({ page: 1, page_size: 20, system_id: systemId }),
    enabled: Boolean(systemId),
  });
  const jobsQuery = useQuery({
    queryKey: ['jobs', mode, 'system', systemId],
    queryFn: () => api.listJobs({ page: 1, page_size: 5, system_id: systemId }),
    enabled: Boolean(systemId),
  });
  const backupsQuery = useQuery({
    queryKey: ['backups', mode, 'system', systemId],
    queryFn: () => api.listBackups({ page: 1, page_size: 5, system_id: systemId }),
    enabled: Boolean(systemId),
  });
  const alertsQuery = useQuery({
    queryKey: ['alerts', mode, 'system', systemId],
    queryFn: () => api.listAlerts({ page: 1, page_size: 5, system_id: systemId }),
    enabled: Boolean(systemId),
  });

  if (systemQuery.isLoading) return <LoadingState rows={8} />;
  if (systemQuery.isError || !system) {
    return (
      <div>
        <Link to="/systems" className="link mb-5 inline-flex items-center gap-1 text-xs"><ArrowLeft className="h-3.5 w-3.5" aria-hidden="true" />Volver a sistemas</Link>
        <Card><ErrorState error={systemQuery.error} onRetry={() => void systemQuery.refetch()} /></Card>
      </div>
    );
  }

  return (
    <div>
      <PageHeader
        eyebrow="Sistema administrado"
        title={system.name}
        description={`${system.domain} · ${accountQuery.data?.name ?? 'Cuenta no disponible'}`}
        actions={
          <>
            <Link to="/systems" className="btn-secondary"><ArrowLeft className="h-4 w-4" aria-hidden="true" />Volver</Link>
            {canWrite ? <button type="button" className="btn-primary" onClick={() => setEditOpen(true)}><Edit3 className="h-4 w-4" aria-hidden="true" />Editar</button> : null}
          </>
        }
      />

      <div className="mb-6 flex flex-wrap items-center gap-2">
        <StatusBadge value={system.status} />
        <Badge tone={system.criticality === 'CRITICAL' || system.criticality === 'HIGH' ? 'danger' : 'neutral'}>{enumLabel(system.criticality)}</Badge>
        <Badge tone="neutral">{enumLabel(system.system_type)}</Badge>
        <Badge tone={system.is_demo ? 'info' : 'neutral'}>{system.is_demo ? 'Demo' : 'Local'}</Badge>
        <span className="mono text-xs text-muted">{shortId(system.id, 12)}</span>
      </div>

      <Notice tone="info" className="mb-6" title="Alcance administrativo">
        Esta vista describe metadatos y resultados simulados. No inspecciona archivos remotos, bases de datos ni agentes en tiempo real.
        {mode === 'local' ? ' En LOCAL DEMO los datos provienen de SQLite local.' : ' En MOCK los cambios viven en memoria.'}
      </Notice>

      <div className="grid gap-6 xl:grid-cols-[minmax(0,1.1fr)_minmax(320px,0.75fr)]">
        <Card>
          <CardHeader title="Ficha del sistema" action={accountQuery.data ? <Link to={`/hosting-accounts/${accountQuery.data.id}`} className="link inline-flex items-center gap-1 text-xs">Cuenta <ExternalLink className="h-3.5 w-3.5" aria-hidden="true" /></Link> : null} />
          <CardBody>
            <DetailList>
              <DetailItem label="Nombre">{system.name}</DetailItem>
              <DetailItem label="Dominio" mono>{system.domain}</DetailItem>
              <DetailItem label="Cuenta">{accountQuery.data?.name ?? shortId(system.hosting_account_id)}</DetailItem>
              <DetailItem label="Proveedor">{accountQuery.data?.provider ?? '—'}</DetailItem>
              <DetailItem label="Tipo">{enumLabel(system.system_type)}</DetailItem>
              <DetailItem label="Criticidad">{enumLabel(system.criticality)}</DetailItem>
              <DetailItem label="Creado">{formatDateTime(system.created_at)}</DetailItem>
              <DetailItem label="Actualizado">{formatDateTime(system.updated_at)}</DetailItem>
              <DetailItem label="Descripción" className="sm:col-span-2">{system.description || 'Sin descripción.'}</DetailItem>
            </DetailList>
          </CardBody>
        </Card>

        <Card>
          <CardHeader title="Rutas y referencias" description="Datos declarados, sin acceso físico." />
          <CardBody className="space-y-5">
            <div>
              <p className="field-label">Directorios autorizados</p>
              {system.authorized_directories.length ? (
                <div className="flex flex-wrap gap-2">
                  {system.authorized_directories.map((directory) => <Badge key={directory} tone="neutral"><span className="mono">{directory}</span></Badge>)}
                </div>
              ) : <p className="text-sm text-muted">Sin directorios declarados.</p>}
            </div>
            <div>
              <p className="field-label">Referencias de base de datos</p>
              {system.database_references.length ? (
                <div className="flex flex-wrap gap-2">
                  {system.database_references.map((database) => <Badge key={database} tone="info">{database}</Badge>)}
                </div>
              ) : <p className="text-sm text-muted">Sin referencias declaradas.</p>}
            </div>
            <div className="border-t border-line pt-4">
              <p className="field-label">Agente asociado</p>
              <Link to="/agents" className="link inline-flex items-center gap-1 text-xs"><Bot className="h-3.5 w-3.5" aria-hidden="true" />Ver agentes de la cuenta</Link>
            </div>
          </CardBody>
        </Card>
      </div>

      <div className="mt-6 grid gap-6 xl:grid-cols-2">
        <Card>
          <CardHeader title="Políticas" description={`${policiesQuery.data?.total ?? 0} políticas declaradas`} action={<Workflow className="h-4 w-4 text-muted" aria-hidden="true" />} />
          {policiesQuery.isLoading ? <LoadingState rows={2} /> : policiesQuery.data?.items.length ? (
            <div className="divide-y divide-line/70">
              {policiesQuery.data.items.map((policy) => (
                <div key={policy.id} className="flex flex-wrap items-center justify-between gap-3 px-5 py-3.5">
                  <div className="min-w-0">
                    <Link to={`/retention?policy=${policy.id}`} className="text-sm font-semibold text-ink hover:text-accent">{policy.name}</Link>
                    <p className="mt-0.5 text-xs text-muted">{enumLabel(policy.frequency)} · {policy.retention_days} días · {formatBytes(policy.storage_budget_bytes)} de presupuesto</p>
                  </div>
                  <StatusBadge value={policy.enabled ? 'ACTIVE' : 'DISABLED'} />
                </div>
              ))}
            </div>
          ) : <p className="px-5 py-6 text-sm text-muted">Sin políticas asociadas.</p>}
        </Card>

        <Card>
          <CardHeader title="Alertas del sistema" description={`${alertsQuery.data?.total ?? 0} alertas`} action={<Bell className="h-4 w-4 text-muted" aria-hidden="true" />} />
          {alertsQuery.isLoading ? <LoadingState rows={2} /> : alertsQuery.data?.items.length ? (
            <div className="divide-y divide-line/70">
              {alertsQuery.data.items.map((alert) => (
                <Link key={alert.id} to={`/alerts/${alert.id}`} className="block px-5 py-3.5 transition hover:bg-elevated/50">
                  <div className="flex items-center justify-between gap-2"><Badge tone="warning">{enumLabel(alert.severity)}</Badge><StatusBadge value={alert.status} /></div>
                  <p className="mt-1.5 text-sm font-medium text-ink">{alert.title}</p>
                  <p className="mt-0.5 text-xs text-muted">{formatRelative(alert.created_at)}</p>
                </Link>
              ))}
            </div>
          ) : <p className="px-5 py-6 text-sm text-muted">Sin alertas asociadas.</p>}
        </Card>
      </div>

      <div className="mt-6 grid gap-6 xl:grid-cols-2">
        <Card>
          <CardHeader title="Últimos trabajos" action={<Link to="/jobs" className="link text-xs">Ver todos</Link>} />
          {jobsQuery.isLoading ? <LoadingState rows={2} /> : jobsQuery.data?.items.length ? (
            <div className="table-shell">
              <table className="data-table min-w-[560px]">
                <thead><tr><th>Tipo</th><th>Estado</th><th>Solicitado</th></tr></thead>
                <tbody>
                  {jobsQuery.data.items.map((job) => (
                    <tr key={job.id}>
                      <td><Link to={`/jobs/${job.id}`} className="font-medium text-ink hover:text-accent">{enumLabel(job.job_type)}</Link></td>
                      <td><StatusBadge value={job.status} /></td>
                      <td className="whitespace-nowrap text-muted">{formatRelative(job.requested_at)}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          ) : <p className="px-5 py-6 text-sm text-muted">Sin trabajos.</p>}
        </Card>

        <Card>
          <CardHeader title="Respaldos recientes" action={<Archive className="h-4 w-4 text-muted" aria-hidden="true" />} />
          {backupsQuery.isLoading ? <LoadingState rows={2} /> : backupsQuery.data?.items.length ? (
            <div className="divide-y divide-line/70">
              {backupsQuery.data.items.map((artifact) => (
                <Link key={artifact.id} to={`/backups/${artifact.id}`} className="flex items-center justify-between gap-3 px-5 py-3.5 transition hover:bg-elevated/50">
                  <div className="min-w-0">
                    <p className="text-sm font-medium text-ink">{enumLabel(artifact.backup_type)} · {formatBytes(artifact.size_bytes)}</p>
                    <p className="mono mt-0.5 text-[0.68rem] text-muted">{formatDateTime(artifact.created_at)}</p>
                  </div>
                  <StatusBadge value={artifact.verification_status} />
                </Link>
              ))}
            </div>
          ) : <p className="px-5 py-6 text-sm text-muted">Sin respaldos.</p>}
        </Card>
      </div>

      <SystemFormModal open={editOpen} system={system} onClose={() => setEditOpen(false)} />
    </div>
  );
}
