import { useMutation, useQuery } from '@tanstack/react-query';
import { LockKeyhole, Plus, Search, ShieldCheck, TimerReset } from 'lucide-react';
import { useMemo, useState } from 'react';
import { useSearchParams } from 'react-router-dom';
import { ApiError } from '@/api/client';
import { useApi } from '@/hooks/useApi';
import { useAuth } from '@/app/AuthProvider';
import { useDocumentTitle } from '@/hooks/useDocumentTitle';
import type { RetentionPlan } from '@/types/api';
import { enumLabel } from '@/lib/status';
import { formatBytes, formatDateTime, formatNumber, shortId } from '@/lib/format';
import { PageHeader } from '@/components/ui/PageHeader';
import { Card, CardBody, CardHeader } from '@/components/ui/Card';
import { StatCard } from '@/components/ui/StatCard';
import { Badge, StatusBadge } from '@/components/ui/Badge';
import { Field, SelectInput } from '@/components/ui/Field';
import { SearchField } from '@/components/ui/SearchField';
import { LoadingState } from '@/components/ui/LoadingState';
import { ErrorState } from '@/components/ui/ErrorState';
import { EmptyState } from '@/components/ui/EmptyState';
import { Notice } from '@/components/ui/Notice';
import { PolicyFormModal } from '@/features/retention/PolicyForm';

