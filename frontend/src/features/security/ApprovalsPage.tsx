import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { CheckCircle2, ClipboardCheck, Plus, ShieldOff } from 'lucide-react';
import { useState, type FormEvent } from 'react';
import { ApiError } from '@/api/client';
import { useApi } from '@/hooks/useApi';
import { useAuth } from '@/app/AuthProvider';
import { useDocumentTitle } from '@/hooks/useDocumentTitle';
import type { Approval, ApprovalDecision, ApprovalStatus, SensitiveOperation } from '@/types/api';
import { APPROVAL_STATUSES, SENSITIVE_OPERATIONS } from '@/types/api';
import { enumLabel } from '@/lib/status';
import { formatDateTime, shortId } from '@/lib/format';
import { PageHeader } from '@/components/ui/PageHeader';
import { Card } from '@/components/ui/Card';
import { Badge, StatusBadge } from '@/components/ui/Badge';
import { SelectInput, Field, TextArea, TextInput } from '@/components/ui/Field';
import { Modal } from '@/components/ui/Modal';
import { Notice } from '@/components/ui/Notice';
import { Pagination } from '@/components/ui/Pagination';
import { LoadingState } from '@/components/ui/LoadingState';
import { ErrorState } from '@/components/ui/ErrorState';
import { EmptyState } from '@/components/ui/EmptyState';

const OPERATION_TONES: Record<SensitiveOperation, 'danger' | 'warning' | 'info' | 'neutral'> = {
  RESTORE_REAL: 'danger',
  DELETE_BACKUP: 'danger',
  REMOTE_CLEANUP: 'danger',
  RETENTION_EXECUTE: 'danger',
  REPLICATE_REAL: 'warning',
  NEUBOX_CONNECT: 'warning',
  EXECUTE_COMMAND: 'danger',
  MODIFY_CREDENTIALS: 'warning',
  ENABLE_REAL_ENGINE: 'danger',
};

