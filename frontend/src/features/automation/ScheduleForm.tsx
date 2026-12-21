import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { Save } from 'lucide-react';
import { useEffect, useState, type FormEvent } from 'react';
import { ApiError } from '@/api/client';
import { useApi } from '@/hooks/useApi';
import type { AutomationTaskType, ScheduleKind } from '@/types/api';
import { AUTOMATION_TASK_TYPES, SCHEDULE_KINDS } from '@/types/api';
import { enumLabel } from '@/lib/status';
import { Modal } from '@/components/ui/Modal';
import { CheckboxField, Field, SelectInput, TextInput } from '@/components/ui/Field';
import { Notice } from '@/components/ui/Notice';

interface ScheduleFormState {
  system_id: string;
  name: string;
  kind: ScheduleKind;
  timezone: string;
  local_time: string;
  weekday: string;
  day_of_month: string;
  interval_minutes: string;
  task_type: AutomationTaskType;
  priority: string;
  enabled: boolean;
}

const EMPTY: ScheduleFormState = {
  system_id: '',
  name: '',
  kind: 'DAILY',
  timezone: 'UTC',
  local_time: '02:00',
  weekday: '0',
  day_of_month: '1',
  interval_minutes: '360',
  task_type: 'BACKUP_FULL',
  priority: '50',
  enabled: true,
};