export function RetentionPage() {
  useDocumentTitle('Retención');
  const { api, mode } = useApi();
  const { hasPermission } = useAuth();
  const canWrite = hasPermission('policies.write');
  const canPreview = hasPermission('retention.preview');
  const [searchParams] = useSearchParams();
  const [search, setSearch] = useState('');
  const [selectedSystem, setSelectedSystem] = useState('');
  const [selectedPolicy, setSelectedPolicy] = useState(searchParams.get('policy') ?? '');
  const [createOpen, setCreateOpen] = useState(false);
  const [plan, setPlan] = useState<RetentionPlan | null>(null);
  const [previewError, setPreviewError] = useState<string | null>(null);

  const policiesQuery = useQuery({
    queryKey: ['policies', mode, 'retention-page'],
    queryFn: () => api.listPolicies({ page: 1, page_size: 100 }),
  });
  const systemsQuery = useQuery({
    queryKey: ['systems', mode, 'retention-page'],
    queryFn: () => api.listSystems({ page: 1, page_size: 100 }),
  });
  const systemsById = useMemo(
    () => new Map(systemsQuery.data?.items.map((system) => [system.id, system]) ?? []),
    [systemsQuery.data],
  );
  const filteredPolicies = useMemo(() => {
    const term = search.trim().toLowerCase();
    return (policiesQuery.data?.items ?? []).filter((policy) => {
      if (selectedSystem && policy.system_id !== selectedSystem) return false;
      if (!term) return true;
      return [policy.name, systemsById.get(policy.system_id)?.name, policy.frequency].filter(Boolean).join(' ').toLowerCase().includes(term);
    });
  }, [policiesQuery.data, search, selectedSystem, systemsById]);

  const previewMutation = useMutation({
    mutationFn: () =>
      api.previewRetention({
        system_id: selectedSystem || null,
        policy_id: selectedPolicy || null,
        dry_run: true,
      }),
    onSuccess: (response) => {
      setPlan(response);
      setPreviewError(null);
    },
    onError: (error) => setPreviewError(error instanceof ApiError ? error.message : 'No fue posible generar la vista previa.'),
  });

  const activePolicies = (policiesQuery.data?.items ?? []).filter((policy) => policy.enabled).length;
  const selectedPolicyData = policiesQuery.data?.items.find((policy) => policy.id === selectedPolicy);

  return (
    <div>
      <PageHeader
        eyebrow="Políticas y retención"
        title="Retención no destructiva"
        description="Revisa políticas declaradas y calcula qué artefactos podrían quedar fuera de la ventana de conservación. La ejecución de eliminación está deshabilitada."
        actions={canWrite ? <button type="button" className="btn-primary" onClick={() => setCreateOpen(true)}><Plus className="h-4 w-4" aria-hidden="true" />Nueva política</button> : undefined}
      />

      <div className="mb-6 grid gap-4 sm:grid-cols-3">
        <StatCard label="Políticas declaradas" value={formatNumber(policiesQuery.data?.total ?? 0)} hint="Metadatos locales del catálogo" icon={TimerReset} tone="accent" />
        <StatCard label="Políticas habilitadas" value={formatNumber(activePolicies)} hint="No implican planificación real" icon={ShieldCheck} tone="success" />
        <StatCard label="Ejecución de borrado" value="Bloqueada" hint="Solo se permite dry-run" icon={LockKeyhole} tone="warning" />
      </div>

      <Notice tone="warning" className="mb-6" title="La retención no elimina datos">
        La API expone únicamente una vista previa. Si se solicitara ejecución, el backend respondería con un bloqueo. La UI no ofrece un botón de borrado.
      </Notice>

      <div className="grid gap-6 xl:grid-cols-[minmax(0,0.95fr)_minmax(380px,1.15fr)]">
        <Card>
          <CardHeader
            title="Políticas de respaldo"
            description={`${filteredPolicies.length} políticas visibles`}
            action={<Badge tone="neutral">{enumLabel('SIMULATED')}</Badge>}
          />
          <div className="flex flex-col gap-2 border-b border-line p-4 sm:flex-row">
            <SearchField value={search} onChange={setSearch} placeholder="Buscar política o sistema…" />
            <div className="sm:w-48">
              <label className="sr-only" htmlFor="retention-system-filter">Sistema</label>
              <SelectInput
                id="retention-system-filter"
                value={selectedSystem}
                onChange={(event) => {
                  setSelectedSystem(event.target.value);
                  setSelectedPolicy('');
                  setPlan(null);
                }}
              >
                <option value="">Todos los sistemas</option>
                {systemsQuery.data?.items.map((system) => <option key={system.id} value={system.id}>{system.name}</option>)}
              </SelectInput>
            </div>
          </div>

          {policiesQuery.isLoading ? <LoadingState /> : policiesQuery.isError ? (
            <ErrorState error={policiesQuery.error} onRetry={() => void policiesQuery.refetch()} />
          ) : filteredPolicies.length ? (
            <div className="divide-y divide-line/70">
              {filteredPolicies.map((policy) => (
                <button
                  key={policy.id}
                  type="button"
                  className={selectedPolicy === policy.id ? 'block w-full bg-accent/5 px-5 py-4 text-left transition' : 'block w-full px-5 py-4 text-left transition hover:bg-elevated/50'}
                  onClick={() => {
                    setSelectedPolicy(policy.id);
                    setPlan(null);
                    setPreviewError(null);
                  }}
                >
                  <div className="flex items-start justify-between gap-3">
                    <div className="min-w-0">
                      <p className="text-sm font-semibold text-ink">{policy.name}</p>
                      <p className="mt-0.5 text-xs text-muted">{systemsById.get(policy.system_id)?.name ?? shortId(policy.system_id)} · {enumLabel(policy.frequency)} · {policy.backup_type}</p>
                    </div>
                    <StatusBadge value={policy.enabled ? 'ACTIVE' : 'DISABLED'} />
                  </div>
                  <div className="mt-3 grid grid-cols-3 gap-2 text-[0.68rem] text-muted">
                    <span><strong className="block text-ink">{policy.retention_days} d</strong>diaria</span>
                    <span><strong className="block text-ink">{policy.weekly_retention_weeks} sem</strong>semanal</span>
                    <span><strong className="block text-ink">{policy.monthly_retention_months} m</strong>mensual</span>
                  </div>
                </button>
              ))}
            </div>
          ) : <EmptyState title="Sin políticas" description="Ajusta los filtros o crea una política de demostración." />}
        </Card>

        <Card>
          <CardHeader
            title="Vista previa de retención"
            description={selectedPolicyData ? selectedPolicyData.name : 'Selecciona una política o revisa todas las que coinciden.'}
            action={<Badge tone="info">dry-run</Badge>}
          />
          <CardBody className="space-y-5">
            <div className="grid gap-4 sm:grid-cols-2">
              <Field label="Sistema" htmlFor="preview-system">
                <SelectInput
                  id="preview-system"
                  value={selectedSystem}
                  onChange={(event) => {
                    setSelectedSystem(event.target.value);
                    setPlan(null);
                  }}
                >
                  <option value="">Todos</option>
                  {systemsQuery.data?.items.map((system) => <option key={system.id} value={system.id}>{system.name}</option>)}
                </SelectInput>
              </Field>
              <Field label="Política" htmlFor="preview-policy">
                <SelectInput
                  id="preview-policy"
                  value={selectedPolicy}
                  onChange={(event) => {
                    setSelectedPolicy(event.target.value);
                    setPlan(null);
                  }}
                >
                  <option value="">Todas las políticas</option>
                  {(policiesQuery.data?.items ?? [])
                    .filter((policy) => !selectedSystem || policy.system_id === selectedSystem)
                    .map((policy) => <option key={policy.id} value={policy.id}>{policy.name}</option>)}
                </SelectInput>
              </Field>
            </div>
            {canPreview ? (
              <button type="button" className="btn-primary w-full sm:w-auto" onClick={() => previewMutation.mutate()} disabled={previewMutation.isPending}>
                <Search className={previewMutation.isPending ? 'h-4 w-4 animate-spin' : 'h-4 w-4'} aria-hidden="true" />
                {previewMutation.isPending ? 'Calculando…' : 'Calcular vista previa'}
              </button>
            ) : null}

            {previewError ? <Notice tone="danger" title="No se pudo calcular la retención">{previewError}</Notice> : null}

            {plan ? <RetentionPlanView plan={plan} /> : (
              <div className="rounded-xl border border-line bg-elevated/25 p-5 text-sm leading-6 text-muted">
                La vista previa clasifica artefactos en candidatos y retenidos según la política y los datos demo. No se elimina ni se marca nada en el backend.
              </div>
            )}
          </CardBody>
        </Card>
      </div>

      <PolicyFormModal open={createOpen} onClose={() => setCreateOpen(false)} />
    </div>
  );
}

