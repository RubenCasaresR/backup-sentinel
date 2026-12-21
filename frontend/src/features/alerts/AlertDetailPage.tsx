import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { AlertTriangle, ArrowLeft, CheckCircle2, HardDrive, Server } from 'lucide-react';
import { useState } from 'react';
import { Link, useParams } from 'react-router-dom';
import { ApiError } from '@/api/client';
import { useApi } from '@/hooks/useApi';
import { useAuth } from '@/app/AuthProvider';
import { useDocumentTitle } from '@/hooks/useDocumentTitle';
import { PageHeader } from '@/components/ui/PageHeader';
import { Card, CardBody, CardHeader } from '@/components/ui/Card';
import { Badge, StatusBadge } from '@/components/ui/Badge';
import { DetailItem, DetailList } from '@/components/ui/DetailList';
import { TextArea } from '@/components/ui/Field';
import { LoadingState } from '@/components/ui/LoadingState';
import { ErrorState } from '@/components/ui/ErrorState';
import { Notice } from '@/components/ui/Notice';
import { enumLabel, statusTone } from '@/lib/status';
import { formatDateTime, shortId } from '@/lib/format';

export function AlertDetailPage() {
  const { alertId = '' } = useParams();
  const { api, mode } = useApi();
  const { hasPermission } = useAuth();
  const canWrite = hasPermission('alerts.write');
  const queryClient = useQueryClient();
  const [evidence, setEvidence] = useState('');
  const [actionError, setActionError] = useState<string | null>(null);
  const [actionSuccess, setActionSuccess] = useState<string | null>(null);
  useDocumentTitle('Detalle de alerta');

  const alertQuery = useQuery({
    queryKey: ['alert', mode, alertId],
    queryFn: () => api.getAlert(alertId),
    enabled: Boolean(alertId),
  });
  const alert = alertQuery.data;
  const systemQuery = useQuery({
    queryKey: ['system', mode, alert?.system_id],
    queryFn: () => api.getSystem(alert!.system_id!),
    enabled: Boolean(alert?.system_id),
  });
  const storageQuery = useQuery({
    queryKey: ['storage', mode, alert?.storage_location_id],
    queryFn: () => api.getStorage(alert!.storage_location_id!),
    enabled: Boolean(alert?.storage_location_id),
  });

  const actionMutation = useMutation({
    mutationFn: (action: 'ACKNOWLEDGE' | 'RESOLVE') =>
      api.updateAlert(alertId, {
        action,
        evidence: action === 'RESOLVE' ? evidence.trim() : null,
      }),
    onMutate: () => {
      setActionError(null);
      setActionSuccess(null);
    },
    onSuccess: (updated) => {
      queryClient.setQueryData(['alert', mode, alertId], updated);
      void queryClient.invalidateQueries({ queryKey: ['alerts'] });
      void queryClient.invalidateQueries({ queryKey: ['notifications'] });
      void queryClient.invalidateQueries({ queryKey: ['monitoring'] });
      void queryClient.invalidateQueries({ queryKey: ['automation'] });
      setActionSuccess(updated.status === 'RESOLVED' ? 'Alerta resuelta con evidencia registrada.' : 'Alerta reconocida.');
    },
    onError: (error) => setActionError(error instanceof ApiError ? error.message : 'No fue posible actualizar la alerta.'),
  });

  const acknowledge = () => actionMutation.mutate('ACKNOWLEDGE');
  const resolve = () => {
    if (evidence.trim().length < 5) {
      setActionError('Para resolver la alerta escribe una evidencia de al menos 5 caracteres.');
      return;
    }
    actionMutation.mutate('RESOLVE');
  };

  if (alertQuery.isLoading) return <LoadingState rows={7} />;
  if (alertQuery.isError || !alert) {
    return (
      <div>
        <Link to="/alerts" className="link mb-5 inline-flex items-center gap-1 text-xs"><ArrowLeft className="h-3.5 w-3.5" aria-hidden="true" />Volver a alertas</Link>
        <Card><ErrorState error={alertQuery.error} onRetry={() => void alertQuery.refetch()} /></Card>
      </div>
    );
  }

  const tone = statusTone(alert.severity);

  return (
    <div>
      <PageHeader
        eyebrow="Alerta"
        title={alert.title}
        description={`${alert.category} · registrada ${formatDateTime(alert.created_at)}`}
        actions={<Link to="/alerts" className="btn-secondary"><ArrowLeft className="h-4 w-4" aria-hidden="true" />Volver a alertas</Link>}
      />

      <div className="mb-6 flex flex-wrap items-center gap-2">
        <StatusBadge value={alert.severity} />
        <StatusBadge value={alert.status} />
        <Badge tone={tone === 'danger' ? 'danger' : tone === 'warning' ? 'warning' : 'info'}>{enumLabel(alert.severity)}</Badge>
        <span className="mono text-[0.68rem] text-muted">{shortId(alert.id, 16)}</span>
      </div>

      <Notice tone="info" className="mb-6" title="Gestión local de alertas">
        El reconocimiento y la resolución se guardan en la base local. La resolución exige evidencia y no ejecuta runbooks, no contacta sistemas ni demuestra que el incidente real haya terminado.
      </Notice>

      {actionError ? <Notice tone="danger" className="mb-6" title="No se actualizó la alerta">{actionError}</Notice> : null}
      {actionSuccess ? <Notice tone="success" className="mb-6" title="Alerta actualizada">{actionSuccess}</Notice> : null}

      <div className="grid gap-6 xl:grid-cols-[minmax(0,1.1fr)_minmax(300px,0.7fr)]">
        <Card>
          <CardHeader title="Mensaje de la alerta" action={<AlertTriangle className={`h-4 w-4 ${tone === 'danger' ? 'text-danger' : tone === 'warning' ? 'text-warning' : 'text-info'}`} aria-hidden="true" />} />
          <CardBody>
            <p className="whitespace-pre-wrap text-sm leading-6 text-ink">{alert.message}</p>
            <DetailList className="mt-6">
              <DetailItem label="Categoría">{alert.category}</DetailItem>
              <DetailItem label="Estado">{enumLabel(alert.status)}</DetailItem>
              <DetailItem label="Origen">{alert.system_id ? 'Sistema administrado' : alert.storage_location_id ? 'Almacenamiento' : 'Sistema / consola'}</DetailItem>
              <DetailItem label="Creada">{formatDateTime(alert.created_at)}</DetailItem>
              <DetailItem label="Actualizada">{formatDateTime(alert.updated_at)}</DetailItem>
              <DetailItem label="Resuelta">{alert.resolved_at ? formatDateTime(alert.resolved_at) : 'No resuelta'}</DetailItem>
            </DetailList>
          </CardBody>
        </Card>

        <div className="space-y-6">
          <Card>
            <CardHeader title="Contexto" />
            <CardBody className="space-y-4">
              <div>
                <p className="mb-1 flex items-center gap-2 text-xs font-semibold text-muted"><Server className="h-3.5 w-3.5" aria-hidden="true" />Sistema</p>
                {alert.system_id ? (systemQuery.isLoading ? <p className="text-sm text-muted">Cargando…</p> : systemQuery.data ? <Link to={`/systems/${systemQuery.data.id}`} className="link text-sm">{systemQuery.data.name}</Link> : <p className="mono text-xs text-muted">{alert.system_id}</p>) : <p className="text-sm text-muted">No asociado</p>}
              </div>
              <div>
                <p className="mb-1 flex items-center gap-2 text-xs font-semibold text-muted"><HardDrive className="h-3.5 w-3.5" aria-hidden="true" />Almacenamiento</p>
                {alert.storage_location_id ? (storageQuery.isLoading ? <p className="text-sm text-muted">Cargando…</p> : storageQuery.data ? <Link to={`/storage/${storageQuery.data.id}`} className="link text-sm">{storageQuery.data.name}</Link> : <p className="mono text-xs text-muted">{alert.storage_location_id}</p>) : <p className="text-sm text-muted">No asociado</p>}
              </div>
              <div className="border-t border-line pt-4">
                <label htmlFor="alert-evidence" className="field-label">Evidencia de resolución</label>
                <TextArea
                  id="alert-evidence"
                  value={evidence}
                  onChange={(event) => setEvidence(event.target.value)}
                  placeholder="Describe la comprobación o el motivo de cierre (mínimo 5 caracteres)."
                  disabled={alert.status === 'RESOLVED' || actionMutation.isPending}
                />
                <div className="mt-3 grid gap-2">
                  {canWrite ? (
                    <button
                      type="button"
                      className="btn-secondary w-full"
                      onClick={acknowledge}
                      disabled={alert.status !== 'OPEN' || actionMutation.isPending}
                    >
                      <CheckCircle2 className="h-4 w-4" aria-hidden="true" />Reconocer alerta
                    </button>
                  ) : null}
                  {canWrite ? (
                    <button
                      type="button"
                      className="btn-primary w-full"
                      onClick={resolve}
                      disabled={alert.status === 'RESOLVED' || actionMutation.isPending}
                    >
                      <CheckCircle2 className="h-4 w-4" aria-hidden="true" />Resolver con evidencia
                    </button>
                  ) : null}
                </div>
                <p className="mt-2 text-center text-[0.68rem] text-muted">La resolución solo cambia el estado local de la alerta.</p>
              </div>
            </CardBody>
          </Card>
          <Card>
            <CardBody className="text-xs leading-5 text-muted">
              Una alerta demo no acredita salud operativa. No se envían notificaciones, no se ejecutan runbooks y no se ha validado el estado del entorno real.
            </CardBody>
          </Card>
        </div>
      </div>
    </div>
  );
}
