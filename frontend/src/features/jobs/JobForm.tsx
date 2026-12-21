import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { Play, Save } from 'lucide-react';
import { useEffect, useState, type FormEvent } from 'react';
import { ApiError } from '@/api/client';
import { useApi } from '@/hooks/useApi';
import type { BackupJob, JobSimulationResponse, JobType, SimulationScenario } from '@/types/api';
import { JOB_TYPES, SIMULATION_SCENARIOS } from '@/types/api';
import { enumLabel } from '@/lib/status';
import { formatBytes } from '@/lib/format';
import { Modal } from '@/components/ui/Modal';
import { Field, SelectInput, TextInput } from '@/components/ui/Field';
import { Notice } from '@/components/ui/Notice';

interface JobFormState {
  system_id: string;
  policy_id: string;
  job_type: JobType;
  priority: string;
}

const EMPTY: JobFormState = {
  system_id: '',
  policy_id: '',
  job_type: 'FULL',
  priority: '50',
};

export function JobFormModal({ open, onClose, defaultSystemId }: { open: boolean; onClose: () => void; defaultSystemId?: string }) {
  const { api, mode } = useApi();
  const queryClient = useQueryClient();
  const [form, setForm] = useState<JobFormState>(EMPTY);
  const [errors, setErrors] = useState<Partial<Record<keyof JobFormState, string>>>({});
  const [submitError, setSubmitError] = useState<string | null>(null);

  const systemsQuery = useQuery({
    queryKey: ['systems', mode, 'job-form'],
    queryFn: () => api.listSystems({ page: 1, page_size: 100, status: 'ACTIVE' }),
    enabled: open,
  });
  const policiesQuery = useQuery({
    queryKey: ['policies', mode, 'job-form', form.system_id],
    queryFn: () => api.listPolicies({ page: 1, page_size: 100, system_id: form.system_id, enabled: true }),
    enabled: open && Boolean(form.system_id),
  });

  useEffect(() => {
    if (!open) return;
    setForm({ ...EMPTY, system_id: defaultSystemId ?? '' });
    setErrors({});
    setSubmitError(null);
  }, [open, defaultSystemId]);

  const mutation = useMutation({
    mutationFn: () =>
      api.createJob({
        system_id: form.system_id,
        policy_id: form.policy_id || null,
        job_type: form.job_type,
        priority: Number(form.priority),
        execution_mode: 'SIMULATED',
      }),
    onSuccess: () => {
      void queryClient.invalidateQueries({ queryKey: ['jobs'] });
      void queryClient.invalidateQueries({ queryKey: ['dashboard'] });
      onClose();
    },
    onError: (error) => setSubmitError(error instanceof ApiError ? error.message : 'No fue posible crear el trabajo.'),
  });

  const submit = (event: FormEvent) => {
    event.preventDefault();
    if (!form.system_id) {
      setErrors({ system_id: 'Selecciona un sistema.' });
      return;
    }
    const priority = Number(form.priority);
    if (!Number.isInteger(priority) || priority < 0 || priority > 100) {
      setErrors({ priority: 'La prioridad debe ser un entero entre 0 y 100.' });
      return;
    }
    setSubmitError(null);
    mutation.mutate();
  };

  return (
    <Modal
      open={open}
      onClose={onClose}
      title="Nuevo trabajo de respaldo"
      description="Solicita una ejecución simulada. El backend encola el trabajo; el frontend no ejecuta transferencias ni crea artefactos por sí mismo."
      footer={
        <>
          <button type="button" className="btn-secondary" onClick={onClose} disabled={mutation.isPending}>Cancelar</button>
          <button type="submit" form="job-form" className="btn-primary" disabled={mutation.isPending}>
            <Save className="h-4 w-4" aria-hidden="true" />
            {mutation.isPending ? 'Creando…' : 'Crear trabajo'}
          </button>
        </>
      }
    >
      <form id="job-form" className="space-y-4" onSubmit={submit}>
        <Field label="Sistema" htmlFor="job-system" error={errors.system_id}>
          <SelectInput
            id="job-system"
            value={form.system_id}
            onChange={(event) => {
              setForm((current) => ({ ...current, system_id: event.target.value, policy_id: '' }));
              setErrors((current) => ({ ...current, system_id: undefined }));
            }}
          >
            <option value="">Selecciona un sistema activo</option>
            {systemsQuery.data?.items.map((system) => <option key={system.id} value={system.id}>{system.name}</option>)}
          </SelectInput>
        </Field>
        <Field label="Política" htmlFor="job-policy" hint="Opcional. Solo se listan políticas habilitadas del sistema.">
          <SelectInput id="job-policy" value={form.policy_id} onChange={(event) => setForm((current) => ({ ...current, policy_id: event.target.value }))} disabled={!form.system_id || policiesQuery.isLoading}>
            <option value="">Sin política vinculada</option>
            {policiesQuery.data?.items.map((policy) => <option key={policy.id} value={policy.id}>{policy.name}</option>)}
          </SelectInput>
        </Field>
        <div className="grid gap-4 sm:grid-cols-2">
          <Field label="Tipo de respaldo" htmlFor="job-type">
            <SelectInput id="job-type" value={form.job_type} onChange={(event) => setForm((current) => ({ ...current, job_type: event.target.value as JobType }))}>
              {JOB_TYPES.map((type) => <option key={type} value={type}>{enumLabel(type)}</option>)}
            </SelectInput>
          </Field>
          <Field label="Prioridad" htmlFor="job-priority" error={errors.priority} hint="0 = baja, 100 = alta.">
            <TextInput id="job-priority" type="number" min={0} max={100} value={form.priority} onChange={(event) => setForm((current) => ({ ...current, priority: event.target.value }))} />
          </Field>
        </div>
        <div className="rounded-xl border border-line bg-elevated/40 px-4 py-3 text-xs leading-5 text-muted">
          <span className="font-semibold text-ink">Modo de ejecución:</span> SIMULATED. Las operaciones REAL están bloqueadas por el backend.
        </div>
        {submitError ? <Notice tone="danger" title="No se creó el trabajo">{submitError}</Notice> : null}
      </form>
    </Modal>
  );
}

