import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { KeyRound, Pencil, Plus, UserCog, Users } from 'lucide-react';
import { useState, type FormEvent } from 'react';
import { ApiError } from '@/api/client';
import { useApi } from '@/hooks/useApi';
import { useAuth } from '@/app/AuthProvider';
import { useDebouncedValue } from '@/hooks/useDebouncedValue';
import { useDocumentTitle } from '@/hooks/useDocumentTitle';
import type { SecurityUser, UserStatus } from '@/types/api';
import { USER_STATUSES } from '@/types/api';
import { enumLabel } from '@/lib/status';
import { formatDateTime } from '@/lib/format';
import { PageHeader } from '@/components/ui/PageHeader';
import { Card, CardBody } from '@/components/ui/Card';
import { Badge, StatusBadge } from '@/components/ui/Badge';
import { SearchField } from '@/components/ui/SearchField';
import { Field, SelectInput, TextInput } from '@/components/ui/Field';
import { Modal } from '@/components/ui/Modal';
import { Notice } from '@/components/ui/Notice';
import { Pagination } from '@/components/ui/Pagination';
import { LoadingState } from '@/components/ui/LoadingState';
import { ErrorState } from '@/components/ui/ErrorState';
import { EmptyState } from '@/components/ui/EmptyState';

interface UserForm {
  name: string;
  username: string;
  email: string;
  password: string;
  roles: string[];
  status: UserStatus;
  must_change_password: boolean;
}

const EMPTY_FORM: UserForm = {
  name: '',
  username: '',
  email: '',
  password: '',
  roles: ['VIEWER'],
  status: 'ACTIVE',
  must_change_password: true,
};

