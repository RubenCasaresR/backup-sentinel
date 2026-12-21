import { useMutation, useQueryClient } from '@tanstack/react-query';
import { Save } from 'lucide-react';
import { useEffect, useState, type FormEvent } from 'react';
import { ApiError } from '@/api/client';
import { useApi } from '@/hooks/useApi';
import type { StorageLocation, StorageType } from '@/types/api';
import { STORAGE_TYPES } from '@/types/api';
import { enumLabel } from '@/lib/status';
import { Modal } from '@/components/ui/Modal';
import { CheckboxField, Field, SelectInput, TextInput } from '@/components/ui/Field';
import { Notice } from '@/components/ui/Notice';

const GIB = 1024 ** 3;

interface FormState {
  name: string;
  storage_type: StorageType;
  root_alias: string;
  location_reference: string;
  configured_capacity_gib: string;
  available_gib: string;
  reserved_gib: string;
  minimum_free_gib: string;
  warning_percent: string;
  critical_percent: string;
  block_percent: string;
  is_primary: boolean;
  read_only: boolean;
  device_identity: string;
  device_identity_verified: boolean;
}

const EMPTY: FormState = {
  name: '',
  storage_type: 'LOCAL',
  root_alias: 'primary',
  location_reference: 'backups/primary',
  configured_capacity_gib: '500',
  available_gib: '',
  reserved_gib: '0',
  minimum_free_gib: '10',
  warning_percent: '75',
  critical_percent: '90',
  block_percent: '95',
  is_primary: false,
  read_only: false,
  device_identity: '',
  device_identity_verified: false,
};

function fromBytes(value: number | null): string {
  return value === null ? '' : String(Math.round((value / GIB) * 1000) / 1000);
}

function toBytes(value: string): number | null {
  if (!value.trim()) return null;
  return Math.round(Number(value) * GIB);
}