export function SimulateJobModal({
  open,
  job,
  onClose,
}: {
  open: boolean;
  job: BackupJob;
  onClose: () => void;
}) {
  const { api } = useApi();
  const queryClient = useQueryClient();
  const [scenario, setScenario] = useState<SimulationScenario>('success');
  const [sizeMb, setSizeMb] = useState('256');
  const [result, setResult] = useState<JobSimulationResponse | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    if (!open) return;
    setScenario('success');
    setSizeMb('256');
    setResult(null);
    setError(null);
  }, [open]);

  const mutation = useMutation({
    mutationFn: () =>
      api.simulateJob(job.id, {
        scenario,
        artifact_size_bytes: Math.max(1, Math.round(Number(sizeMb) * 1024 * 1024)),
      }),
    onSuccess: (response) => {
      setResult(response);
      void queryClient.invalidateQueries({ queryKey: ['jobs'] });
      void queryClient.invalidateQueries({ queryKey: ['job'] });
      void queryClient.invalidateQueries({ queryKey: ['backups'] });
      void queryClient.invalidateQueries({ queryKey: ['dashboard'] });
    },
    onError: (err) => setError(err instanceof ApiError ? err.message : 'No fue posible simular el trabajo.'),
  });

  return (
    <Modal
      open={open}
      onClose={onClose}
      title="Simular ejecución"
      description="Escenario controlado de demostración. No se transfiere información ni se contacta un agente."
      footer={
        result ? (
          <button type="button" className="btn-primary" onClick={onClose}>Cerrar</button>
        ) : (
          <>
            <button type="button" className="btn-secondary" onClick={onClose} disabled={mutation.isPending}>Cancelar</button>
            <button type="button" className="btn-primary" onClick={() => mutation.mutate()} disabled={mutation.isPending}>
              <Play className="h-4 w-4" aria-hidden="true" />{mutation.isPending ? 'Simulando…' : 'Ejecutar simulación'}
            </button>
          </>
        )
      }
    >
      {result ? (
        <div className="space-y-4">
          <Notice tone={result.job.status === 'COMPLETED' ? 'success' : 'warning'} title={`Resultado: ${enumLabel(result.job.status)}`}>
            {result.job.result || 'La simulación terminó sin mensaje adicional.'}
          </Notice>
          <dl className="grid gap-4 sm:grid-cols-2">
            <div><dt className="field-label">Escenario</dt><dd className="text-sm text-ink">{enumLabel(result.scenario)}</dd></div>
            <div><dt className="field-label">Simulado</dt><dd className="text-sm text-ink">{result.simulated ? 'Sí' : 'No'}</dd></div>
            <div><dt className="field-label">Modo</dt><dd className="text-sm text-ink">{enumLabel(result.mode)}</dd></div>
            <div><dt className="field-label">Procedencia</dt><dd className="mono text-sm text-ink">{result.provenance}</dd></div>
            {result.artifact ? <div className="sm:col-span-2"><dt className="field-label">Artefacto generado</dt><dd className="text-sm text-ink">{formatBytes(result.artifact.size_bytes)} · <span className="mono">{result.artifact.id}</span></dd></div> : null}
          </dl>
        </div>
      ) : (
        <div className="space-y-4">
          <Field label="Escenario" htmlFor="simulation-scenario">
            <SelectInput id="simulation-scenario" value={scenario} onChange={(event) => setScenario(event.target.value as SimulationScenario)}>
              {SIMULATION_SCENARIOS.map((item) => <option key={item} value={item}>{enumLabel(item)}</option>)}
            </SelectInput>
          </Field>
          <Field label="Tamaño simulado del artefacto (MiB)" htmlFor="simulation-size" hint="Solo aplica cuando el escenario produce un artefacto.">
            <TextInput id="simulation-size" type="number" min={1} max={1024} value={sizeMb} onChange={(event) => setSizeMb(event.target.value)} />
          </Field>
          <Notice tone="info">El escenario modifica únicamente registros de demostración. No hay acceso a archivos reales.</Notice>
          {error ? <Notice tone="danger" title="La simulación falló">{error}</Notice> : null}
        </div>
      )}
    </Modal>
  );
}
