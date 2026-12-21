import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { Save } from 'lucide-react';
import { useEffect, useState, type FormEvent } from 'react';
import { ApiError } from '@/api/client';
import { useApi } from '@/hooks/useApi';
import type { Criticality, ManagedSystem, SystemStatus, SystemType } from '@/types/api';
import { CRITICALITIES, SYSTEM_STATUSES, SYSTEM_TYPES } from '@/types/api';
import { enumLabel } from '@/lib/status';
import { Modal } from '@/components/ui/Modal';
import { Field, SelectInput, TextArea, TextInput } from '@/components/ui/Field';
import { Notice } from '@/components/ui/Notice';

interface FormState {
  hosting_account_id: string;
  name: string;
  domain: string;
  system_type: SystemType;
  description: string;
  authorized_directories: string;
  database_references: string;
  criticality: Criticality;
  status: SystemStatus;
}

const EMPTY: FormState = {
  hosting_account_id: '',
  name: '',
  domain: '',
  system_type: 'WEBSITE',
  description: '',
  authorized_directories: '',
  database_references: '',
  criticality: 'MEDIUM',
  status: 'ACTIVE',
};

function linesToArray(value: string): string[] {
  return value
    .split('\n')
    .map((line) => line.trim())
    .filter(Boolean);
}