export function StorageFormModal({
  open,
  location,
  onClose,
  onSaved,
}: {
  open: boolean;
  location?: StorageLocation | null;
  onClose: () => void;
  onSaved?: (location: StorageLocation) => void;
}) {
  const { api } = useApi();
  const queryClient = useQueryClient();
  const [form, setForm] = useState<FormState>(EMPTY);
  const [errors, setErrors] = useState<Partial<Record<keyof FormState, string>>>({});
  const [submitError, setSubmitError] = useState<string | null>(null);

  useEffect(() => {
    if (!open) return;
    setForm(
      location
        ? {
            name: location.name,
            storage_type: location.storage_type,
            root_alias: location.root_alias,
            location_reference: location.location_reference,
            configured_capacity_gib: fromBytes(location.configured_capacity_bytes),
            available_gib: fromBytes(location.available_bytes),
            reserved_gib: fromBytes(location.reserved_bytes),
            minimum_free_gib: fromBytes(location.minimum_free_bytes),
            warning_percent: String(location.warning_percent),
            critical_percent: String(location.critical_percent),
            block_percent: String(location.block_percent),
            is_primary: location.is_primary,
            read_only: location.read_only,
            device_identity: location.device_identity ?? '',
            device_identity_verified: location.device_identity_verified,
          }
        : EMPTY,
    );
    setErrors({});
    setSubmitError(null);
  }, [open, location]);

  const mutation = useMutation({
    mutationFn: async () => {
      const shared = {
        name: form.name.trim(),
        configured_capacity_bytes: toBytes(form.configured_capacity_gib),
        available_bytes: toBytes(form.available_gib),
        reserved_bytes: toBytes(form.reserved_gib) ?? 0,
        minimum_free_bytes: toBytes(form.minimum_free_gib) ?? 0,
        warning_percent: Number(form.warning_percent),
        critical_percent: Number(form.critical_percent),
        block_percent: Number(form.block_percent),
        is_primary: form.is_primary,
        read_only: form.read_only,
        device_identity: form.device_identity.trim() || null,
        device_identity_verified: form.device_identity_verified,
      };
      if (location) return api.updateStorage(location.id, shared);
      return api.createStorage({
        ...shared,
        storage_type: form.storage_type,
        root_alias: form.root_alias.trim(),
        location_reference: form.location_reference.trim(),
      });
    },
    onSuccess: (saved) => {
      void queryClient.invalidateQueries({ queryKey: ['storage'] });
      void queryClient.invalidateQueries({ queryKey: ['storage-location'] });
      void queryClient.invalidateQueries({ queryKey: ['storage-summary'] });
      void queryClient.invalidateQueries({ queryKey: ['dashboard'] });
      onSaved?.(saved);
      onClose();
    },
    onError: (error) => setSubmitError(error instanceof ApiError ? error.message : 'No fue posible guardar la ubicación.'),
  });

  const update = <K extends keyof FormState>(key: K, value: FormState[K]) => {
    setForm((current) => ({ ...current, [key]: value }));
    setErrors((current) => ({ ...current, [key]: undefined }));
  };

  const submit = (event: FormEvent) => {
    event.preventDefault();
    const nextErrors: Partial<Record<keyof FormState, string>> = {};
    if (!form.name.trim()) nextErrors.name = 'El nombre es obligatorio.';
    if (!location) {
      if (!form.root_alias.trim()) nextErrors.root_alias = 'El alias es obligatorio.';
      if (!form.location_reference.trim()) nextErrors.location_reference = 'La referencia relativa es obligatoria.';
    }
    const warning = Number(form.warning_percent);
    const critical = Number(form.critical_percent);
    const block = Number(form.block_percent);
    if (!(warning < critical && critical < block)) {
      nextErrors.block_percent = 'Los umbrales deben cumplir advertencia < crítico < bloqueo.';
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
      title={location ? 'Editar ubicación de almacenamiento' : 'Nueva ubicación de almacenamiento'}
      description="La ubicación describe capacidad y referencias locales. No se monta un disco ni se escribe en una ruta real."
      size="lg"
      footer={
        <>
          <button type="button" className="btn-secondary" onClick={onClose} disabled={mutation.isPending}>Cancelar</button>
          <button type="submit" form="storage-form" className="btn-primary" disabled={mutation.isPending}>
            <Save className="h-4 w-4" aria-hidden="true" />
            {mutation.isPending ? 'Guardando…' : location ? 'Guardar cambios' : 'Crear ubicación'}
          </button>
        </>
      }
    >
      <form id="storage-form" className="space-y-4" onSubmit={submit}>
        <div className="grid gap-4 sm:grid-cols-2">
          <Field label="Nombre" htmlFor="storage-name" error={errors.name}>
            <TextInput id="storage-name" value={form.name} onChange={(event) => update('name', event.target.value)} placeholder="Almacenamiento primario" autoFocus />
          </Field>
          <Field label="Tipo" htmlFor="storage-type">
            <SelectInput id="storage-type" value={form.storage_type} onChange={(event) => update('storage_type', event.target.value as StorageType)} disabled={Boolean(location)}>
              {STORAGE_TYPES.map((type) => <option key={type} value={type}>{enumLabel(type)}</option>)}
            </SelectInput>
          </Field>
          <Field label="Alias raíz" htmlFor="storage-alias" error={errors.root_alias} hint="Identificador lógico simple.">
            <TextInput id="storage-alias" value={form.root_alias} onChange={(event) => update('root_alias', event.target.value)} placeholder="primary" disabled={Boolean(location)} />
          </Field>
          <Field label="Referencia relativa" htmlFor="storage-reference" error={errors.location_reference} hint="Debe ser una ruta relativa de demostración.">
            <TextInput id="storage-reference" value={form.location_reference} onChange={(event) => update('location_reference', event.target.value)} placeholder="backups/primary" disabled={Boolean(location)} />
          </Field>
        </div>
        <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
          <Field label="Capacidad configurada (GiB)" htmlFor="storage-capacity">
            <TextInput id="storage-capacity" type="number" min={0} step="0.1" value={form.configured_capacity_gib} onChange={(event) => update('configured_capacity_gib', event.target.value)} />
          </Field>
          <Field label="Disponible declarado (GiB)" htmlFor="storage-available">
            <TextInput id="storage-available" type="number" min={0} step="0.1" value={form.available_gib} onChange={(event) => update('available_gib', event.target.value)} />
          </Field>
          <Field label="Reservado (GiB)" htmlFor="storage-reserved">
            <TextInput id="storage-reserved" type="number" min={0} step="0.1" value={form.reserved_gib} onChange={(event) => update('reserved_gib', event.target.value)} />
          </Field>
          <Field label="Mínimo libre (GiB)" htmlFor="storage-minimum">
            <TextInput id="storage-minimum" type="number" min={0} step="0.1" value={form.minimum_free_gib} onChange={(event) => update('minimum_free_gib', event.target.value)} />
          </Field>
        </div>
        <div className="grid gap-4 sm:grid-cols-3">
          <Field label="Advertencia %" htmlFor="storage-warning">
            <TextInput id="storage-warning" type="number" min={1} max={100} value={form.warning_percent} onChange={(event) => update('warning_percent', event.target.value)} />
          </Field>
          <Field label="Crítico %" htmlFor="storage-critical">
            <TextInput id="storage-critical" type="number" min={1} max={100} value={form.critical_percent} onChange={(event) => update('critical_percent', event.target.value)} />
          </Field>
          <Field label="Bloqueo %" htmlFor="storage-block" error={errors.block_percent}>
            <TextInput id="storage-block" type="number" min={1} max={100} value={form.block_percent} onChange={(event) => update('block_percent', event.target.value)} />
          </Field>
        </div>
        <Field label="Identidad del dispositivo" htmlFor="storage-device" hint="Opcional; solo metadato de demostración.">
          <TextInput id="storage-device" value={form.device_identity} onChange={(event) => update('device_identity', event.target.value)} placeholder="demo-primary-volume" />
        </Field>
        <div className="grid gap-3 sm:grid-cols-2">
          <CheckboxField label="Ubicación primaria" description="Identifica la ubicación principal de la demostración." checked={form.is_primary} onChange={(value) => update('is_primary', value)} />
          <CheckboxField label="Solo lectura" description="Marca la ubicación como no escribible en los metadatos." checked={form.read_only} onChange={(value) => update('read_only', value)} />
          <CheckboxField label="Identidad verificada" description="Solo un indicador declarado; no se comprueba un dispositivo." checked={form.device_identity_verified} onChange={(value) => update('device_identity_verified', value)} />
        </div>
        {submitError ? <Notice tone="danger" title="No se guardó la ubicación">{submitError}</Notice> : null}
      </form>
    </Modal>
  );
}
