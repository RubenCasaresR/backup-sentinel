import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import {
  Archive,
  CheckCircle2,
  Clock3,
  FileCheck2,
  HardDrive,
  Lock,
  Plus,
  RefreshCw,
  RotateCcw,
  ShieldCheck,
} from 'lucide-react';
import { useState, type FormEvent } from 'react';
import { Link } from 'react-router-dom';
import { ApiError } from '@/api/client';
import { useAuth } from '@/app/AuthProvider';
import { Card, CardBody, CardHeader } from '@/components/ui/Card';
import { Badge, StatusBadge } from '@/components/ui/Badge';
import { CheckboxField, Field, SelectInput, TextInput } from '@/components/ui/Field';
import { EmptyState } from '@/components/ui/EmptyState';
import { ErrorState } from '@/components/ui/ErrorState';
import { LoadingState } from '@/components/ui/LoadingState';
import { Notice } from '@/components/ui/Notice';
import { PageHeader } from '@/components/ui/PageHeader';
import { useApi } from '@/hooks/useApi';
import { useDocumentTitle } from '@/hooks/useDocumentTitle';
import { formatBytes, formatDateTime, formatRelative, shortId } from '@/lib/format';
import { enumLabel } from '@/lib/status';
import type { JsonObject, NeuboxOperationLimits, NeuboxPackageRead, NeuboxScheduleCreate } from '@/types/api';

interface Feedback {
  tone: 'info' | 'success' | 'warning' | 'danger';
  title: string;
  body: string;
  link?: { to: string; label: string };
}

const ERROR_MESSAGES: Record<string, string> = {
  neubox_not_configured: 'El repositorio NEUBOX piloto no está configurado en este entorno.',
  neubox_paths_must_be_absolute: 'Las rutas de configuración NEUBOX deben ser absolutas.',
  neubox_artifact_not_registered: 'El paquete aún no está registrado en el catálogo. Ejecuta Sincronizar primero.',
  neubox_system_required: 'La programación debe apuntar a un único sistema piloto NEUBOX.',
  neubox_backup_not_found: 'El paquete ya no está disponible en el repositorio piloto.',
  real_operations_disabled: 'Las operaciones reales están bloqueadas.',
};

function neuboxError(error: unknown, fallback: string): string {
  if (error instanceof ApiError) return ERROR_MESSAGES[error.code] ?? error.message ?? fallback;
  return fallback;
}

function eventSummary(details: JsonObject): string {
  const entries = Object.entries(details).slice(0, 4).map(([key, value]) => {
    const raw = value === null || value === undefined ? '—' : typeof value === 'object' ? JSON.stringify(value) : String(value);
    return `${key}: ${raw.length > 52 ? `${raw.slice(0, 52)}…` : raw}`;
  });
  return entries.join(' · ') || 'Sin detalles';
}

function limitRows(limits: NeuboxOperationLimits) {
  return [
    {
      label: 'Repositorio en solo lectura',
      value: limits.read_only_repository,
      enabledText: 'Activo',
      disabledText: 'No activo',
      safeWhenTrue: true,
    },
    {
      label: 'Generación remota de respaldos',
      value: limits.remote_generation_enabled,
      enabledText: 'Habilitada',
      disabledText: 'Bloqueada',
      safeWhenTrue: false,
    },
    {
      label: 'Eliminación remota de objetos',
      value: limits.remote_delete_enabled,
      enabledText: 'Habilitada',
      disabledText: 'Bloqueada',
      safeWhenTrue: false,
    },
    {
      label: 'Cron Jobs remotos',
      value: limits.remote_cron_enabled,
      enabledText: 'Habilitados',
      disabledText: 'Bloqueados',
      safeWhenTrue: false,
    },
    {
      label: 'Ejecución de restauraciones',
      value: limits.restore_execution_enabled,
      enabledText: 'Habilitada',
      disabledText: 'Bloqueada',
      safeWhenTrue: false,
    },
    {
      label: 'Descifrado de artefactos',
      value: limits.decryption_enabled,
      enabledText: 'Habilitado',
      disabledText: 'Bloqueado',
      safeWhenTrue: false,
    },
    {
      label: 'Ejecución de SQL / base de datos',
      value: limits.database_execution_enabled,
      enabledText: 'Habilitada',
      disabledText: 'Bloqueada',
      safeWhenTrue: false,
    },
  ];
}

