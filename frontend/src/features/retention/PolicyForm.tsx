import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { Save } from 'lucide-react';
import { useEffect, useState, type FormEvent } from 'react';
import { ApiError } from '@/api/client';
import { useApi } from '@/hooks/useApi';
import type { Frequency, JobType } from '@/types/api';
import { FREQUENCIES, JOB_TYPES } from '@/types/api';
import { enumLabel } from '@/lib/status';
import { Modal } from '@/components/ui/Modal';
import { CheckboxField, Field, SelectInput, TextInput } from '@/components/ui/Field';
import { Notice } from '@/components/ui/Notice';

interface FormState {
  system_id: string;
  name: string;
  frequency: Frequency;
  backup_type: JobType;
  retention_days: string;
  retention_copies: string;
  weekly_retention_weeks: string;
  monthly_retention_months: string;
  minimum_copies: string;
  protect_pinned: boolean;
  max_jobs: string;
  storage_budget_gib: string;
  window_start: string;
  window_end: string;
  window_timezone: string;
  enabled: boolean;
}

const EMPTY: FormState = {
  system_id: '',
  name: '',
  frequency: 'DAILY',
  backup_type: 'FULL',
  retention_days: '30',
  retention_copies: '10',
  weekly_retention_weeks: '8',
  monthly_retention_months: '12',
  minimum_copies: '1',
  protect_pinned: true,
  max_jobs: '4',
  storage_budget_gib: '50',
  window_start: '01:00',
  window_end: '05:00',
  window_timezone: 'UTC',
  enabled: true,
};

