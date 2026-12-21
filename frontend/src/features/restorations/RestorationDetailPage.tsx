import { useQuery } from '@tanstack/react-query';
import { ArrowLeft, Archive, FileText, Play, RotateCcw } from 'lucide-react';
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
import { SimulateRestoreModal } from '@/features/restorations/RestoreForm';
import { isRestoreSimulationEligible } from '@/lib/restore';
import { enumLabel } from '@/lib/status';
import { formatBytes, formatDateTime, shortId } from '@/lib/format';

export function RestorationDetailPage() {
  const { restorationId = '' } = useParams();
  const { api, mode } = useApi();
  const { hasPermission } = useAuth();
  const canSimulate = hasPermission('restorations.simulate');
  const [simulateOpen, setSimulateOpen] = useState(false);
  useDocumentTitle('Detalle de restauración');

  const restorationQuery = useQuery({
    queryKey: ['restoration', mode, restorationId],
    queryFn: () => api.getRestoration(restorationId),
    enabled: Boolean(restorationId),
  });
  const restoration = restorationQuery.data;
  const canSimulateNow = canSimulate && Boolean(restoration && isRestoreSimulationEligible(restoration));
  const artifactQuery = useQuery({
    queryKey: ['backup', mode, restoration?.backup_artifact_id],
    queryFn: () => api.getBackup(restoration!.backup_artifact_id),
    enabled: Boolean(restoration?.backup_artifact_id),
  });
  const artifact = artifactQuery.data;
  const systemQuery = useQuery({
    queryKey: ['system', mode, artifact?.system_id],
    queryFn: () => api.getSystem(artifact!.system_id),
    enabled: Boolean(artifact?.system_id),
  });

  if (restorationQuery.isLoading) return <LoadingState rows={7} />;
  if (restorationQuery.isError || !restoration) {
    return (
      <div>
        <Link to="/restorations" className="link mb-5 inline-flex items-center gap-1 text-xs"><ArrowLeft className="h-3.5 w-3.5" aria-hidden="true" />Volver a restauraciones</Link>
        <Card><ErrorState error={restorationQuery.error} onRetry={() => void restorationQuery.refetch()} /></Card>
      </div>
    );
  }

  return (
    <div>
      <PageHeader
        eyebrow="Solicitud de restauración"
        title={shortId(restoration.id, 16)}
        description={`${systemQuery.data?.name ?? 'Sistema'} · ${formatDateTime(restoration.requested_at)}`}
        actions={
          <>
            <Link to="/restorations" className="btn-secondary"><ArrowLeft className="h-4 w-4" aria-hidden="true" />Volver</Link>
            {canSimulateNow ? <button type="button" className="btn-primary" onClick={() => setSimulateOpen(true)}><Play className="h-4 w-4" aria-hidden="true" />Simular</button> : null}
          </>
        }
      />

      <div className="mb-6 flex flex-wrap items-center gap-2">
        <StatusBadge value={restoration.status} />
        <StatusBadge value={restoration.verification_result} />
        <Badge tone={restoration.execution_mode === 'REAL' ? 'danger' : restoration.execution_mode === 'PILOT' ? 'accent' : 'info'}>
          {enumLabel(restoration.execution_mode)}
        </Badge>
      </div>

      {restoration.execution_mode === 'PILOT' ? (
        <Notice tone="warning" className="mb-6" title="Preparación piloto bloqueada, sin restauración ejecutada">
          Esta solicitud se registró desde NEUBOX piloto para un procedimiento manual controlado fuera de la plataforma. No se descifró ningún artefacto, no se ejecutó SQL ni se modificó ningún sistema.
        </Notice>
      ) : (
        <Notice tone="warning" className="mb-6" title="Solicitud, no restauración real">
          Este registro describe una operación simulada. No se recuperaron archivos, no se verificó un destino y no se modificó ningún sistema.
        </Notice>
      )}

      <div className="grid gap-6 xl:grid-cols-[minmax(0,1.1fr)_minmax(320px,0.7fr)]">
        <Card>
          <CardHeader title="Ficha de la solicitud" action={<RotateCcw className="h-4 w-4 text-muted" aria-hidden="true" />} />
          <CardBody>
            <DetailList>
              <DetailItem label="ID" mono>{restoration.id}</DetailItem>
              <DetailItem label="Sistema">{systemQuery.data ? <Link to={`/systems/${systemQuery.data.id}`} className="link">{systemQuery.data.name}</Link> : 'No disponible'}</DetailItem>
              <DetailItem label="Artefacto">{artifactQuery.data ? <Link to={`/backups/${artifactQuery.data.id}`} className="link mono">{shortId(artifactQuery.data.id, 14)}</Link> : shortId(restoration.backup_artifact_id)}</DetailItem>
              <DetailItem label="Destino autorizado" mono>{restoration.authorized_destination}</DetailItem>
              <DetailItem label="Solicitada">{formatDateTime(restoration.requested_at)}</DetailItem>
              <DetailItem label="Completada">{restoration.completed_at ? formatDateTime(restoration.completed_at) : 'No completada'}</DetailItem>
              <DetailItem label="Verificación">{enumLabel(restoration.verification_result)}</DetailItem>
              <DetailItem label="Referencia del reporte" mono>{restoration.recovery_report_reference ?? 'No generada'}</DetailItem>
              {restoration.provenance ? <DetailItem label="Procedencia">{restoration.provenance}</DetailItem> : null}
              {restoration.failure_code ? <DetailItem label="Código de bloqueo" mono>{restoration.failure_code}</DetailItem> : null}
              <DetailItem label="Resultado" className="sm:col-span-2">{restoration.result || 'Sin resultado registrado.'}</DetailItem>
            </DetailList>
          </CardBody>
        </Card>

        <div className="space-y-6">
          <Card>
            <CardHeader title="Artefacto de origen" action={<Archive className="h-4 w-4 text-muted" aria-hidden="true" />} />
            {artifactQuery.isLoading ? <LoadingState rows={3} /> : artifactQuery.isError || !artifact ? (
              <p className="px-5 py-6 text-sm text-muted">No fue posible cargar el artefacto de origen.</p>
            ) : (
              <CardBody className="space-y-3">
                <div className="flex items-center justify-between gap-3"><p className="text-sm font-semibold text-ink">{enumLabel(artifact.backup_type)}</p><StatusBadge value={artifact.verification_status} /></div>
                <p className="text-xs text-muted">{formatBytes(artifact.size_bytes)} · creado {formatDateTime(artifact.created_at)}</p>
                <p className="mono break-all text-[0.68rem] text-muted">{artifact.sha256}</p>
                <Link to={`/backups/${artifact.id}`} className="link inline-flex items-center gap-1 text-xs">Abrir respaldo <FileText className="h-3.5 w-3.5" aria-hidden="true" /></Link>
              </CardBody>
            )}
          </Card>
          <Card>
            <CardBody className="text-xs leading-5 text-muted">
              {restoration.execution_mode === 'PILOT'
                ? 'La preparación piloto solo registra la solicitud bloqueada y sus limitaciones. La restauración controlada se realiza fuera de la plataforma tras revisión manual.'
                : 'La ejecución simulada solo actualiza el estado y la verificación de esta solicitud. Los controles reales de recuperación no forman parte de Fase 5.'}
            </CardBody>
          </Card>
        </div>
      </div>

      <SimulateRestoreModal open={simulateOpen} restoration={restoration} onClose={() => setSimulateOpen(false)} />
    </div>
  );
}