export function UsersPage() {
  useDocumentTitle('Usuarios');
  const { api, mode } = useApi();
  const { user: currentUser, hasPermission } = useAuth();
  const canWrite = hasPermission('users.write');
  const canReset = hasPermission('users.reset_password');
  const queryClient = useQueryClient();
  const [page, setPage] = useState(1);
  const [search, setSearch] = useState('');
  const [status, setStatus] = useState<UserStatus | ''>('');
  const [editing, setEditing] = useState<SecurityUser | null>(null);
  const [formOpen, setFormOpen] = useState(false);
  const [resetTarget, setResetTarget] = useState<SecurityUser | null>(null);
  const [form, setForm] = useState<UserForm>(EMPTY_FORM);
  const [formError, setFormError] = useState<string | null>(null);
  const [resetPassword, setResetPassword] = useState('');
  const [resetReason, setResetReason] = useState('');
  const [resetError, setResetError] = useState<string | null>(null);
  const debouncedSearch = useDebouncedValue(search);

  const usersQuery = useQuery({
    queryKey: ['users', mode, page, debouncedSearch, status],
    queryFn: () =>
      api.listUsers({
        page,
        page_size: 20,
        search: debouncedSearch || undefined,
        status: status || undefined,
      }),
  });

  const rolesQuery = useQuery({
    queryKey: ['roles', mode],
    queryFn: () => api.listRoles(),
    staleTime: 60_000,
  });

  const openCreate = () => {
    setEditing(null);
    setForm(EMPTY_FORM);
    setFormError(null);
    setFormOpen(true);
  };

  const openEdit = (user: SecurityUser) => {
    setEditing(user);
    setForm({
      name: user.name,
      username: user.username,
      email: user.email ?? '',
      password: '',
      roles: user.roles,
      status: user.status,
      must_change_password: user.must_change_password,
    });
    setFormError(null);
    setFormOpen(true);
  };

  const saveMutation = useMutation({
    mutationFn: async () => {
      if (editing) {
        return api.updateUser(editing.id, {
          name: form.name.trim(),
          email: form.email.trim() || null,
          status: form.status === 'ACTIVE' || form.status === 'DISABLED' ? form.status : undefined,
          roles: form.roles,
        });
      }
      return api.createUser({
        name: form.name.trim(),
        username: form.username.trim().toLowerCase(),
        email: form.email.trim() || null,
        password: form.password,
        roles: form.roles,
        must_change_password: form.must_change_password,
      });
    },
    onSuccess: () => {
      void queryClient.invalidateQueries({ queryKey: ['users'] });
      void queryClient.invalidateQueries({ queryKey: ['security'] });
      setFormOpen(false);
    },
    onError: (error) => setFormError(error instanceof ApiError ? error.message : 'No fue posible guardar el usuario.'),
  });

  const resetMutation = useMutation({
    mutationFn: async () => {
      if (!resetTarget) return;
      return api.resetUserPassword(resetTarget.id, {
        new_password: resetPassword,
        reason: resetReason.trim() || undefined,
      });
    },
    onSuccess: () => {
      void queryClient.invalidateQueries({ queryKey: ['users'] });
      setResetTarget(null);
      setResetPassword('');
      setResetReason('');
      setResetError(null);
    },
    onError: (error) => setResetError(error instanceof ApiError ? error.message : 'No fue posible restablecer la contraseña.'),
  });

  const toggleRole = (role: string) => {
    setForm((current) => ({
      ...current,
      roles: current.roles.includes(role)
        ? current.roles.filter((item) => item !== role)
        : [...current.roles, role],
    }));
  };

  const submit = (event: FormEvent) => {
    event.preventDefault();
    if (!form.name.trim()) {
      setFormError('El nombre es obligatorio.');
      return;
    }
    if (!editing && !/^[a-z0-9][a-z0-9._-]{2,63}$/.test(form.username.trim().toLowerCase())) {
      setFormError('El usuario debe usar 3-64 caracteres en minúsculas, números, puntos, guiones o guiones bajos.');
      return;
    }
    if (!editing && form.password.length < 12) {
      setFormError('La contraseña temporal debe tener al menos 12 caracteres.');
      return;
    }
    if (form.roles.length === 0) {
      setFormError('Asigna al menos un rol.');
      return;
    }
    setFormError(null);
    saveMutation.mutate();
  };

  return (
    <div>
      <PageHeader
        eyebrow="Administración de identidades"
        title="Usuarios"
        description="Altas, roles y estado de las cuentas administrativas. Las contraseñas nunca se muestran ni se almacenan en el navegador."
        actions={canWrite ? (
          <button type="button" className="btn-primary" onClick={openCreate}>
            <Plus className="h-4 w-4" aria-hidden="true" />
            Nuevo usuario
          </button>
        ) : undefined}
      />

      <Notice tone="info" className="mb-6" title="Identidades locales">
        En MOCK se muestra una identidad simulada sin autenticación real. En LOCAL DEMO los usuarios viven en la base local y toda alta, cambio o reset queda auditado.
      </Notice>

      <Card>
        <div className="flex flex-col gap-3 border-b border-line p-4 sm:flex-row sm:items-center">
          <SearchField value={search} onChange={(value) => { setSearch(value); setPage(1); }} placeholder="Buscar nombre, usuario o email…" />
          <div className="sm:w-48">
            <label className="sr-only" htmlFor="users-status">Estado</label>
            <SelectInput id="users-status" value={status} onChange={(event) => { setStatus(event.target.value as UserStatus | ''); setPage(1); }}>
              <option value="">Todos los estados</option>
              {USER_STATUSES.map((item) => <option key={item} value={item}>{enumLabel(item)}</option>)}
            </SelectInput>
          </div>
          <span className="text-xs text-muted sm:ml-auto">{usersQuery.data?.total ?? 0} usuarios</span>
        </div>

        {usersQuery.isLoading ? <LoadingState /> : usersQuery.isError ? (
          <ErrorState error={usersQuery.error} onRetry={() => void usersQuery.refetch()} />
        ) : usersQuery.data?.items.length ? (
          <>
            <div className="table-shell">
              <table className="data-table min-w-[900px]">
                <thead>
                  <tr><th>Usuario</th><th>Roles</th><th>Estado</th><th>Último acceso</th><th>Cambio obligatorio</th><th aria-label="Acciones" /></tr>
                </thead>
                <tbody>
                  {usersQuery.data.items.map((user) => (
                    <tr key={user.id}>
                      <td>
                        <div className="flex items-center gap-2">
                          <p className="font-medium text-ink">{user.name}</p>
                          {currentUser?.id === user.id ? <Badge tone="accent">Tú</Badge> : null}
                        </div>
                        <p className="mono mt-0.5 text-[0.65rem] text-muted">{user.username}{user.email ? ` · ${user.email}` : ''}</p>
                      </td>
                      <td className="space-x-1">
                        {user.roles.map((role) => <Badge key={role} tone={role === 'ADMIN' ? 'danger' : role === 'AUDITOR' ? 'info' : 'neutral'}>{role}</Badge>)}
                      </td>
                      <td><StatusBadge value={user.status} /></td>
                      <td className="whitespace-nowrap text-xs text-muted">{user.last_login_at ? formatDateTime(user.last_login_at) : 'Nunca'}</td>
                      <td><Badge tone={user.must_change_password ? 'warning' : 'neutral'}>{user.must_change_password ? 'Sí' : 'No'}</Badge></td>
                      <td>
                        <div className="flex justify-end gap-1">
                          {canWrite ? (
                            <button type="button" className="icon-button" aria-label={`Editar ${user.username}`} onClick={() => openEdit(user)}>
                              <Pencil className="h-4 w-4" aria-hidden="true" />
                            </button>
                          ) : null}
                          {canReset ? (
                            <button
                              type="button"
                              className="icon-button"
                              aria-label={`Restablecer contraseña de ${user.username}`}
                              onClick={() => { setResetTarget(user); setResetError(null); }}
                            >
                              <KeyRound className="h-4 w-4" aria-hidden="true" />
                            </button>
                          ) : null}
                        </div>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
            {usersQuery.data ? <Pagination page={usersQuery.data.page} pages={usersQuery.data.pages} total={usersQuery.data.total} pageSize={usersQuery.data.page_size} onPageChange={setPage} /> : null}
          </>
        ) : (
          <EmptyState title="Sin usuarios" description="No hay cuentas que coincidan con los filtros." action={canWrite ? <button type="button" className="btn-secondary" onClick={openCreate}>Crear usuario</button> : undefined} />
        )}
      </Card>

      <Modal
        open={formOpen}
        onClose={() => setFormOpen(false)}
        title={editing ? `Editar ${editing.username}` : 'Nuevo usuario administrativo'}
        description="Los roles determinan los permisos globales. Los cambios de rol o estado revocan las sesiones abiertas del usuario."
        footer={
          <>
            <button type="button" className="btn-secondary" onClick={() => setFormOpen(false)} disabled={saveMutation.isPending}>Cancelar</button>
            <button type="submit" form="user-form" className="btn-primary" disabled={saveMutation.isPending}>
              <UserCog className="h-4 w-4" aria-hidden="true" />
              {saveMutation.isPending ? 'Guardando…' : editing ? 'Guardar cambios' : 'Crear usuario'}
            </button>
          </>
        }
      >
        <form id="user-form" className="space-y-4" onSubmit={submit}>
          {formError ? <Notice tone="danger">{formError}</Notice> : null}
          <div className="grid gap-4 sm:grid-cols-2">
            <Field label="Nombre" htmlFor="user-name">
              <TextInput id="user-name" value={form.name} onChange={(event) => setForm({ ...form, name: event.target.value })} autoFocus />
            </Field>
            <Field label="Usuario" htmlFor="user-username" hint={editing ? 'El identificador no se puede cambiar.' : 'Minúsculas, números, punto, guion o guion bajo.'}>
              <TextInput id="user-username" value={form.username} onChange={(event) => setForm({ ...form, username: event.target.value })} disabled={Boolean(editing)} spellCheck={false} />
            </Field>
            <Field label="Email" htmlFor="user-email" hint="Opcional.">
              <TextInput id="user-email" type="email" value={form.email} onChange={(event) => setForm({ ...form, email: event.target.value })} />
            </Field>
            <Field label="Estado" htmlFor="user-status">
              <SelectInput id="user-status" value={form.status} onChange={(event) => setForm({ ...form, status: event.target.value as UserStatus })}>
                {form.status !== 'ACTIVE' && form.status !== 'DISABLED' ? (
                  <option value={form.status}>{enumLabel(form.status)} · conservar</option>
                ) : null}
                {USER_STATUSES.filter((item) => item === 'ACTIVE' || item === 'DISABLED').map((item) => <option key={item} value={item}>{enumLabel(item)}</option>)}
              </SelectInput>
            </Field>
            {!editing ? (
              <Field label="Contraseña temporal" htmlFor="user-password" hint="Mínimo 12 caracteres. Se pedirá cambiarla al primer acceso." className="sm:col-span-2">
                <TextInput id="user-password" type="password" value={form.password} onChange={(event) => setForm({ ...form, password: event.target.value })} autoComplete="new-password" />
              </Field>
            ) : null}
          </div>

          <div>
            <p className="field-label">Roles</p>
            <div className="grid gap-2 sm:grid-cols-2">
              {(rolesQuery.data ?? []).map((role) => (
                <label key={role.name} className="flex cursor-pointer items-start gap-3 rounded-xl border border-line bg-elevated/40 p-3">
                  <input
                    type="checkbox"
                    className="mt-0.5 h-4 w-4 rounded border-line bg-canvas text-accent focus:ring-accent"
                    checked={form.roles.includes(role.name)}
                    onChange={() => toggleRole(role.name)}
                  />
                  <span>
                    <span className="block text-sm font-medium text-ink">{role.name}</span>
                    <span className="mt-0.5 block text-xs leading-5 text-muted">{role.description}</span>
                  </span>
                </label>
              ))}
            </div>
          </div>

          {!editing ? (
            <label className="flex cursor-pointer items-center gap-3 text-sm text-muted">
              <input
                type="checkbox"
                className="h-4 w-4 rounded border-line bg-canvas text-accent focus:ring-accent"
                checked={form.must_change_password}
                onChange={(event) => setForm({ ...form, must_change_password: event.target.checked })}
              />
              Exigir cambio de contraseña en el primer inicio de sesión
            </label>
          ) : null}
        </form>
      </Modal>

      <Modal
        open={resetTarget !== null}
        onClose={() => setResetTarget(null)}
        title={resetTarget ? `Restablecer contraseña de ${resetTarget.username}` : 'Restablecer contraseña'}
        description="La nueva contraseña es temporal, no se muestra después de guardarla y revoca las sesiones activas del usuario."
        size="sm"
        footer={
          <>
            <button type="button" className="btn-secondary" onClick={() => setResetTarget(null)} disabled={resetMutation.isPending}>Cancelar</button>
            <button type="submit" form="reset-password-form" className="btn-primary" disabled={resetMutation.isPending}>
              <KeyRound className="h-4 w-4" aria-hidden="true" />
              {resetMutation.isPending ? 'Restableciendo…' : 'Restablecer'}
            </button>
          </>
        }
      >
        <form
          id="reset-password-form"
          className="space-y-4"
          onSubmit={(event) => {
            event.preventDefault();
            if (resetPassword.length < 12) {
              setResetError('La nueva contraseña debe tener al menos 12 caracteres.');
              return;
            }
            setResetError(null);
            resetMutation.mutate();
          }}
        >
          {resetError ? <Notice tone="danger">{resetError}</Notice> : null}
          <Field label="Nueva contraseña temporal" htmlFor="reset-new-password" hint="Mínimo 12 caracteres.">
            <TextInput id="reset-new-password" type="password" value={resetPassword} onChange={(event) => setResetPassword(event.target.value)} autoComplete="new-password" autoFocus />
          </Field>
          <Field label="Motivo" htmlFor="reset-reason" hint="Se registra en la auditoría.">
            <TextInput id="reset-reason" value={resetReason} onChange={(event) => setResetReason(event.target.value)} placeholder="Rotación solicitada por el administrador" />
          </Field>
        </form>
      </Modal>

      <CardBody className="mt-4 border-t border-line !p-0 text-xs text-muted">
        <p className="flex items-center gap-2 px-5 py-3"><Users className="h-4 w-4" aria-hidden="true" />La última cuenta ADMIN activa no puede deshabilitarse ni perder el rol.</p>
      </CardBody>
    </div>
  );
}