export function SystemFormModal({
  open,
  system,
  onClose,
  onSaved,
}: {
  open: boolean;
  system?: ManagedSystem | null;
  onClose: () => void;
  onSaved?: (system: ManagedSystem) => void;
}) {
  const { api, mode } = useApi();
  const queryClient = useQueryClient();
  const accountsQuery = useQuery({
    queryKey: ['accounts', mode, 'form-options'],
    queryFn: () => api.listAccounts({ page: 1, page_size: 100, status: 'ACTIVE' }),
    enabled: open,
  });
  const [form, setForm] = useState<FormState>(EMPTY);
  const [errors, setErrors] = useState<Partial<Record<keyof FormState, string>>>({});
  const [submitError, setSubmitError] = useState<string | null>(null);

  useEffect(() => {
    if (!open) return;
    setForm(
      system
        ? {
            hosting_account_id: system.hosting_account_id,
            name: system.name,
            domain: system.domain,
            system_type: system.system_type,
            description: system.description ?? '',
            authorized_directories: system.authorized_directories.join('\n'),
            database_references: system.database_references.join('\n'),
            criticality: system.criticality,
            status: system.status,
          }
        : EMPTY,
    );
    setErrors({});
    setSubmitError(null);
  }, [open, system]);

  const mutation = useMutation({
    mutationFn: async () => {
      const shared = {
        name: form.name.trim(),
        domain: form.domain.trim(),
        system_type: form.system_type,
        description: form.description.trim() || null,
        authorized_directories: linesToArray(form.authorized_directories),
        database_references: linesToArray(form.database_references),
        criticality: form.criticality,
        status: form.status,
      };
      if (system) return api.updateSystem(system.id, shared);
      return api.createSystem({ hosting_account_id: form.hosting_account_id, ...shared });
    },
    onSuccess: (saved) => {
      void queryClient.invalidateQueries({ queryKey: ['systems'] });
      void queryClient.invalidateQueries({ queryKey: ['dashboard'] });
      void queryClient.invalidateQueries({ queryKey: ['account'] });
      onSaved?.(saved);
      onClose();
    },
    onError: (error) => {
      setSubmitError(error instanceof ApiError ? error.message : 'No fue posible guardar el sistema.');
    },
  });

  const update = <K extends keyof FormState>(key: K, value: FormState[K]) => {
    setForm((current) => ({ ...current, [key]: value }));
    setErrors((current) => ({ ...current, [key]: undefined }));
  };

  const submit = (event: FormEvent) => {
    event.preventDefault();
    const nextErrors: Partial<Record<keyof FormState, string>> = {};
    if (!system && !form.hosting_account_id) nextErrors.hosting_account_id = 'Selecciona una cuenta de hosting.';
    if (!form.name.trim()) nextErrors.name = 'El nombre es obligatorio.';
    if (!form.domain.trim()) nextErrors.domain = 'El dominio es obligatorio.';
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
      title={system ? 'Editar sistema' : 'Nuevo sistema administrado'}
      description="Registra metadatos y rutas lógicas autorizadas para la simulación. No se accede al servidor ni al sistema de archivos."
      size="lg"
      footer={
        <>
          <button type="button" className="btn-secondary" onClick={onClose} disabled={mutation.isPending}>Cancelar</button>
          <button type="submit" form="system-form" className="btn-primary" disabled={mutation.isPending}>
            <Save className="h-4 w-4" aria-hidden="true" />
            {mutation.isPending ? 'Guardando…' : system ? 'Guardar cambios' : 'Crear sistema'}
          </button>
        </>
      }
    >
      <form id="system-form" className="space-y-4" onSubmit={submit}>
        <div className="grid gap-4 sm:grid-cols-2">
          <Field label="Cuenta de hosting" htmlFor="system-account" error={errors.hosting_account_id}>
            <SelectInput
              id="system-account"
              value={form.hosting_account_id}
              onChange={(event) => update('hosting_account_id', event.target.value)}
              disabled={Boolean(system) || accountsQuery.isLoading}
            >
              <option value="">Selecciona una cuenta</option>
              {accountsQuery.data?.items.map((account) => (
                <option key={account.id} value={account.id}>{account.name}</option>
              ))}
            </SelectInput>
          </Field>
          <Field label="Nombre" htmlFor="system-name" error={errors.name}>
            <TextInput id="system-name" value={form.name} onChange={(event) => update('name', event.target.value)} placeholder="Tienda principal" autoFocus />
          </Field>
          <Field label="Dominio" htmlFor="system-domain" error={errors.domain} hint="Dominio lógico de demostración.">
            <TextInput id="system-domain" value={form.domain} onChange={(event) => update('domain', event.target.value)} placeholder="tienda.example.test" />
          </Field>
          <Field label="Tipo de sistema" htmlFor="system-type">
            <SelectInput id="system-type" value={form.system_type} onChange={(event) => update('system_type', event.target.value as SystemType)}>
              {SYSTEM_TYPES.map((type) => <option key={type} value={type}>{enumLabel(type)}</option>)}
            </SelectInput>
          </Field>
          <Field label="Criticidad" htmlFor="system-criticality">
            <SelectInput id="system-criticality" value={form.criticality} onChange={(event) => update('criticality', event.target.value as Criticality)}>
              {CRITICALITIES.map((criticality) => <option key={criticality} value={criticality}>{enumLabel(criticality)}</option>)}
            </SelectInput>
          </Field>
          <Field label="Estado" htmlFor="system-status">
            <SelectInput id="system-status" value={form.status} onChange={(event) => update('status', event.target.value as SystemStatus)}>
              {SYSTEM_STATUSES.map((status) => <option key={status} value={status}>{enumLabel(status)}</option>)}
            </SelectInput>
          </Field>
        </div>
        <Field label="Descripción" htmlFor="system-description">
          <TextArea id="system-description" value={form.description} onChange={(event) => update('description', event.target.value)} placeholder="Propósito y alcance del sistema…" />
        </Field>
        <div className="grid gap-4 sm:grid-cols-2">
          <Field label="Directorios autorizados" htmlFor="system-directories" hint="Uno por línea; rutas relativas de demostración.">
            <TextArea id="system-directories" value={form.authorized_directories} onChange={(event) => update('authorized_directories', event.target.value)} placeholder={'public_html\nprivate/uploads'} />
          </Field>
          <Field label="Referencias de base de datos" htmlFor="system-databases" hint="Nombres lógicos, uno por línea.">
            <TextArea id="system-databases" value={form.database_references} onChange={(event) => update('database_references', event.target.value)} placeholder={'tienda_prod'} />
          </Field>
        </div>
        {accountsQuery.isError ? <Notice tone="warning" title="No se pudieron cargar las cuentas">Puedes editar metadatos existentes, pero crear un sistema requiere una cuenta.</Notice> : null}
        {mode === 'mock' ? <Notice tone="info">Los cambios MOCK existen solo en esta sesión del navegador.</Notice> : null}
        {submitError ? <Notice tone="danger" title="No se guardó el sistema">{submitError}</Notice> : null}
      </form>
    </Modal>
  );
}
