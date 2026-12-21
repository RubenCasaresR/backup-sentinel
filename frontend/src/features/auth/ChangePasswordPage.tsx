import { KeyRound, ShieldAlert } from 'lucide-react';
import { useState, type FormEvent } from 'react';
import { Link, Navigate, useNavigate } from 'react-router-dom';
import { useAuth } from '@/app/AuthProvider';
import { useDocumentTitle } from '@/hooks/useDocumentTitle';
import { Field, TextInput } from '@/components/ui/Field';
import { Notice } from '@/components/ui/Notice';

export function ChangePasswordPage() {
  useDocumentTitle('Cambiar contraseña');
  const { status, isAuthenticated, mustChangePassword, isMockIdentity, changePassword } = useAuth();
  const navigate = useNavigate();
  const [currentPassword, setCurrentPassword] = useState('');
  const [newPassword, setNewPassword] = useState('');
  const [confirmPassword, setConfirmPassword] = useState('');
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState<string | null>(null);

  if (status === 'loading') {
    return <div className="flex min-h-screen items-center justify-center bg-canvas text-sm text-muted">Comprobando sesión…</div>;
  }
  if (!isAuthenticated) {
    return <Navigate to="/login" replace />;
  }

  const submit = async (event: FormEvent) => {
    event.preventDefault();
    if (newPassword.length < 12) {
      setError('La nueva contraseña debe tener al menos 12 caracteres.');
      return;
    }
    if (newPassword !== confirmPassword) {
      setError('La confirmación no coincide con la nueva contraseña.');
      return;
    }
    if (newPassword === currentPassword) {
      setError('La nueva contraseña debe ser diferente de la actual.');
      return;
    }
    setSubmitting(true);
    setError(null);
    try {
      await changePassword({ current_password: currentPassword, new_password: newPassword });
      navigate('/login', {
        replace: true,
        state: { message: 'Contraseña actualizada. Inicia sesión con la nueva contraseña.' },
      });
    } catch (changeError) {
      setError(changeError instanceof Error ? changeError.message : 'No fue posible cambiar la contraseña.');
    } finally {
      setSubmitting(false);
    }
  };

  return (
    <div className="flex min-h-screen items-center justify-center bg-canvas px-4 py-10 text-ink">
      <div className="w-full max-w-md">
        <div className="card p-6 sm:p-8">
          <span className="flex h-11 w-11 items-center justify-center rounded-2xl bg-warning/15 text-warning ring-1 ring-warning/25">
            <KeyRound className="h-5 w-5" aria-hidden="true" />
          </span>
          <h1 className="mt-4 text-xl font-semibold tracking-tight">Cambiar contraseña</h1>
          <p className="mt-1 text-sm leading-6 text-muted">
            {mustChangePassword
              ? 'Debes reemplazar la contraseña temporal antes de usar la consola.'
              : 'Actualiza la contraseña de tu cuenta administrativa.'}
          </p>

          {isMockIdentity ? (
            <Notice tone="warning" className="mt-5" title="Identidad simulada">
              El modo MOCK no modifica contraseñas reales. Cambia a LOCAL DEMO y autentícate para usar este flujo.
            </Notice>
          ) : null}
          {error ? (
            <Notice tone="danger" className="mt-5" title="Contraseña no actualizada">
              {error}
            </Notice>
          ) : null}

          <form className="mt-6 space-y-4" onSubmit={submit}>
            <Field label="Contraseña actual" htmlFor="change-current">
              <TextInput
                id="change-current"
                type="password"
                value={currentPassword}
                onChange={(event) => setCurrentPassword(event.target.value)}
                autoComplete="current-password"
                autoFocus
                disabled={isMockIdentity}
              />
            </Field>
            <Field
              label="Nueva contraseña"
              htmlFor="change-new"
              hint="Mínimo 12 caracteres. No se permiten términos comunes ni la contraseña actual."
            >
              <TextInput
                id="change-new"
                type="password"
                value={newPassword}
                onChange={(event) => setNewPassword(event.target.value)}
                autoComplete="new-password"
                disabled={isMockIdentity}
              />
            </Field>
            <Field label="Confirmar nueva contraseña" htmlFor="change-confirm">
              <TextInput
                id="change-confirm"
                type="password"
                value={confirmPassword}
                onChange={(event) => setConfirmPassword(event.target.value)}
                autoComplete="new-password"
                disabled={isMockIdentity}
              />
            </Field>
            <button type="submit" className="btn-primary w-full justify-center" disabled={submitting || isMockIdentity}>
              <ShieldAlert className="h-4 w-4" aria-hidden="true" />
              {submitting ? 'Actualizando…' : 'Actualizar contraseña'}
            </button>
          </form>

          <p className="mt-5 text-center text-xs text-muted">
            <Link to="/dashboard" className="text-accent hover:underline">
              Volver a la consola
            </Link>
          </p>
        </div>
        <p className="mt-4 text-center text-[0.68rem] text-muted">
          Al cambiar la contraseña se revocan las demás sesiones y se cierra la sesión actual.
        </p>
      </div>
    </div>
  );
}
