import { useMutation, useQueryClient } from '@tanstack/react-query';
import { Save } from 'lucide-react';
import { useEffect, useState, type FormEvent } from 'react';
import { ApiError } from '@/api/client';
import { useApi } from '@/hooks/useApi';
import type { AccountStatus, ConnectionProtocol, HostingAccount } from '@/types/api';
import { ACCOUNT_STATUSES, CONNECTION_PROTOCOLS } from '@/types/api';
import { enumLabel } from '@/lib/status';
import { Modal } from '@/components/ui/Modal';
import { Field, SelectInput, TextInput } from '@/components/ui/Field';
import { Notice } from '@/components/ui/Notice';

interface FormState {
  name: string;
  provider: string;
  host: string;
  connection_protocol: ConnectionProtocol;
  credentials_reference: string;
  status: AccountStatus;
}

const EMPTY: FormState = {
  name: '',
  provider: 'NEUBOX',
  host: '',
  connection_protocol: 'FTPS',
  credentials_reference: '',
  status: 'UNVERIFIED',
};

const FORM_FIELDS: Array<keyof FormState> = [
  'name',
  'provider',
  'host',
  'connection_protocol',
  'credentials_reference',
  'status',
];

const CREDENTIALS_REFERENCE = /^secret-ref:\/\/[a-z0-9][a-z0-9_-]{0,63}\/[a-z0-9][a-z0-9._/-]{0,127}$/;

const CREDENTIALS_FORMAT_ERROR =
  'Usa el formato secret-ref://<ámbito>/<nombre>, por ejemplo secret-ref://demo/servicio-demo-ftps.';

function isFormField(value: string): value is keyof FormState {
  return (FORM_FIELDS as string[]).includes(value);
}

function fieldMessage(field: keyof FormState): string {
  if (field === 'credentials_reference') return CREDENTIALS_FORMAT_ERROR;
  if (field === 'host') return 'Introduce un hostname válido, sin protocolo, ruta, puerto ni credenciales.';
  if (field === 'connection_protocol' || field === 'status') return 'Selecciona un valor válido.';
  return 'Revisa este campo; no puede estar vacío ni contener caracteres no admitidos.';
}

function validationErrors(error: ApiError): Partial<Record<keyof FormState, string>> {
  if (error.status !== 422 || !Array.isArray(error.details)) return {};
  const next: Partial<Record<keyof FormState, string>> = {};
  for (const detail of error.details) {
    if (!detail || typeof detail !== 'object') continue;
    const loc = (detail as { loc?: unknown }).loc;
    if (!Array.isArray(loc) || loc.length === 0) continue;
    const field = loc[loc.length - 1];
    if (typeof field === 'string' && isFormField(field)) next[field] = fieldMessage(field);
  }
  return next;
}