function packageStatusLabel(pkg: NeuboxPackageRead): string {
  if (pkg.restore_status) return `Restauración ${enumLabel(pkg.restore_status).toLowerCase()}`;
  if (pkg.registered) return 'Registrado en catálogo';
  return 'Pendiente de sincronizar';
}

export function NeuboxPage() {
  useDocumentTitle('NEUBOX piloto');
  const { api, mode } = useApi();
  const { hasPermission } = useAuth();
  const queryClient = useQueryClient();
  const canSync = hasPermission('neubox.sync');
  const canVerify = hasPermission('neubox.verify');
  const canPrepare = hasPermission('neubox.restore_prepare');
  const [feedback, setFeedback] = useState<Feedback | null>(null);
  const [scheduleName, setScheduleName] = useState('');
  const [scheduleTask, setScheduleTask] = useState<NeuboxScheduleCreate['task_type']>('DOWNLOAD_BACKUP');
  const [scheduleInterval, setScheduleInterval] = useState('60');
  const [scheduleEnabled, setScheduleEnabled] = useState(true);

  const overviewQuery = useQuery({
    queryKey: ['neubox', mode, 'overview'],
    queryFn: () => api.getNeuboxOverview(),
  });
  const backupsQuery = useQuery({
    queryKey: ['neubox', mode, 'backups'],
    queryFn: () => api.listNeuboxBackups(),
  });
  const eventsQuery = useQuery({
    queryKey: ['neubox', mode, 'events'],
    queryFn: () => api.listNeuboxEvents(20),
  });

  const invalidate = (includeCatalog = false) => {
    void queryClient.invalidateQueries({ queryKey: ['neubox'] });
    void queryClient.invalidateQueries({ queryKey: ['audit'] });
    if (includeCatalog) {
      void queryClient.invalidateQueries({ queryKey: ['backups'] });
      void queryClient.invalidateQueries({ queryKey: ['backup'] });
      void queryClient.invalidateQueries({ queryKey: ['restorations'] });
      void queryClient.invalidateQueries({ queryKey: ['restoration'] });
      void queryClient.invalidateQueries({ queryKey: ['schedules'] });
      void queryClient.invalidateQueries({ queryKey: ['automation'] });
      void queryClient.invalidateQueries({ queryKey: ['dashboard'] });
      void queryClient.invalidateQueries({ queryKey: ['storage'] });
      void queryClient.invalidateQueries({ queryKey: ['systems'] });
      void queryClient.invalidateQueries({ queryKey: ['system'] });
      void queryClient.invalidateQueries({ queryKey: ['accounts'] });
      void queryClient.invalidateQueries({ queryKey: ['account'] });
    }
  };

  const syncMutation = useMutation({
    mutationFn: () => api.syncNeubox(),
    onSuccess: (result) => {
      setFeedback({
        tone: result.status === 'OK' ? 'success' : 'warning',
        title: result.status === 'OK' ? 'Sincronización local completada' : 'Sincronización con incidencias',
        body: `${result.registered_count} registrados, ${result.reused_count} reutilizados, ${result.failed_count} fallidos y ${result.skipped_count} omitidos. No se realizaron operaciones remotas.`,
      });
      invalidate(true);
    },
    onError: (error) => {
      setFeedback({ tone: 'danger', title: 'Sincronización fallida', body: neuboxError(error, 'No fue posible sincronizar el repositorio NEUBOX piloto.') });
    },
  });

  const verifyMutation = useMutation({
    mutationFn: (backupId: string) => api.verifyNeuboxBackup(backupId),
    onSuccess: (result) => {
      setFeedback({
        tone: result.verified ? 'success' : 'warning',
        title: result.verified ? 'Paquete verificado localmente' : 'Verificación sin éxito',
        body: result.verified
          ? `Estado ${result.status}. Firma y manifiesto comprobados sin descifrar el contenido.${result.receipt_id ? ` Recibo: ${result.receipt_id}.` : ''}`
          : `${result.error_code ?? 'El paquete no superó la verificación local.'}`,
      });
      invalidate(true);
    },
    onError: (error) => {
      setFeedback({ tone: 'danger', title: 'Verificación fallida', body: neuboxError(error, 'No fue posible verificar el paquete NEUBOX piloto.') });
    },
  });

  const prepareMutation = useMutation({
    mutationFn: (backupId: string) => api.prepareNeuboxRestore(backupId),
    onSuccess: (result) => {
      setFeedback({
        tone: 'warning',
        title: result.reused ? 'Solicitud de restauración reutilizada' : 'Preparación de restauración registrada',
        body: `Estado ${result.status}. Código: ${result.failure_code ?? result.result ?? 'procedimiento controlado manual'}. No se descifró ni ejecutó ningún contenido; la solicitud ${result.restore_request_id} queda bloqueada.`,
        link: { to: `/restorations/${result.restore_request_id}`, label: 'Ver solicitud bloqueada' },
      });
      invalidate(true);
    },
    onError: (error) => {
      setFeedback({ tone: 'danger', title: 'Preparación no completada', body: neuboxError(error, 'No fue posible preparar la restauración controlada.') });
    },
  });

  const scheduleMutation = useMutation({
    mutationFn: () => {
      const payload: NeuboxScheduleCreate = {
        name: scheduleName.trim() || undefined,
        kind: 'INTERVAL',
        timezone: 'UTC',
        interval_minutes: Number(scheduleInterval),
        task_type: scheduleTask,
        enabled: scheduleEnabled,
      };
      return api.createNeuboxSchedule(payload);
    },
    onSuccess: (schedule) => {
      setFeedback({
        tone: 'success',
        title: 'Programación piloto creada',
        body: `${schedule.name} · ${enumLabel(schedule.task_type)} · ${enumLabel(schedule.execution_mode)}. Solo se ejecutará mediante un tick explícito de automatización; no se creó ningún Cron Job remoto.`,
        link: { to: '/automation', label: 'Abrir automatización' },
      });
      setScheduleName('');
      invalidate(true);
    },
    onError: (error) => {
      setFeedback({ tone: 'danger', title: 'Programación no creada', body: neuboxError(error, 'No fue posible crear la programación piloto.') });
    },
  });

  const submitSchedule = (event: FormEvent) => {
    event.preventDefault();
    const minutes = Number(scheduleInterval);
    if (!Number.isInteger(minutes) || minutes < 1 || minutes > 525600) {
      setFeedback({ tone: 'danger', title: 'Intervalo no válido', body: 'El intervalo debe ser un entero entre 1 y 525600 minutos.' });
      return;
    }
    scheduleMutation.mutate();
  };

  const overview = overviewQuery.data;
  const backups = backupsQuery.data;
  const events = eventsQuery.data ?? overview?.recent_events ?? [];
  const busyVerifyId = verifyMutation.isPending ? verifyMutation.variables : null;
  const busyPrepareId = prepareMutation.isPending ? prepareMutation.variables : null;

  return (
    <div>
      <PageHeader
        eyebrow="Protección"
        title="NEUBOX piloto"
        description="Repositorio verificado en modo local solo lectura: registro en catálogo, verificación sin descifrado y preparación de restauraciones controladas bloqueadas."
        actions={
          <>
            <Link to="/restorations" className="btn-secondary">
              <RotateCcw className="h-4 w-4" aria-hidden="true" />Restauraciones
            </Link>
            {canSync ? (
              <button type="button" className="btn-primary" onClick={() => syncMutation.mutate()} disabled={syncMutation.isPending || !overview?.configured}>
                <RefreshCw className={`h-4 w-4 ${syncMutation.isPending ? 'animate-spin' : ''}`} aria-hidden="true" />
                {syncMutation.isPending ? 'Sincronizando…' : 'Sincronizar'}
              </button>
            ) : null}
          </>
        }
      />

      {mode === 'mock' ? (
        <Notice tone="info" className="mb-4" title="Modo MOCK · demostración">
          Este panel usa un repositorio NEUBOX simulado en memoria. Los botones solo modifican datos demo y las respuestas se marcan como simuladas; no existe acceso a archivos reales ni a NEUBOX.
        </Notice>
      ) : null}

      <Notice tone="warning" className="mb-6" title="Alcance piloto de solo lectura">
        No se descargan paquetes remotos, no se eliminan objetos, no se activan Cron Jobs ni se modifica NEUBOX, el repositorio original o la base de datos. La verificación comprueba firma, manifiesto y cifrado sin descifrar; la preparación de restauración solo registra una solicitud bloqueada para procedimiento manual controlado.
      </Notice>

      {feedback ? (
        <Notice tone={feedback.tone} className="mb-6" title={feedback.title}>
          <p>{feedback.body}</p>
          {feedback.link ? <Link to={feedback.link.to} className="link mt-1 inline-flex text-xs">{feedback.link.label}</Link> : null}
        </Notice>
      ) : null}

      {overviewQuery.isLoading ? (
        <LoadingState rows={8} />
      ) : overviewQuery.isError || !overview ? (
        <Card><ErrorState error={overviewQuery.error} onRetry={() => void overviewQuery.refetch()} /></Card>
      ) : !overview.configured ? (
        <Card>
          <CardBody className="space-y-3">
            <Notice tone="warning" title="Repositorio piloto no configurado">
              No hay un repositorio NEUBOX piloto configurado en este entorno. Define las rutas absolutas de configuración en el servidor antes de usar esta sección.
            </Notice>
            {overview.error_code ? <p className="text-xs text-muted">Código: <span className="mono">{overview.error_code}</span></p> : null}
            {overview.notes.length ? (
              <ul className="list-disc space-y-1 pl-5 text-xs leading-5 text-muted">
                {overview.notes.map((note) => <li key={note}>{note}</li>)}
              </ul>
            ) : null}
          </CardBody>
        </Card>
      ) : (
        <>
          <div className="mb-6 flex flex-wrap items-center gap-2">
            <StatusBadge value={overview.status} />
            <Badge tone="accent" dot>{enumLabel(overview.execution_mode)}</Badge>
            <Badge tone={overview.simulated ? 'info' : 'success'} dot>{overview.simulated ? 'Respuestas simuladas' : 'Lectura local real'}</Badge>
            <Badge tone={overview.volume_bound ? 'success' : 'warning'} dot>{overview.volume_bound ? 'Volumen enlazado' : 'Volumen sin enlazar'}</Badge>
            <Badge tone={overview.journal_available ? 'success' : 'warning'} dot>{overview.journal_available ? 'Journal disponible' : 'Journal no disponible'}</Badge>
            {overview.simulated ? <span className="text-xs text-muted">Panel MOCK</span> : null}
          </div>

          {overview.status !== 'OK' || overview.gaps.length > 0 || overview.error_code ? (
            <Notice tone="warning" className="mb-6" title="Revisión necesaria del repositorio">
              {overview.error_code ? <p>Código: <span className="mono">{overview.error_code}</span></p> : null}
              {overview.gaps.length ? (
                <ul className="mt-1 list-disc space-y-1 pl-5">
                  {overview.gaps.map((gap) => (
                    <li key={`${gap.site_id}-${gap.source_id}-${gap.agent_id}`}>
                      {gap.site_id}/{gap.source_id} · {gap.agent_id}: faltan secuencias {gap.missing_sequences.join(', ') || '—'} (máximo verificado {gap.max_verified_sequence}).
                    </li>
                  ))}
                </ul>
              ) : null}
              {!overview.error_code && !overview.gaps.length ? <p>El estado del repositorio no es OK.</p> : null}
            </Notice>
          ) : null}

          <div className="mb-6 grid gap-4 sm:grid-cols-2 xl:grid-cols-4">
            <Card>
              <CardBody className="space-y-1.5">
                <div className="flex items-center justify-between gap-2">
                  <p className="text-xs font-medium uppercase tracking-wide text-muted">Paquetes verificados</p>
                  <ShieldCheck className="h-4 w-4 text-muted" aria-hidden="true" />
                </div>
                <p className="text-2xl font-semibold text-ink">{overview.verified_package_count} / {overview.package_count}</p>
                <p className="text-xs text-muted">{overview.pending_package_count} pendientes · {overview.failed_package_count} fallidos</p>
              </CardBody>
            </Card>
            <Card>
              <CardBody className="space-y-1.5">
                <div className="flex items-center justify-between gap-2">
                  <p className="text-xs font-medium uppercase tracking-wide text-muted">Catálogo</p>
                  <Archive className="h-4 w-4 text-muted" aria-hidden="true" />
                </div>
                <p className="text-2xl font-semibold text-ink">{overview.registered_artifact_count} artefactos</p>
                <p className="text-xs text-muted">{formatBytes(overview.sandbox_artifact_bytes)} en almacenamiento local</p>
              </CardBody>
            </Card>
            <Card>
              <CardBody className="space-y-1.5">
                <div className="flex items-center justify-between gap-2">
                  <p className="text-xs font-medium uppercase tracking-wide text-muted">Restauraciones piloto</p>
                  <Lock className="h-4 w-4 text-muted" aria-hidden="true" />
                </div>
                <p className="text-2xl font-semibold text-ink">{overview.restore_request_count} solicitudes</p>
                <p className="text-xs text-muted">{overview.blocked_restore_request_count} bloqueadas · ejecución no habilitada</p>
              </CardBody>
            </Card>
            <Card>
              <CardBody className="space-y-1.5">
                <div className="flex items-center justify-between gap-2">
                  <p className="text-xs font-medium uppercase tracking-wide text-muted">Repositorio</p>
                  <HardDrive className="h-4 w-4 text-muted" aria-hidden="true" />
                </div>
                <p className="text-2xl font-semibold text-ink">{formatBytes(overview.repository_package_bytes)}</p>
                <p className="text-xs text-muted">{overview.repository_initialized ? 'Inicializado' : 'No inicializado'} · volumen {overview.volume_id ?? 'sin enlazar'}</p>
              </CardBody>
            </Card>
          </div>

          <div className="mb-6 grid gap-4 sm:grid-cols-2">
            <Card>
              <CardBody className="flex items-center justify-between gap-3">
                <div>
                  <p className="text-xs font-medium uppercase tracking-wide text-muted">Última verificación</p>
                  <p className="mt-1 text-sm font-medium text-ink">{formatDateTime(overview.last_verified_at)}</p>
                  <p className="text-xs text-muted">{formatRelative(overview.last_verified_at)}</p>
                </div>
                <FileCheck2 className="h-5 w-5 text-muted" aria-hidden="true" />
              </CardBody>
            </Card>
            <Card>
              <CardBody className="flex items-center justify-between gap-3">
                <div>
                  <p className="text-xs font-medium uppercase tracking-wide text-muted">Última sincronización</p>
                  <p className="mt-1 text-sm font-medium text-ink">{formatDateTime(overview.last_sync_at)}</p>
                  <p className="text-xs text-muted">{formatRelative(overview.last_sync_at)}</p>
                </div>
                <Clock3 className="h-5 w-5 text-muted" aria-hidden="true" />
              </CardBody>
            </Card>
          </div>

          <div className="grid gap-6 xl:grid-cols-[minmax(0,1.35fr)_minmax(320px,0.65fr)]">
            <div className="space-y-6">
              <Card>
                <CardHeader
                  title="Paquetes del repositorio"
                  description="Solo se muestran metadatos verificables; el contenido permanece cifrado."
                  action={<Archive className="h-4 w-4 text-muted" aria-hidden="true" />}
                />
                {backupsQuery.isLoading ? (
                  <LoadingState rows={4} />
                ) : backupsQuery.isError || !backups ? (
                  <ErrorState error={backupsQuery.error} onRetry={() => void backupsQuery.refetch()} />
                ) : backups.items.length === 0 ? (
                  <EmptyState title="Sin paquetes visibles" description="El repositorio piloto no contiene paquetes verificados que mostrar." />
                ) : (
                  <div className="divide-y divide-line/70">
                    {backups.items.map((pkg) => (
                      <article key={pkg.backup_id} className="space-y-4 px-5 py-5">
                        <div className="flex flex-wrap items-start justify-between gap-3">
                          <div className="min-w-0">
                            <p className="text-sm font-semibold text-ink">{enumLabel(pkg.backup_type)} · secuencia {pkg.sequence_number}</p>
                            <p className="mono mt-0.5 break-all text-xs text-muted">{pkg.backup_id}</p>
                          </div>
                          <div className="flex flex-wrap items-center gap-2">
                            <StatusBadge value={pkg.state} />
                            {pkg.execution_mode ? <Badge tone="accent" dot>{enumLabel(pkg.execution_mode)}</Badge> : null}
                            <Badge tone={pkg.registered ? 'success' : 'warning'} dot>{packageStatusLabel(pkg)}</Badge>
                          </div>
                        </div>

                        <dl className="grid gap-x-6 gap-y-2 text-xs sm:grid-cols-2">
                          <div><dt className="text-muted">Cuenta / sitio / origen</dt><dd className="mono mt-0.5 break-all text-ink">{pkg.account_id} · {pkg.site_id} / {pkg.source_id}</dd></div>
                          <div><dt className="text-muted">Agente</dt><dd className="mono mt-0.5 break-all text-ink">{pkg.agent_id}</dd></div>
                          <div><dt className="text-muted">Recibido</dt><dd className="mt-0.5 text-ink">{formatDateTime(pkg.received_at)}</dd></div>
                          <div><dt className="text-muted">Verificado</dt><dd className="mt-0.5 text-ink">{formatDateTime(pkg.verified_at)}</dd></div>
                          <div><dt className="text-muted">Manifiesto</dt><dd className="mt-0.5 text-ink">{formatBytes(pkg.manifest_size_bytes)} · paquete {formatBytes(pkg.package_bytes)} · contenido {formatBytes(pkg.content_bytes)}</dd></div>
                          <div><dt className="text-muted">Registro en catálogo</dt><dd className="mt-0.5 text-ink">{pkg.artifact_id ? shortId(pkg.artifact_id, 18) : 'No registrado'}</dd></div>
                        </dl>

                        <div className="grid gap-2 rounded-xl border border-line bg-canvas/60 p-3 text-xs sm:grid-cols-2">
                          <div><p className="text-muted">SHA-256 del manifiesto</p><code className="mono mt-0.5 block break-all text-[0.68rem] text-ink">{pkg.manifest_sha256}</code></div>
                          <div><p className="text-muted">SHA-256 de la firma</p><code className="mono mt-0.5 block break-all text-[0.68rem] text-ink">{pkg.signature_sha256}</code></div>
                          <div><p className="text-muted">Referencia del paquete</p><code className="mono mt-0.5 block break-all text-[0.68rem] text-ink">{pkg.package_reference ?? '—'}</code></div>
                          <div><p className="text-muted">Referencia ACK</p><code className="mono mt-0.5 block break-all text-[0.68rem] text-ink">{pkg.ack_reference ?? '—'}</code></div>
                        </div>

                        {pkg.artifacts.length ? (
                          <div>
                            <p className="mb-1.5 text-xs font-medium text-muted">Artefactos declarados</p>
                            <ul className="space-y-1.5">
                              {pkg.artifacts.map((artifact) => (
                                <li key={artifact.name} className="flex flex-wrap items-center justify-between gap-2 rounded-xl border border-line bg-elevated/40 px-3 py-2 text-xs">
                                  <div className="min-w-0">
                                    <p className="mono break-all font-medium text-ink">{artifact.name}</p>
                                    <p className="mt-0.5 text-muted">cifrado {formatBytes(artifact.ciphertext_size_bytes)} · plano {formatBytes(artifact.plaintext_size_bytes)} · recibido {formatBytes(artifact.received_bytes)}</p>
                                    <p className="mono mt-0.5 break-all text-[0.65rem] text-muted">{artifact.ciphertext_sha256}</p>
                                  </div>
                                  <StatusBadge value={artifact.state} />
                                </li>
                              ))}
                            </ul>
                          </div>
                        ) : null}

                        <div className="flex flex-wrap items-center gap-2">
                          <Badge tone={pkg.catalog_status === 'VERIFIED' ? 'success' : 'neutral'}>Catálogo: {enumLabel(pkg.catalog_status)}</Badge>
                          <Badge tone={pkg.verification_status === 'VERIFIED' ? 'success' : 'neutral'}>Verificación: {enumLabel(pkg.verification_status)}</Badge>
                          <Badge tone={pkg.recovery_status === 'BLOCKED' ? 'warning' : 'neutral'}>Recuperación: {enumLabel(pkg.recovery_status)}</Badge>
                          {pkg.job_status ? <Badge tone="neutral">Trabajo: {enumLabel(pkg.job_status)}</Badge> : null}
                        </div>

                        {pkg.error_code || pkg.receipt_id ? (
                          <div className="space-y-1 text-xs">
                            {pkg.receipt_id ? <p className="text-muted">Recibo de verificación: <span className="mono break-all text-ink">{pkg.receipt_id}</span></p> : null}
                            {pkg.error_code ? <p className="text-danger">Incidencia: <span className="mono">{pkg.error_code}</span></p> : null}
                          </div>
                        ) : null}

                        {pkg.restore_failure_code ? (
                          <Notice tone="warning" title="Preparación de restauración bloqueada">
                            Código: <span className="mono">{pkg.restore_failure_code}</span>. No se descifró ni ejecutó contenido alguno. La solicitud requiere un procedimiento manual controlado fuera de la plataforma.
                          </Notice>
                        ) : null}

                        <div className="flex flex-wrap items-center gap-2">
                          {canVerify ? (
                            <button
                              type="button"
                              className="btn-secondary"
                              onClick={() => verifyMutation.mutate(pkg.backup_id)}
                              disabled={verifyMutation.isPending && busyVerifyId === pkg.backup_id}
                            >
                              <ShieldCheck className="h-4 w-4" aria-hidden="true" />
                              {verifyMutation.isPending && busyVerifyId === pkg.backup_id ? 'Verificando…' : 'Verificar localmente'}
                            </button>
                          ) : null}
                          {canPrepare && pkg.restore_request_id ? (
                            <Link to={`/restorations/${pkg.restore_request_id}`} className="btn-secondary">
                              <RotateCcw className="h-4 w-4" aria-hidden="true" />Ver restauración bloqueada
                            </Link>
                          ) : null}
                          {canPrepare && !pkg.restore_request_id ? (
                            <button
                              type="button"
                              className="btn-primary"
                              onClick={() => prepareMutation.mutate(pkg.backup_id)}
                              disabled={!pkg.ready_for_restore_preparation || (prepareMutation.isPending && busyPrepareId === pkg.backup_id)}
                              title={!pkg.ready_for_restore_preparation ? 'Sincroniza y verifica el paquete antes de preparar la restauración.' : undefined}
                            >
                              <RotateCcw className="h-4 w-4" aria-hidden="true" />
                              {prepareMutation.isPending && busyPrepareId === pkg.backup_id ? 'Preparando…' : 'Preparar restauración controlada'}
                            </button>
                          ) : null}
                          {pkg.registered && pkg.artifact_id ? (
                            <Link to={`/backups/${pkg.artifact_id}`} className="link text-xs">Abrir artefacto en catálogo</Link>
                          ) : !pkg.registered ? (
                            <span className="text-xs text-muted">Sincroniza el paquete para registrarlo en el catálogo y habilitar la preparación.</span>
                          ) : null}
                        </div>
                      </article>
                    ))}
                  </div>
                )}
              </Card>

              <Card>
                <CardHeader
                  title="Eventos recientes"
                  description="Trazabilidad de sincronizaciones, verificaciones y preparaciones piloto."
                  action={<Clock3 className="h-4 w-4 text-muted" aria-hidden="true" />}
                />
                {eventsQuery.isLoading ? (
                  <LoadingState rows={3} />
                ) : eventsQuery.isError && !overview.recent_events.length ? (
                  <ErrorState error={eventsQuery.error} onRetry={() => void eventsQuery.refetch()} />
                ) : events.length === 0 ? (
                  <EmptyState title="Sin eventos" description="Todavía no hay actividad NEUBOX registrada." />
                ) : (
                  <ul className="divide-y divide-line/70">
                    {events.map((event) => (
                      <li key={event.id} className="px-5 py-3.5">
                        <div className="flex flex-wrap items-center justify-between gap-2">
                          <p className="mono break-all text-xs font-medium text-ink">{event.action}</p>
                          <StatusBadge value={event.outcome} />
                        </div>
                        <p className="mt-1 text-xs text-muted">{event.actor} · {event.entity_type}/{shortId(event.entity_id, 18)} · {formatDateTime(event.created_at)}</p>
                        <p className="mt-1 break-words text-[0.68rem] text-muted">{eventSummary(event.details)}</p>
                      </li>
                    ))}
                  </ul>
                )}
              </Card>
            </div>

            <div className="space-y-6">
              <Card>
                <CardHeader title="Límites de la operación" description="Controles activos en este modo piloto." action={<Lock className="h-4 w-4 text-muted" aria-hidden="true" />} />
                <CardBody className="space-y-2.5">
                  {limitRows(overview.limits).map((row) => {
                    const safe = row.safeWhenTrue ? row.value : !row.value;
                    return (
                      <div key={row.label} className="flex items-center justify-between gap-3 text-xs">
                        <span className="text-muted">{row.label}</span>
                        <Badge tone={safe ? 'success' : 'danger'} dot>{row.value ? row.enabledText : row.disabledText}</Badge>
                      </div>
                    );
                  })}
                </CardBody>
              </Card>

              <Card>
                <CardHeader title="Cuentas del repositorio" action={<CheckCircle2 className="h-4 w-4 text-muted" aria-hidden="true" />} />
                {overview.accounts.length === 0 ? (
                  <EmptyState title="Sin cuentas" description="El journal no declara cuentas verificadas." />
                ) : (
                  <ul className="divide-y divide-line/70">
                    {overview.accounts.map((account) => (
                      <li key={account.id} className="space-y-1 px-5 py-3.5 text-xs">
                        <p className="mono break-all text-sm font-medium text-ink">{account.id}</p>
                        <p className="text-muted">Sitio/origen: <span className="mono text-ink">{account.site_id} / {account.source_id}</span></p>
                        <p className="text-muted">Agente: <span className="mono text-ink">{account.agent_id}</span></p>
                        <p className="text-muted">Claves de firma: <span className="mono break-all text-ink">{account.signing_key_ids.join(', ') || '—'}</span></p>
                      </li>
                    ))}
                  </ul>
                )}
              </Card>

              <Card>
                <CardHeader
                  title="Programación piloto"
                  description="Solo sincronización o verificación local mediante tick explícito; nunca Cron Jobs remotos."
                  action={<Plus className="h-4 w-4 text-muted" aria-hidden="true" />}
                />
                <CardBody className="space-y-4">
                  {overview.schedules.length === 0 ? (
                    <p className="text-xs text-muted">No hay programaciones piloto registradas.</p>
                  ) : (
                    <ul className="space-y-2">
                      {overview.schedules.map((schedule) => (
                        <li key={schedule.id} className="rounded-xl border border-line bg-elevated/40 p-3 text-xs">
                          <div className="flex flex-wrap items-center justify-between gap-2">
                            <p className="font-medium text-ink">{schedule.name}</p>
                            <StatusBadge value={schedule.enabled ? 'ACTIVE' : 'DISABLED'} />
                          </div>
                          <p className="mt-1 text-muted">{enumLabel(schedule.task_type)} · {schedule.kind === 'INTERVAL' ? `cada ${schedule.interval_minutes ?? '—'} min` : enumLabel(schedule.kind)} · <Badge tone="accent">{enumLabel(schedule.execution_mode)}</Badge></p>
                          <p className="mt-1 text-muted">Próxima ejecución: {formatDateTime(schedule.next_run_at)} · última: {formatDateTime(schedule.last_run_at)}</p>
                        </li>
                      ))}
                    </ul>
                  )}

                  {canSync ? (
                    <form className="space-y-3 border-t border-line pt-4" onSubmit={submitSchedule}>
                      <Field label="Nombre de la programación" htmlFor="neubox-schedule-name" hint="Opcional; se asigna un nombre por defecto si se deja vacío.">
                        <TextInput
                          id="neubox-schedule-name"
                          value={scheduleName}
                          onChange={(event) => setScheduleName(event.target.value)}
                          placeholder="NEUBOX sync and verify"
                          maxLength={160}
                        />
                      </Field>
                      <div className="grid gap-3 sm:grid-cols-2">
                        <Field label="Tarea local" htmlFor="neubox-schedule-task">
                          <SelectInput
                            id="neubox-schedule-task"
                            value={scheduleTask}
                            onChange={(event) => setScheduleTask(event.target.value as NeuboxScheduleCreate['task_type'])}
                          >
                            <option value="DOWNLOAD_BACKUP">Registrar/sincronizar paquetes locales</option>
                            <option value="VERIFY_BACKUP">Verificar paquetes sin descifrar</option>
                          </SelectInput>
                        </Field>
                        <Field label="Intervalo (minutos)" htmlFor="neubox-schedule-interval">
                          <TextInput
                            id="neubox-schedule-interval"
                            type="number"
                            min={1}
                            max={525600}
                            value={scheduleInterval}
                            onChange={(event) => setScheduleInterval(event.target.value)}
                          />
                        </Field>
                      </div>
                      <CheckboxField
                        label="Programación habilitada"
                        description="Se ejecuta solo al invocar un tick explícito de automatización."
                        checked={scheduleEnabled}
                        onChange={setScheduleEnabled}
                      />
                      <button
                        type="submit"
                        className="btn-secondary w-full justify-center"
                        disabled={scheduleMutation.isPending || overview.registered_artifact_count === 0}
                        title={overview.registered_artifact_count === 0 ? 'Sincroniza al menos un paquete antes de programar una ventana local.' : undefined}
                      >
                        <Plus className="h-4 w-4" aria-hidden="true" />
                        {scheduleMutation.isPending ? 'Creando…' : 'Crear programación PILOT'}
                      </button>
                      {overview.registered_artifact_count === 0 ? (
                        <p className="text-xs text-muted">Sincroniza al menos un paquete NEUBOX antes de crear una programación piloto.</p>
                      ) : null}
                    </form>
                  ) : null}
                </CardBody>
              </Card>

              <Card>
                <CardBody className="space-y-2 text-xs leading-5 text-muted">
                  {overview.notes.map((note) => <p key={note}>{note}</p>)}
                  <p>Modo de interfaz: {mode === 'mock' ? 'MOCK (demostración en memoria)' : 'LOCAL DEMO (API local)'}.</p>
                </CardBody>
              </Card>
            </div>
          </div>
        </>
      )}
    </div>
  );
}