export function PolicyFormModal({ open, onClose, defaultSystemId }: { open: boolean; onClose: () => void; defaultSystemId?: string }) {
  const { api, mode } = useApi();
  const queryClient = useQueryClient();
  const [form, setForm] = useState<FormState>(EMPTY);
  const [errors, setErrors] = useState<Partial<Record<keyof FormState, string>>>({});
  const [submitError, setSubmitError] = useState<string | null>(null);
  const systemsQuery = useQuery({
    queryKey: ['systems', mode, 'policy-form'],
    queryFn: () => api.listSystems({ page: 1, page_size: 100 }),
    enabled: open,
  });

  useEffect(() => {
    if (!open) return;
    setForm({ ...EMPTY, system_id: defaultSystemId ?? '' });
    setErrors({});
    setSubmitError(null);
  }, [open, defaultSystemId]);

  const mutation = useMutation({
    mutationFn: () =>
      api.createPolicy({
        system_id: form.system_id,
        name: form.name.trim(),
        frequency: form.frequency,
        backup_type: form.backup_type,
        retention_days: Number(form.retention_days),
        retention_copies: Number(form.retention_copies),
        weekly_retention_weeks: Number(form.weekly_retention_weeks),
        monthly_retention_months: Number(form.monthly_retention_months),
        minimum_copies: Number(form.minimum_copies),
        protect_pinned: form.protect_pinned,
        max_jobs: Number(form.max_jobs),
        storage_budget_bytes: Math.round(Number(form.storage_budget_gib) * 1024 ** 3),
        allowed_window: { start: form.window_start, end: form.window_end, timezone: form.window_timezone },
        enabled: form.enabled,
      }),
    onSuccess: () => {
      void queryClient.invalidateQueries({ queryKey: ['policies'] });
      void queryClient.invalidateQueries({ queryKey: ['dashboard'] });
      onClose();
    },
    onError: (error) => setSubmitError(error instanceof ApiError ? error.message : 'No fue posible crear la política.'),
  });

  const update = <K extends keyof FormState>(key: K, value: FormState[K]) => {
    setForm((current) => ({ ...current, [key]: value }));
    setErrors((current) => ({ ...current, [key]: undefined }));
  };

  const submit = (event: FormEvent) => {
    event.preventDefault();
    const nextErrors: Partial<Record<keyof FormState, string>> = {};
    if (!form.system_id) nextErrors.system_id = 'Selecciona un sistema.';
    if (!form.name.trim()) nextErrors.name = 'El nombre es obligatorio.';
    const budget = Number(form.storage_budget_gib);
    if (!(budget > 0)) nextErrors.storage_budget_gib = 'El presupuesto debe ser mayor que cero.';
    const days = Number(form.retention_days);
    if (!Number.isInteger(days) || days < 1 || days > 3650) nextErrors.retention_days = 'Usa un entero entre 1 y 3650.';
    if (!/^\d{2}:\d{2}$/.test(form.window_start) || !/^\d{2}:\d{2}$/.test(form.window_end)) {
      nextErrors.window_end = 'Usa formato HH:MM.';
    } else if (form.window_start >= form.window_end) {
      nextErrors.window_end = 'El inicio debe ser anterior al fin.';
    }
    if (form.window_timezone.trim() !== 'UTC') {
      nextErrors.window_timezone = 'La API exige UTC para la ventana.';
    }
    if (Object.keys(nextErrors).length) {
      setErrors(nextErrors);
      return;
    }
    setSubmitError(null);
    mutation.mutate();
  };

  return (
    <Modal
      open={open}
      onClose={onClose}
      title="Nueva política de respaldo"
      description="La política define ventanas y presupuesto de demostración. No programa tareas reales ni ejecuta retención."
      size="lg"
      footer={
        <>
          <button type="button" className="btn-secondary" onClick={onClose} disabled={mutation.isPending}>Cancelar</button>
          <button type="submit" form="policy-form" className="btn-primary" disabled={mutation.isPending}>
            <Save className="h-4 w-4" aria-hidden="true" />{mutation.isPending ? 'Guardando…' : 'Crear política'}
          </button>
        </>
      }
    >
      <form id="policy-form" className="space-y-4" onSubmit={submit}>
        <div className="grid gap-4 sm:grid-cols-2">
          <Field label="Sistema" htmlFor="policy-system" error={errors.system_id}>
            <SelectInput id="policy-system" value={form.system_id} onChange={(event) => update('system_id', event.target.value)}>
              <option value="">Selecciona un sistema</option>
              {systemsQuery.data?.items.map((system) => <option key={system.id} value={system.id}>{system.name}</option>)}
            </SelectInput>
          </Field>
          <Field label="Nombre" htmlFor="policy-name" error={errors.name}>
            <TextInput id="policy-name" value={form.name} onChange={(event) => update('name', event.target.value)} placeholder="Diaria protegida" autoFocus />
          </Field>
          <Field label="Frecuencia" htmlFor="policy-frequency">
            <SelectInput id="policy-frequency" value={form.frequency} onChange={(event) => update('frequency', event.target.value as Frequency)}>
              {FREQUENCIES.map((item) => <option key={item} value={item}>{enumLabel(item)}</option>)}
            </SelectInput>
          </Field>
          <Field label="Tipo de copia" htmlFor="policy-type">
            <SelectInput id="policy-type" value={form.backup_type} onChange={(event) => update('backup_type', event.target.value as JobType)}>
              {JOB_TYPES.map((item) => <option key={item} value={item}>{enumLabel(item)}</option>)}
            </SelectInput>
          </Field>
        </div>
        <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-3">
          <Field label="Días diarios" htmlFor="policy-days" error={errors.retention_days}>
            <TextInput id="policy-days" type="number" min={1} max={3650} value={form.retention_days} onChange={(event) => update('retention_days', event.target.value)} />
          </Field>
          <Field label="Copias" htmlFor="policy-copies">
            <TextInput id="policy-copies" type="number" min={1} max={1000} value={form.retention_copies} onChange={(event) => update('retention_copies', event.target.value)} />
          </Field>
          <Field label="Mínimo de copias" htmlFor="policy-minimum">
            <TextInput id="policy-minimum" type="number" min={1} max={1000} value={form.minimum_copies} onChange={(event) => update('minimum_copies', event.target.value)} />
          </Field>
          <Field label="Semanas" htmlFor="policy-weeks">
            <TextInput id="policy-weeks" type="number" min={1} max={260} value={form.weekly_retention_weeks} onChange={(event) => update('weekly_retention_weeks', event.target.value)} />
          </Field>
          <Field label="Meses" htmlFor="policy-months">
            <TextInput id="policy-months" type="number" min={1} max={120} value={form.monthly_retention_months} onChange={(event) => update('monthly_retention_months', event.target.value)} />
          </Field>
          <Field label="Máx. jobs" htmlFor="policy-maxjobs">
            <TextInput id="policy-maxjobs" type="number" min={1} max={100} value={form.max_jobs} onChange={(event) => update('max_jobs', event.target.value)} />
          </Field>
        </div>
        <Field label="Presupuesto de almacenamiento (GiB)" htmlFor="policy-budget" error={errors.storage_budget_gib}>
          <TextInput id="policy-budget" type="number" min={1} step="0.1" value={form.storage_budget_gib} onChange={(event) => update('storage_budget_gib', event.target.value)} />
        </Field>
        <div className="grid gap-4 sm:grid-cols-3">
          <Field label="Inicio de ventana" htmlFor="policy-start">
            <TextInput id="policy-start" type="time" value={form.window_start} onChange={(event) => update('window_start', event.target.value)} />
          </Field>
          <Field label="Fin de ventana" htmlFor="policy-end" error={errors.window_end}>
            <TextInput id="policy-end" type="time" value={form.window_end} onChange={(event) => update('window_end', event.target.value)} />
          </Field>
          <Field label="Zona horaria" htmlFor="policy-timezone" error={errors.window_timezone} hint="La API administrativa exige UTC.">
            <TextInput id="policy-timezone" value={form.window_timezone} onChange={(event) => update('window_timezone', event.target.value)} placeholder="UTC" />
          </Field>
        </div>
        <div className="grid gap-3 sm:grid-cols-2">
          <CheckboxField label="Proteger elementos con pin" description="La retención no deberá tocarlos." checked={form.protect_pinned} onChange={(value) => update('protect_pinned', value)} />
          <CheckboxField label="Política habilitada" description="La política aparecerá como activa en el catálogo." checked={form.enabled} onChange={(value) => update('enabled', value)} />
        </div>
        <Notice tone="info">Solo se crean metadatos de política. La retención sigue siendo una vista previa no destructiva.</Notice>
        {submitError ? <Notice tone="danger" title="No se creó la política">{submitError}</Notice> : null}
      </form>
    </Modal>
  );
}