export function ScheduleFormModal({ open, onClose }: { open: boolean; onClose: () => void }) {
  const { api, mode } = useApi();
  const queryClient = useQueryClient();
  const [form, setForm] = useState<ScheduleFormState>(EMPTY);
  const [errors, setErrors] = useState<Partial<Record<keyof ScheduleFormState, string>>>({});
  const [submitError, setSubmitError] = useState<string | null>(null);

  const systemsQuery = useQuery({
    queryKey: ['systems', mode, 'schedule-form'],
    queryFn: () => api.listSystems({ page: 1, page_size: 100, status: 'ACTIVE' }),
    enabled: open,
  });

  useEffect(() => {
    if (!open) return;
    setForm(EMPTY);
    setErrors({});
    setSubmitError(null);
  }, [open]);

  const mutation = useMutation({
    mutationFn: () =>
      api.createSchedule({
        system_id: form.system_id,
        name: form.name.trim(),
        kind: form.kind,
        timezone: form.timezone.trim() || 'UTC',
        local_time: form.kind === 'INTERVAL' || form.kind === 'MANUAL' ? null : form.local_time,
        weekday: form.kind === 'WEEKLY' ? Number(form.weekday) : null,
        day_of_month: form.kind === 'MONTHLY' ? Number(form.day_of_month) : null,
        interval_minutes: form.kind === 'INTERVAL' ? Number(form.interval_minutes) : null,
        task_type: form.task_type,
        priority: Number(form.priority),
        enabled: form.enabled,
      }),
    onSuccess: () => {
      void queryClient.invalidateQueries({ queryKey: ['schedules'] });
      void queryClient.invalidateQueries({ queryKey: ['automation'] });
      void queryClient.invalidateQueries({ queryKey: ['dashboard'] });
      onClose();
    },
    onError: (error) => setSubmitError(error instanceof ApiError ? error.message : 'No fue posible crear el schedule.'),
  });

  const submit = (event: FormEvent) => {
    event.preventDefault();
    const nextErrors: Partial<Record<keyof ScheduleFormState, string>> = {};
    if (!form.system_id) nextErrors.system_id = 'Selecciona un sistema activo.';
    if (form.name.trim().length < 2) nextErrors.name = 'El nombre debe tener al menos 2 caracteres.';
    if (form.kind === 'WEEKLY' && (Number(form.weekday) < 0 || Number(form.weekday) > 6)) {
      nextErrors.weekday = 'Selecciona un día válido.';
    }
    if (form.kind === 'MONTHLY' && (Number(form.day_of_month) < 1 || Number(form.day_of_month) > 31)) {
      nextErrors.day_of_month = 'El día debe estar entre 1 y 31.';
    }
    if (form.kind === 'INTERVAL' && (Number(form.interval_minutes) < 5 || Number(form.interval_minutes) > 10080)) {
      nextErrors.interval_minutes = 'El intervalo debe estar entre 5 y 10080 minutos.';
    }
    const priority = Number(form.priority);
    if (!Number.isInteger(priority) || priority < 0 || priority > 100) {
      nextErrors.priority = 'La prioridad debe ser un entero entre 0 y 100.';
    }
    if (Object.keys(nextErrors).length > 0) {
      setErrors(nextErrors);
      return;
    }
    setErrors({});
    setSubmitError(null);
    mutation.mutate();
  };

  const needsLocalTime = form.kind !== 'INTERVAL' && form.kind !== 'MANUAL';

  return (
    <Modal
      open={open}
      onClose={onClose}
      title="Nuevo schedule"
      description="La definición se persiste y se evaluará únicamente con ticks manuales. No se inicia ningún daemon ni se ejecutan respaldos reales."
      footer={
        <>
          <button type="button" className="btn-secondary" onClick={onClose} disabled={mutation.isPending}>Cancelar</button>
          <button type="submit" form="schedule-form" className="btn-primary" disabled={mutation.isPending}>
            <Save className="h-4 w-4" aria-hidden="true" />
            {mutation.isPending ? 'Creando…' : 'Crear schedule'}
          </button>
        </>
      }
    >
      <form id="schedule-form" className="space-y-4" onSubmit={submit}>
        <Field label="Sistema" htmlFor="schedule-system" error={errors.system_id}>
          <SelectInput
            id="schedule-system"
            value={form.system_id}
            onChange={(event) => {
              setForm((current) => ({ ...current, system_id: event.target.value }));
              setErrors((current) => ({ ...current, system_id: undefined }));
            }}
          >
            <option value="">Selecciona un sistema activo</option>
            {systemsQuery.data?.items.map((system) => <option key={system.id} value={system.id}>{system.name}</option>)}
          </SelectInput>
        </Field>
        <div className="grid gap-4 sm:grid-cols-2">
          <Field label="Nombre" htmlFor="schedule-name" error={errors.name}>
            <TextInput
              id="schedule-name"
              value={form.name}
              onChange={(event) => setForm((current) => ({ ...current, name: event.target.value }))}
              placeholder="Respaldo nocturno"
            />
          </Field>
          <Field label="Tipo de schedule" htmlFor="schedule-kind">
            <SelectInput
              id="schedule-kind"
              value={form.kind}
              onChange={(event) => setForm((current) => ({ ...current, kind: event.target.value as ScheduleKind }))}
            >
              {SCHEDULE_KINDS.map((kind) => <option key={kind} value={kind}>{enumLabel(kind)}</option>)}
            </SelectInput>
          </Field>
        </div>
        <div className="grid gap-4 sm:grid-cols-2">
          <Field label="Zona IANA" htmlFor="schedule-timezone" hint="Por ejemplo Europe/Madrid o UTC.">
            <TextInput
              id="schedule-timezone"
              value={form.timezone}
              onChange={(event) => setForm((current) => ({ ...current, timezone: event.target.value }))}
            />
          </Field>
          <Field label="Tarea" htmlFor="schedule-task">
            <SelectInput
              id="schedule-task"
              value={form.task_type}
              onChange={(event) => setForm((current) => ({ ...current, task_type: event.target.value as AutomationTaskType }))}
            >
              {AUTOMATION_TASK_TYPES.map((task) => <option key={task} value={task}>{enumLabel(task)}</option>)}
            </SelectInput>
          </Field>
        </div>
        {needsLocalTime ? (
          <Field label="Hora local" htmlFor="schedule-time" hint="Formato HH:MM en la zona indicada.">
            <TextInput
              id="schedule-time"
              type="time"
              value={form.local_time}
              onChange={(event) => setForm((current) => ({ ...current, local_time: event.target.value }))}
            />
          </Field>
        ) : null}
        {form.kind === 'WEEKLY' ? (
          <Field label="Día de la semana" htmlFor="schedule-weekday" error={errors.weekday}>
            <SelectInput id="schedule-weekday" value={form.weekday} onChange={(event) => setForm((current) => ({ ...current, weekday: event.target.value }))}>
              {['Lunes', 'Martes', 'Miércoles', 'Jueves', 'Viernes', 'Sábado', 'Domingo'].map((day, index) => (
                <option key={day} value={index}>{day}</option>
              ))}
            </SelectInput>
          </Field>
        ) : null}
        {form.kind === 'MONTHLY' ? (
          <Field label="Día del mes" htmlFor="schedule-day" error={errors.day_of_month} hint="Se ajusta al último día válido del mes.">
            <TextInput
              id="schedule-day"
              type="number"
              min={1}
              max={31}
              value={form.day_of_month}
              onChange={(event) => setForm((current) => ({ ...current, day_of_month: event.target.value }))}
            />
          </Field>
        ) : null}
        {form.kind === 'INTERVAL' ? (
          <Field label="Intervalo (minutos)" htmlFor="schedule-interval" error={errors.interval_minutes}>
            <TextInput
              id="schedule-interval"
              type="number"
              min={5}
              max={10080}
              value={form.interval_minutes}
              onChange={(event) => setForm((current) => ({ ...current, interval_minutes: event.target.value }))}
            />
          </Field>
        ) : null}
        <div className="grid gap-4 sm:grid-cols-2">
          <Field label="Prioridad" htmlFor="schedule-priority" error={errors.priority} hint="0 = baja, 100 = alta.">
            <TextInput
              id="schedule-priority"
              type="number"
              min={0}
              max={100}
              value={form.priority}
              onChange={(event) => setForm((current) => ({ ...current, priority: event.target.value }))}
            />
          </Field>
          <CheckboxField
            label="Habilitado"
            description="Si está habilitado, el próximo tick manual podrá encolarlo."
            checked={form.enabled}
            onChange={(enabled) => setForm((current) => ({ ...current, enabled }))}
          />
        </div>
        <Notice tone="info">Todas las tareas son simuladas. El backend bloquea operaciones reales y los schedules no corren en segundo plano.</Notice>
        {submitError ? <Notice tone="danger" title="No se creó el schedule">{submitError}</Notice> : null}
      </form>
    </Modal>
  );
}