export function ApprovalsPage() {
  useDocumentTitle('Aprobaciones');
  const { api, mode } = useApi();
  const { user: currentUser, hasPermission } = useAuth();
  const queryClient = useQueryClient();
  const [page, setPage] = useState(1);
  const [status, setStatus] = useState<ApprovalStatus | ''>('PENDING');
  const [operation, setOperation] = useState<SensitiveOperation | ''>('');
  const [createOpen, setCreateOpen] = useState(false);
  const [decisionTarget, setDecisionTarget] = useState<Approval | null>(null);
  const [decision, setDecision] = useState<ApprovalDecision>('APPROVE');
  const [form, setForm] = useState({
    operation: 'RESTORE_REAL' as SensitiveOperation,
    resource_type: 'restoration',
    resource_id: '',
    reason: '',
    ttl_hours: 24,
  });
  const [formError, setFormError] = useState<string | null>(null);
  const [decisionReason, setDecisionReason] = useState('');
  const [decisionError, setDecisionError] = useState<string | null>(null);

  const approvalsQuery = useQuery({
    queryKey: ['approvals', mode, page, status, operation],
    queryFn: () =>
      api.listApprovals({
        page,
        page_size: 20,
        status: status || undefined,
        operation: operation || undefined,
      }),
  });

  const createMutation = useMutation({
    mutationFn: () =>
      api.createApproval({
        operation: form.operation,
        resource_type: form.resource_type.trim(),
        resource_id: form.resource_id.trim() || null,
        reason: form.reason.trim(),
        ttl_hours: form.ttl_hours,
      }),
    onSuccess: () => {
      void queryClient.invalidateQueries({ queryKey: ['approvals'] });
      void queryClient.invalidateQueries({ queryKey: ['security'] });
      setCreateOpen(false);
      setForm({ operation: 'RESTORE_REAL', resource_type: 'restoration', resource_id: '', reason: '', ttl_hours: 24 });
    },
    onError: (error) => setFormError(error instanceof ApiError ? error.message : 'No fue posible crear la solicitud.'),
  });

  const decisionMutation = useMutation({
    mutationFn: () => {
      if (!decisionTarget) throw new Error('Sin solicitud seleccionada');
      return api.decideApproval(decisionTarget.id, { decision, reason: decisionReason.trim() });
    },
    onSuccess: () => {
      void queryClient.invalidateQueries({ queryKey: ['approvals'] });
      void queryClient.invalidateQueries({ queryKey: ['security'] });
      setDecisionTarget(null);
      setDecisionReason('');
      setDecisionError(null);
    },
    onError: (error) => setDecisionError(error instanceof ApiError ? error.message : 'No fue posible registrar la decisión.'),
  });

  const submitCreate = (event: FormEvent) => {
    event.preventDefault();
    if (form.reason.trim().length < 5 || form.resource_type.trim().length < 2) {
      setFormError('Indica el recurso y un motivo de al menos 5 caracteres.');
      return;
    }
    setFormError(null);
    createMutation.mutate();
  };

  return (
    <div>
      <PageHeader
        eyebrow="Operaciones sensibles"
        title="Aprobaciones"
        description="Solicitudes de doble control para operaciones que permanecen bloqueadas. Aprobar no ejecuta ni habilita ejecución real."
        actions={
          hasPermission('approvals.create') ? (
            <button type="button" className="btn-primary" onClick={() => { setFormError(null); setCreateOpen(true); }}>
              <Plus className="h-4 w-4" aria-hidden="true" />
              Nueva solicitud
            </button>
          ) : null
        }
      />

      <Notice tone="danger" className="mb-6" title="Ejecución real deshabilitada">
        El backend devuelve siempre <span className="mono">execution_allowed=false</span> y <span className="mono">blocked_reason=effective_simulation_only</span>. No existe un endpoint de ejecución de operaciones aprobadas.
      </Notice>

      <Card>
        <div className="flex flex-col gap-3 border-b border-line p-4 sm:flex-row sm:items-center">
          <div className="sm:w-48">
            <label className="sr-only" htmlFor="approval-status">Estado</label>
            <SelectInput id="approval-status" value={status} onChange={(event) => { setStatus(event.target.value as ApprovalStatus | ''); setPage(1); }}>
              <option value="">Todos los estados</option>
              {APPROVAL_STATUSES.map((item) => <option key={item} value={item}>{enumLabel(item)}</option>)}
            </SelectInput>
          </div>
          <div className="sm:w-56">
            <label className="sr-only" htmlFor="approval-operation">Operación</label>
            <SelectInput id="approval-operation" value={operation} onChange={(event) => { setOperation(event.target.value as SensitiveOperation | ''); setPage(1); }}>
              <option value="">Todas las operaciones</option>
              {SENSITIVE_OPERATIONS.map((item) => <option key={item} value={item}>{enumLabel(item)}</option>)}
            </SelectInput>
          </div>
          <span className="text-xs text-muted sm:ml-auto">{approvalsQuery.data?.total ?? 0} solicitudes</span>
        </div>

        {approvalsQuery.isLoading ? <LoadingState /> : approvalsQuery.isError ? (
          <ErrorState error={approvalsQuery.error} onRetry={() => void approvalsQuery.refetch()} />
        ) : approvalsQuery.data?.items.length ? (
          <>
            <div className="table-shell">
              <table className="data-table min-w-[980px]">
                <thead><tr><th>Solicitud</th><th>Solicitante</th><th>Recurso</th><th>Estado</th><th>Creada / expira</th><th>Ejecución</th><th aria-label="Acciones" /></tr></thead>
                <tbody>
                  {approvalsQuery.data.items.map((approval) => (
                    <tr key={approval.id}>
                      <td>
                        <p className="font-medium text-ink">{approval.reason}</p>
                        <div className="mt-1 flex flex-wrap items-center gap-1.5">
                          <Badge tone={OPERATION_TONES[approval.operation]}>{enumLabel(approval.operation)}</Badge>
                          <span className="mono text-[0.62rem] text-muted">{shortId(approval.id, 12)}</span>
                        </div>
                      </td>
                      <td>
                        <p className="text-xs text-ink">{approval.requester_username}</p>
                        {approval.approver_username ? <p className="mt-0.5 text-[0.68rem] text-muted">Decidió: {approval.approver_username}</p> : null}
                      </td>
                      <td>
                        <p className="text-xs text-ink">{approval.resource_type}</p>
                        <p className="mono mt-0.5 text-[0.62rem] text-muted">{approval.resource_id ?? '—'}</p>
                      </td>
                      <td>
                        <StatusBadge value={approval.status} />
                        {approval.decision_reason ? <p className="mt-1 max-w-[14rem] text-[0.68rem] leading-4 text-muted">{approval.decision_reason}</p> : null}
                      </td>
                      <td className="whitespace-nowrap text-xs text-muted">
                        <p>{formatDateTime(approval.created_at)}</p>
                        <p className="mt-0.5">Expira {formatDateTime(approval.expires_at)}</p>
                      </td>
                      <td>
                        <Badge tone={approval.execution_allowed ? 'danger' : 'neutral'}>
                          <ShieldOff className="h-3 w-3" aria-hidden="true" />
                          {approval.execution_allowed ? 'Permitida' : 'Bloqueada'}
                        </Badge>
                        <p className="mono mt-1 text-[0.62rem] text-muted">{approval.blocked_reason}</p>
                      </td>
                      <td className="text-right">
                        {approval.status === 'PENDING' && hasPermission('approvals.decide') ? (
                          approval.requester_id === currentUser?.id ? (
                            <Badge tone="warning">Solicitud propia</Badge>
                          ) : (
                            <button
                              type="button"
                              className="btn-secondary !px-2.5 !py-1.5 text-xs"
                              onClick={() => {
                                setDecisionTarget(approval);
                                setDecision('APPROVE');
                                setDecisionReason('');
                                setDecisionError(null);
                              }}
                            >
                              <ClipboardCheck className="h-3.5 w-3.5" aria-hidden="true" />
                              Decidir
                            </button>
                          )
                        ) : <span className="text-xs text-muted">—</span>}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
            {approvalsQuery.data ? <Pagination page={approvalsQuery.data.page} pages={approvalsQuery.data.pages} total={approvalsQuery.data.total} pageSize={approvalsQuery.data.page_size} onPageChange={setPage} /> : null}
          </>
        ) : (
          <EmptyState title="Sin solicitudes" description="No hay solicitudes de aprobación que coincidan con el filtro." />
        )}
      </Card>

      <Modal
        open={createOpen}
        onClose={() => setCreateOpen(false)}
        title="Nueva solicitud de operación sensible"
        description="La solicitud queda pendiente y auditada. La aprobación no desbloquea la ejecución real."
        footer={
          <>
            <button type="button" className="btn-secondary" onClick={() => setCreateOpen(false)} disabled={createMutation.isPending}>Cancelar</button>
            <button type="submit" form="approval-form" className="btn-primary" disabled={createMutation.isPending}>
              {createMutation.isPending ? 'Creando…' : 'Crear solicitud'}
            </button>
          </>
        }
      >
        <form id="approval-form" className="space-y-4" onSubmit={submitCreate}>
          {formError ? <Notice tone="danger">{formError}</Notice> : null}
          <div className="grid gap-4 sm:grid-cols-2">
            <Field label="Operación" htmlFor="approval-operation-create">
              <SelectInput id="approval-operation-create" value={form.operation} onChange={(event) => setForm({ ...form, operation: event.target.value as SensitiveOperation })}>
                {SENSITIVE_OPERATIONS.map((item) => <option key={item} value={item}>{enumLabel(item)}</option>)}
              </SelectInput>
            </Field>
            <Field label="Tipo de recurso" htmlFor="approval-resource-type" hint="Ejemplo: restoration, backup_artifact, storage_location.">
              <TextInput id="approval-resource-type" value={form.resource_type} onChange={(event) => setForm({ ...form, resource_type: event.target.value })} />
            </Field>
            <Field label="ID del recurso" htmlFor="approval-resource-id" hint="Opcional.">
              <TextInput id="approval-resource-id" value={form.resource_id} onChange={(event) => setForm({ ...form, resource_id: event.target.value })} />
            </Field>
            <Field label="Vigencia (horas)" htmlFor="approval-ttl" hint="Entre 1 y 168 horas.">
              <TextInput id="approval-ttl" type="number" min={1} max={168} value={form.ttl_hours} onChange={(event) => setForm({ ...form, ttl_hours: Number(event.target.value) })} />
            </Field>
          </div>
          <Field label="Motivo" htmlFor="approval-reason" hint="Se registra en la auditoría y la solicitud.">
            <TextArea id="approval-reason" value={form.reason} onChange={(event) => setForm({ ...form, reason: event.target.value })} placeholder="Describe el alcance y la justificación de la operación." />
          </Field>
          <Notice tone="info" title="Autoaprobación bloqueada">
            El solicitante no puede aprobar su propia solicitud. Se requiere otra cuenta con permiso de decisión.
          </Notice>
        </form>
      </Modal>

      <Modal
        open={decisionTarget !== null}
        onClose={() => setDecisionTarget(null)}
        title="Registrar decisión"
        description={decisionTarget ? `${decisionTarget.operation} · ${decisionTarget.resource_type} · ${decisionTarget.requester_username}` : undefined}
        size="sm"
        footer={
          <>
            <button type="button" className="btn-secondary" onClick={() => setDecisionTarget(null)} disabled={decisionMutation.isPending}>Cancelar</button>
            <button type="submit" form="approval-decision-form" className="btn-primary" disabled={decisionMutation.isPending}>
              <CheckCircle2 className="h-4 w-4" aria-hidden="true" />
              {decisionMutation.isPending ? 'Registrando…' : 'Registrar decisión'}
            </button>
          </>
        }
      >
        <form
          id="approval-decision-form"
          className="space-y-4"
          onSubmit={(event) => {
            event.preventDefault();
            if (decisionReason.trim().length < 5) {
              setDecisionError('El motivo de la decisión debe tener al menos 5 caracteres.');
              return;
            }
            setDecisionError(null);
            decisionMutation.mutate();
          }}
        >
          {decisionError ? <Notice tone="danger">{decisionError}</Notice> : null}
          <Field label="Decisión" htmlFor="approval-decision">
            <SelectInput id="approval-decision" value={decision} onChange={(event) => setDecision(event.target.value as ApprovalDecision)}>
              <option value="APPROVE">Aprobar</option>
              <option value="REJECT">Rechazar</option>
            </SelectInput>
          </Field>
          <Field label="Motivo" htmlFor="approval-decision-reason" hint="Se registra en la auditoría.">
            <TextArea id="approval-decision-reason" value={decisionReason} onChange={(event) => setDecisionReason(event.target.value)} />
          </Field>
          <Notice tone="warning" title="Recordatorio">
            Aunque se apruebe, la ejecución real seguirá bloqueada en este entorno.
          </Notice>
        </form>
      </Modal>
    </div>
  );
}