export function AccountFormModal({
  open,
  account,
  onClose,
  onSaved,
}: {
  open: boolean;
  account?: HostingAccount | null;
  onClose: () => void;
  onSaved?: (account: HostingAccount) => void;
}) {
  const { api, mode } = useApi();
  const queryClient = useQueryClient();
  const [form, setForm] = useState<FormState>(EMPTY);
  const [errors, setErrors] = useState<Partial<Record<keyof FormState, string>>>({});
  const [submitError, setSubmitError] = useState<string | null>(null);

  useEffect(() => {
    if (!open) return;
    setForm(
      account
        ? {
            name: account.name,
            provider: account.provider,
            host: account.host,
            connection_protocol: account.connection_protocol,
            credentials_reference: '',
            status: account.status,
          }
        : EMPTY,
    );
    setErrors({});
    setSubmitError(null);
  }, [open, account]);

  const mutation = useMutation({
    mutationFn: async () => {
      if (account) {
        return api.updateAccount(account.id, {
          name: form.name.trim(),
          provider: form.provider.trim(),
          host: form.host.trim(),
          connection_protocol: form.connection_protocol,
          ...(form.credentials_reference.trim() ? { credentials_reference: form.credentials_reference.trim() } : {}),
          status: form.status,
        });
      }
      return api.createAccount({
        name: form.name.trim(),
        provider: form.provider.trim(),
        host: form.host.trim(),
        connection_protocol: form.connection_protocol,
        credentials_reference: form.credentials_reference.trim(),
        status: form.status,
      });
    },
    onSuccess: (saved) => {
      void queryClient.invalidateQueries({ queryKey: ['accounts'] });
      void queryClient.invalidateQueries({ queryKey: ['dashboard'] });
      onSaved?.(saved);
      onClose();
    },
    onError: (error) => {
      if (error instanceof ApiError) {
        const details = validationErrors(error);
        if (Object.keys(details).length > 0) {
          setErrors(details);
          setSubmitError('Revisa los campos marcados para corregir la solicitud.');
          return;
        }
        setSubmitError(error.message);
        return;
      }
      setSubmitError('No fue posible guardar la cuenta.');
    },
  });

  const update = <K extends keyof FormState>(key: K, value: FormState[K]) => {
    setForm((current) => ({ ...current, [key]: value }));
    setErrors((current) => ({ ...current, [key]: undefined }));
  };

  const submit = (event: FormEvent) => {
    event.preventDefault();
    const nextErrors: Partial<Record<keyof FormState, string>> = {};
    const credentials = form.credentials_reference.trim();
    if (!form.name.trim()) nextErrors.name = 'El nombre es obligatorio.';
    if (!form.provider.trim()) nextErrors.provider = 'El proveedor es obligatorio.';
    if (!form.host.trim()) nextErrors.host = 'El host es obligatorio.';
    if (!account && !credentials) {
      nextErrors.credentials_reference = 'Indica una referencia de credenciales.';
    } else if (credentials && (!CREDENTIALS_REFERENCE.test(credentials) || credentials.includes('..'))) {
      nextErrors.credentials_reference = CREDENTIALS_FORMAT_ERROR;
    }
    if (Object.keys(nextErrors).length > 0) {
      setErrors(nextErrors);
      setSubmitError(null);
      return;
    }
    setSubmitError(null);
    mutation.mutate();
  };

  return (
    <Modal
      open={open}
      onClose={onClose}
      title={account ? 'Editar cuenta de hosting' : 'Nueva cuenta de hosting'}
      description="Los datos de conexión y credenciales son de demostración. La referencia de credenciales es de solo escritura y no se devuelve desde la API."
      footer={
        <>
          <button type="button" className="btn-secondary" onClick={onClose} disabled={mutation.isPending}>
            Cancelar
          </button>
          <button type="submit" form="account-form" className="btn-primary" disabled={mutation.isPending}>
            <Save className="h-4 w-4" aria-hidden="true" />
            {mutation.isPending ? 'Guardando…' : account ? 'Guardar cambios' : 'Crear cuenta'}
          </button>
        </>
      }
    >
      <form id="account-form" className="space-y-4" onSubmit={submit}>
        <div className="grid gap-4 sm:grid-cols-2">
          <Field label="Nombre" htmlFor="account-name" error={errors.name}>
            <TextInput
              id="account-name"
              value={form.name}
              onChange={(event) => update('name', event.target.value)}
              placeholder="Producción principal"
              autoFocus
            />
          </Field>
          <Field label="Proveedor" htmlFor="account-provider" error={errors.provider}>
            <TextInput
              id="account-provider"
              value={form.provider}
              onChange={(event) => update('provider', event.target.value)}
              placeholder="NEUBOX"
            />
          </Field>
          <Field
            label="Host"
            htmlFor="account-host"
            error={errors.host}
            hint="Hostname de demostración; no se realizará conexión."
          >
            <TextInput
              id="account-host"
              value={form.host}
              onChange={(event) => update('host', event.target.value)}
              placeholder="srv-demo.example.test"
            />
          </Field>
          <Field label="Protocolo" htmlFor="account-protocol">
            <SelectInput
              id="account-protocol"
              value={form.connection_protocol}
              onChange={(event) => update('connection_protocol', event.target.value as ConnectionProtocol)}
            >
              {CONNECTION_PROTOCOLS.map((protocol) => (
                <option key={protocol} value={protocol}>{protocol}</option>
              ))}
            </SelectInput>
          </Field>
        </div>
        <Field
          label="Referencia de credenciales"
          htmlFor="account-credentials"
          error={errors.credentials_reference}
          hint={account
            ? 'Déjala vacía para conservar la referencia existente. Formato: secret-ref://<ámbito>/<nombre>.'
            : 'Formato: secret-ref://<ámbito>/<nombre>. No es una contraseña real.'}
        >
          <TextInput
            id="account-credentials"
            type="password"
            autoComplete="off"
            value={form.credentials_reference}
            onChange={(event) => update('credentials_reference', event.target.value)}
            placeholder={account?.credentials_configured ? 'Referencia ya configurada' : 'secret-ref://demo/account-credentials'}
          />
        </Field>
        <Field label="Estado administrativo" htmlFor="account-status">
          <SelectInput id="account-status" value={form.status} onChange={(event) => update('status', event.target.value as AccountStatus)}>
            {ACCOUNT_STATUSES.map((status) => (
              <option key={status} value={status}>{enumLabel(status)}</option>
            ))}
          </SelectInput>
        </Field>
        {mode === 'local' ? (
          <Notice tone="warning" title="Modo LOCAL DEMO">
            La API solo valida datos y persiste el registro local; no abre conexiones FTPS/SFTP/HTTPS.
          </Notice>
        ) : null}
        {submitError ? <Notice tone="danger" title="No se guardó la cuenta">{submitError}</Notice> : null}
      </form>
    </Modal>
  );
}
