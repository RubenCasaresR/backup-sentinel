import { useQuery } from '@tanstack/react-query';
import { ArrowLeft, Copy, FileCheck2, Pin, RotateCcw, ShieldCheck } from 'lucide-react';
import { Link, useParams } from 'react-router-dom';
import { useApi } from '@/hooks/useApi';
import { useDocumentTitle } from '@/hooks/useDocumentTitle';
import { PageHeader } from '@/components/ui/PageHeader';
import { Card, CardBody, CardHeader } from '@/components/ui/Card';
import { Badge, StatusBadge } from '@/components/ui/Badge';
import { DetailItem, DetailList } from '@/components/ui/DetailList';
import { ErrorState } from '@/components/ui/ErrorState';
import { LoadingState } from '@/components/ui/LoadingState';
import { Notice } from '@/components/ui/Notice';
import { enumLabel } from '@/lib/status';
import { formatBytes, formatDateTime, shortId } from '@/lib/format';
import { isRestoreEligible, RESTORE_ELIGIBILITY_REQUIREMENTS } from '@/lib/restore';

export function BackupDetailPage() {
  const { artifactId = '' } = useParams();
  const backupId = artifactId;
  const { api, mode } = useApi();
  useDocumentTitle('Detalle de respaldo');

  const backupQuery = useQuery({
    queryKey: ['backup', mode, backupId],
    queryFn: () => api.getBackup(backupId),
    enabled: Boolean(backupId),
  });
  const backup = backupQuery.data;
  const systemQuery = useQuery({
    queryKey: ['system', mode, backup?.system_id],
    queryFn: () => api.getSystem(backup!.system_id),
    enabled: Boolean(backup?.system_id),
  });
  const storageQuery = useQuery({
    queryKey: ['storage-location', mode, backup?.storage_location_id],
    queryFn: () => api.getStorage(backup!.storage_location_id),
    enabled: Boolean(backup?.storage_location_id),
  });
  const copiesQuery = useQuery({
    queryKey: ['backup-copies', mode, backupId],
    queryFn: () => api.listBackupCopies(backupId, { page: 1, page_size: 100 }),
    enabled: Boolean(backupId),
  });
  const storageListQuery = useQuery({
    queryKey: ['storage', mode, 'copy-names'],
    queryFn: () => api.listStorage({ page: 1, page_size: 100 }),
  });
  const storageNames = new Map(storageListQuery.data?.items.map((location) => [location.id, location.name]) ?? []);

  if (backupQuery.isLoading) return <LoadingState rows={8} />;
  if (backupQuery.isError || !backup) {
    return (
      <div>
        <Link to="/backups" className="link mb-5 inline-flex items-center gap-1 text-xs"><ArrowLeft className="h-3.5 w-3.5" aria-hidden="true" />Volver a respaldos</Link>
        <Card><ErrorState error={backupQuery.error} onRetry={() => void backupQuery.refetch()} /></Card>
      </div>
    );
  }

  const canRestore = isRestoreEligible(backup) && backup.recovery_status !== 'BLOCKED';

  return (
    <div>
      <PageHeader
        eyebrow="Artefacto de respaldo"
        title={shortId(backup.id, 16)}
        description={`${systemQuery.data?.name ?? 'Sistema'} · ${formatDateTime(backup.created_at)}`}
        actions={
          <>
            <Link to="/backups" className="btn-secondary"><ArrowLeft className="h-4 w-4" aria-hidden="true" />Volver</Link>
            <Link to={`/restorations?artifact=${backup.id}`} className={canRestore ? 'btn-primary' : 'btn-secondary pointer-events-none opacity-50'} aria-disabled={!canRestore}>
              <RotateCcw className="h-4 w-4" aria-hidden="true" />Solicitar restauración
            </Link>
          </>
        }
      />

      <div className="mb-6 flex flex-wrap items-center gap-2">
        <StatusBadge value={backup.verification_status} />
        <Badge tone={backup.encryption_status === 'ENCRYPTED' ? 'success' : 'warning'}><ShieldCheck className="h-3 w-3" aria-hidden="true" />{enumLabel(backup.encryption_status)}</Badge>
        <Badge tone={backup.is_pinned ? 'accent' : 'neutral'}><Pin className="h-3 w-3" aria-hidden="true" />{backup.is_pinned ? 'Protegido con pin' : 'Sin pin'}</Badge>
        <Badge tone="info">{enumLabel(backup.execution_mode)}</Badge>
      </div>

      {backup.execution_mode === 'PILOT' ? (
        <Notice tone="info" className="mb-6" title="Artefacto piloto NEUBOX">
          Este artefacto proviene del repositorio piloto verificado en modo solo lectura. No admite la restauración simulada habitual: la preparación controlada se registra bloqueada y no descifra ni restaura contenido.{' '}
          <Link to="/neubox" className="link">Abrir NEUBOX piloto</Link>
        </Notice>
      ) : !canRestore ? (
        <Notice tone="warning" className="mb-6" title="Restauración no disponible">
          {RESTORE_ELIGIBILITY_REQUIREMENTS} La validación final siempre corresponde al backend.
        </Notice>
      ) : null}

      <div className="grid gap-6 xl:grid-cols-[minmax(0,1.2fr)_minmax(320px,0.7fr)]">
        <Card>
          <CardHeader title="Ficha de integridad" action={<FileCheck2 className="h-4 w-4 text-muted" aria-hidden="true" />} />
          <CardBody>
            <DetailList>
              <DetailItem label="ID" mono>{backup.id}</DetailItem>
              <DetailItem label="Sistema">{systemQuery.data ? <Link to={`/systems/${systemQuery.data.id}`} className="link">{systemQuery.data.name}</Link> : shortId(backup.system_id)}</DetailItem>
              <DetailItem label="Tipo">{enumLabel(backup.backup_type)}</DetailItem>
              <DetailItem label="Tamaño">{formatBytes(backup.size_bytes)}</DetailItem>
              <DetailItem label="Ubicación">{storageQuery.data ? <Link to={`/storage/${storageQuery.data.id}`} className="link">{storageQuery.data.name}</Link> : shortId(backup.storage_location_id)}</DetailItem>
              <DetailItem label="Referencia" mono>{backup.storage_reference}</DetailItem>
              <DetailItem label="Catalogación">{enumLabel(backup.catalog_status)}</DetailItem>
              <DetailItem label="Autenticidad">{enumLabel(backup.authenticity_status)}</DetailItem>
              <DetailItem label="Recuperación">{enumLabel(backup.recovery_status)}</DetailItem>
              <DetailItem label="Última verificación">{backup.last_verified_at ? formatDateTime(backup.last_verified_at) : 'Nunca'}</DetailItem>
              <DetailItem label="Manifiesto">{backup.manifest_version} · {backup.manifest_valid ? 'válido' : 'inválido'}</DetailItem>
              <DetailItem label="Key ID" mono>{backup.key_id}</DetailItem>
              <DetailItem label="Motivo del pin" className="sm:col-span-2">{backup.pin_reason || 'Sin motivo declarado.'}</DetailItem>
            </DetailList>
          </CardBody>
        </Card>

        <div className="space-y-6">
          <Card>
            <CardHeader title="Checksum SHA-256" description="Valor reportado por el catálogo demo." />
            <CardBody><code className="mono block break-all rounded-xl border border-line bg-canvas/70 p-3 text-xs leading-5 text-muted">{backup.sha256}</code></CardBody>
          </Card>
          <Card>
            <CardHeader title="Copia literal" description="Copias secundarias registradas para este artefacto." action={<Copy className="h-4 w-4 text-muted" aria-hidden="true" />} />
            {copiesQuery.isLoading ? <LoadingState rows={2} /> : copiesQuery.isError ? (
              <div className="p-5 text-sm text-muted">No fue posible cargar las copias.</div>
            ) : copiesQuery.data?.items.length ? (
              <div className="divide-y divide-line/70">
                {copiesQuery.data.items.map((copy) => (
                  <div key={copy.id} className="px-5 py-3.5">
                    <div className="flex items-center justify-between gap-2"><p className="text-sm font-medium text-ink">{storageNames.get(copy.storage_location_id) ?? shortId(copy.storage_location_id)}</p><StatusBadge value={copy.status} /></div>
                    <p className="mt-1 text-xs text-muted">{formatBytes(copy.size_bytes)} · {copy.attempts} intentos</p>
                  </div>
                ))}
              </div>
            ) : <p className="px-5 py-6 text-sm text-muted">Sin copias secundarias registradas.</p>}
          </Card>
          <Card>
            <CardBody className="text-xs leading-5 text-muted">
              Las acciones de pin, eliminación y copia no están disponibles desde esta consola. No se simula un cambio que la API no expone.
            </CardBody>
          </Card>
        </div>
      </div>

      <p className="mt-4 text-xs text-muted">
        {backup.execution_mode === 'PILOT' && mode !== 'mock'
          ? 'Modo LOCAL · Artefacto piloto NEUBOX verificado en solo lectura; contenido cifrado no descifrado.'
          : `Modo ${mode === 'mock' ? 'MOCK' : 'LOCAL DEMO'} · Datos simulados, sin lectura física de archivos.`}
      </p>
    </div>
  );
}
