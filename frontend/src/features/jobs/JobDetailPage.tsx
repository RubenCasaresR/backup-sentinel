import { useQuery } from '@tanstack/react-query';
import { ArrowLeft, Archive, CircleDot, ExternalLink, Play, Workflow } from 'lucide-react';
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
import { SimulateJobModal } from '@/features/jobs/JobForm';
import { enumLabel } from '@/lib/status';
import { formatDateTime, formatDuration, shortId } from '@/lib/format';

const FLOW = ['REQUESTED', 'QUEUED', 'RUNNING', 'ENCRYPTING', 'TRANSFERRING', 'VERIFYING', 'COMPLETED'] as const;

export function JobDetailPage() {
  const { jobId = '' } = useParams();
  const { api, mode } = useApi();
  const { hasPermission } = useAuth();
  const canSimulate = hasPermission('jobs.simulate');
  const [simulateOpen, setSimulateOpen] = useState(false);
  useDocumentTitle('Detalle de trabajo');

  const jobQuery = useQuery({
    queryKey: ['job', mode, jobId],
    queryFn: () => api.getJob(jobId),
    enabled: Boolean(jobId),
  });
  const job = jobQuery.data;
  const systemQuery = useQuery({
    queryKey: ['system', mode, job?.system_id],
    queryFn: () => api.getSystem(job!.system_id),
    enabled: Boolean(job?.system_id),
  });
  const policyQuery = useQuery({
    queryKey: ['policy', mode, job?.policy_id],
    queryFn: () => api.getPolicy(job!.policy_id!),
    enabled: Boolean(job?.policy_id),
  });
  const artifactQuery = useQuery({
    queryKey: ['backup', mode, job?.backup_artifact_id],
    queryFn: () => api.getBackup(job!.backup_artifact_id!),
    enabled: Boolean(job?.backup_artifact_id),
  });

  if (jobQuery.isLoading) return <LoadingState rows={8} />;
  if (jobQuery.isError || !job) {
    return (
      <div>
        <Link to="/jobs" className="link mb-5 inline-flex items-center gap-1 text-xs"><ArrowLeft className="h-3.5 w-3.5" aria-hidden="true" />Volver a trabajos</Link>
        <Card><ErrorState error={jobQuery.error} onRetry={() => void jobQuery.refetch()} /></Card>
      </div>
    );
  }

  const flowIndex = FLOW.indexOf(job.status as (typeof FLOW)[number]);
  const isTerminalFailure = ['FAILED', 'BLOCKED', 'CANCELLED'].includes(job.status);

  return (
    <div>
      <PageHeader
        eyebrow="Trabajo simulado"
        title={shortId(job.id, 16)}
        description={`${systemQuery.data?.name ?? 'Sistema'} · ${formatDateTime(job.requested_at)}`}
        actions={
          <>
            <Link to="/jobs" className="btn-secondary"><ArrowLeft className="h-4 w-4" aria-hidden="true" />Volver</Link>
            {canSimulate ? <button type="button" className="btn-primary" onClick={() => setSimulateOpen(true)}><Play className="h-4 w-4" aria-hidden="true" />Simular</button> : null}
          </>
        }
      />

      <div className="mb-6 flex flex-wrap items-center gap-2">
        <StatusBadge value={job.status} />
        <Badge tone={job.execution_mode === 'REAL' ? 'danger' : 'info'}>{enumLabel(job.execution_mode)}</Badge>
        <Badge tone="neutral">Prioridad {job.priority}</Badge>
        <Badge tone="neutral">{job.attempts} intentos</Badge>
      </div>

      <Notice tone="info" className="mb-6" title="Sin progreso real">
        El estado es administrativo y proviene de la simulación. No existe porcentaje de avance, transferencia activa ni comunicación con un agente real.
      </Notice>

      <div className="grid gap-6 xl:grid-cols-[minmax(0,1.1fr)_minmax(320px,0.7fr)]">
        <Card>
          <CardHeader title="Ficha del trabajo" action={<Workflow className="h-4 w-4 text-muted" aria-hidden="true" />} />
          <CardBody>
            <DetailList>
              <DetailItem label="ID" mono>{job.id}</DetailItem>
              <DetailItem label="Sistema">{systemQuery.data ? <Link to={`/systems/${systemQuery.data.id}`} className="link">{systemQuery.data.name}</Link> : shortId(job.system_id)}</DetailItem>
              <DetailItem label="Política">{policyQuery.data ? <Link to={`/retention?policy=${policyQuery.data.id}`} className="link">{policyQuery.data.name}</Link> : job.policy_id ? shortId(job.policy_id) : 'Sin política'}</DetailItem>
              <DetailItem label="Tipo">{enumLabel(job.job_type)}</DetailItem>
              <DetailItem label="Solicitado">{formatDateTime(job.requested_at)}</DetailItem>
              <DetailItem label="Iniciado">{job.started_at ? formatDateTime(job.started_at) : 'No iniciado'}</DetailItem>
              <DetailItem label="Finalizado">{job.finished_at ? formatDateTime(job.finished_at) : 'No finalizado'}</DetailItem>
              <DetailItem label="Duración">{formatDuration(job.started_at, job.finished_at)}</DetailItem>
              <DetailItem label="Resultado" className="sm:col-span-2">{job.result || 'Sin resultado registrado.'}</DetailItem>
            </DetailList>
          </CardBody>
        </Card>

        <Card>
          <CardHeader title="Artefacto asociado" action={<Archive className="h-4 w-4 text-muted" aria-hidden="true" />} />
          {job.backup_artifact_id ? (
            artifactQuery.isLoading ? <LoadingState rows={2} /> : artifactQuery.data ? (
              <CardBody className="space-y-3">
                <div className="flex items-center justify-between gap-3">
                  <div>
                    <p className="text-sm font-semibold text-ink">{enumLabel(artifactQuery.data.backup_type)}</p>
                    <p className="mono mt-1 text-xs text-muted">{shortId(artifactQuery.data.id, 14)}</p>
                  </div>
                  <StatusBadge value={artifactQuery.data.verification_status} />
                </div>
                <Link to={`/backups/${artifactQuery.data.id}`} className="link inline-flex items-center gap-1 text-xs">Abrir artefacto <ExternalLink className="h-3.5 w-3.5" aria-hidden="true" /></Link>
              </CardBody>
            ) : <p className="px-5 py-6 text-sm text-muted">No fue posible cargar el artefacto.</p>
          ) : (
            <EmptyArtifact />
          )}
        </Card>
      </div>

      <Card className="mt-6">
        <CardHeader title="Flujo de estados" description="Etapas definidas por el contrato, no una barra de progreso en tiempo real." />
        <CardBody>
          <ol className="grid gap-3 sm:grid-cols-2 xl:grid-cols-7">
            {FLOW.map((status, index) => {
              const reached = !isTerminalFailure && flowIndex >= index;
              const current = !isTerminalFailure && flowIndex === index;
              return (
                <li key={status} className="flex items-start gap-3 rounded-xl border border-line bg-elevated/30 p-3">
                  <span className={current ? 'mt-0.5 text-accent' : reached ? 'mt-0.5 text-success' : 'mt-0.5 text-muted'}>
                    <CircleDot className="h-4 w-4" aria-hidden="true" />
                  </span>
                  <div className="min-w-0">
                    <p className="text-xs font-semibold text-ink">{enumLabel(status)}</p>
                    <p className="mt-0.5 text-[0.65rem] text-muted">{current ? 'Estado actual' : reached ? 'Etapa recorrida' : 'No observada'}</p>
                  </div>
                </li>
              );
            })}
          </ol>
          {isTerminalFailure ? <Notice tone="warning" className="mt-4">El trabajo terminó en un estado {enumLabel(job.status)}; la traza no indica una etapa de progreso intermedia.</Notice> : null}
        </CardBody>
      </Card>

      <SimulateJobModal open={simulateOpen} job={job} onClose={() => setSimulateOpen(false)} />
    </div>
  );
}

function EmptyArtifact() {
  return (
    <CardBody className="flex items-start gap-3 text-sm leading-6 text-muted">
      <Archive className="mt-0.5 h-4 w-4 shrink-0" aria-hidden="true" />
      Este trabajo todavía no tiene un artefacto asociado. Ejecuta una simulación exitosa para generar un registro demo.
    </CardBody>
  );
}