function RetentionPlanView({ plan }: { plan: RetentionPlan }) {
  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-center gap-2">
        <Badge tone="success">Sin eliminación</Badge>
        <Badge tone="neutral">{plan.total_artifacts} artefactos evaluados</Badge>
        <Badge tone="warning">{plan.candidates.length} candidatos</Badge>
        <span className="text-xs text-muted">{formatBytes(plan.reclaimable_bytes)} potenciales</span>
      </div>
      <div className="grid grid-cols-3 gap-3 text-center">
        <div className="rounded-xl border border-line bg-elevated/35 p-3"><p className="text-lg font-semibold text-ink">{plan.total_artifacts}</p><p className="text-[0.65rem] text-muted">Total</p></div>
        <div className="rounded-xl border border-warning/20 bg-warning/5 p-3"><p className="text-lg font-semibold text-warning">{plan.candidates.length}</p><p className="text-[0.65rem] text-muted">Candidatos</p></div>
        <div className="rounded-xl border border-success/20 bg-success/5 p-3"><p className="text-lg font-semibold text-success">{plan.retained.length}</p><p className="text-[0.65rem] text-muted">Retenidos</p></div>
      </div>
      {plan.candidates.length ? (
        <div className="table-shell max-h-72 overflow-y-auto rounded-xl border border-line">
          <table className="data-table min-w-[540px]">
            <thead><tr><th>Artefacto</th><th>Antigüedad</th><th>Tamaño</th><th>Motivo</th></tr></thead>
            <tbody>
              {plan.candidates.map((candidate) => (
                <tr key={candidate.artifact_id}>
                  <td className="mono text-xs">{shortId(candidate.artifact_id, 12)}</td>
                  <td>{candidate.age_days} días</td>
                  <td>{formatBytes(candidate.size_bytes)}</td>
                  <td className="max-w-64 text-xs text-muted">{candidate.reason}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      ) : <Notice tone="success">No hay candidatos de retención en el alcance seleccionado.</Notice>}
      {plan.retained.some((candidate) => candidate.protected) ? (
        <p className="text-xs text-muted">Hay artefactos protegidos por pin; la vista previa no propone eliminarlos.</p>
      ) : null}
      {plan.warnings.map((warning) => <Notice key={warning} tone="warning">{warning}</Notice>)}
      <p className="text-[0.68rem] text-muted">Generado {formatDateTime(plan.generated_at)} · ejecución habilitada: {plan.execution_enabled ? 'sí' : 'no'} · borrado realizado: {plan.deletion_performed ? 'sí' : 'no'}.</p>
      {plan.notes.length ? <p className="text-xs leading-5 text-muted">{plan.notes.join(' ')}</p> : null}
    </div>
  );
}
