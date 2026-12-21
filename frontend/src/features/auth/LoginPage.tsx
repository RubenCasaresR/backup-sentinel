import { LockKeyhole, ShieldCheck } from 'lucide-react';
import { useState, type FormEvent } from 'react';
import { Navigate, useLocation, useNavigate } from 'react-router-dom';
import { useApiMode } from '@/app/ApiModeProvider';
import { useAuth } from '@/app/AuthProvider';
import { useDocumentTitle } from '@/hooks/useDocumentTitle';
import { Field, TextInput } from '@/components/ui/Field';
import { Notice } from '@/components/ui/Notice';

export function LoginPage() {
  useDocumentTitle('Iniciar sesión');
  const { mode, setMode } = useApiMode();
  const { status, mustChangePassword, error, login } = useAuth();
  const navigate = useNavigate();
  const location = useLocation();
  const [username, setUsername] = useState('');
  const [password, setPassword] = useState('');
  const [submitting, setSubmitting] = useState(false);
  const [formError, setFormError] = useState<string | null>(null);
  const flash = (location.state as { message?: string } | null)?.message;

  if (status === 'authenticated') {
    return <Navigate to={mustChangePassword ? '/change-password' : '/dashboard'} replace />;
  }

  const submit = async (event: FormEvent) => {
    event.preventDefault();
    if (!username.trim() || !password) {
      setFormError('Introduce usuario y contraseña.');
      return;
    }
    setSubmitting(true);
    setFormError(null);
    try {
      const user = await login({ username: username.trim(), password });
      navigate(user.must_change_password ? '/change-password' : '/dashboard', { replace: true });
    } catch {
      setPassword('');
    } finally {
      setSubmitting(false);
    }
  };

  return (
    <div className="flex min-h-screen items-center justify-center bg-canvas px-4 py-10 text-ink">
      <div className="w-full max-w-md">
        <div className="mb-8 flex items-center gap-3">
          <span className="flex h-11 w-11 items-center justify-center rounded-2xl bg-accent/15 text-accent ring-1 ring-accent/25">
            <ShieldCheck className="h-5 w-5" aria-hidden="true" />
          </span>
          <div>
            <p className="text-base font-semibold tracking-tight">Backup Sentinel</p>
            <p className="text-xs uppercase tracking-[0.17em] text-muted">Acceso administrativo</p>
          </div>
        </div>

        <div className="card p-6 sm:p-8">
          <h1 className="text-xl font-semibold tracking-tight">Iniciar sesión</h1>
          <p className="mt-1 text-sm leading-6 text-muted">
            Autenticación local con cookies de sesión. En MOCK se usa una identidad simulada y no se envía ninguna credencial.
          </p>

          {flash ? (
            <Notice tone="success" className="mt-5">
              {flash}
            </Notice>
          ) : null}
          {formError || error ? (
            <Notice tone="danger" className="mt-5" title="No fue posible iniciar sesión">
              {formError ?? error}
            </Notice>
          ) : null}

          <form className="mt-6 space-y-4" onSubmit={submit}>
            <Field label="Usuario" htmlFor="login-username">
              <TextInput
                id="login-username"
                value={username}
                onChange={(event) => setUsername(event.target.value)}
                autoComplete="username"
                autoFocus
                spellCheck={false}
              />
            </Field>
            <Field label="Contraseña" htmlFor="login-password">
              <TextInput
                id="login-password"
                type="password"
                value={password}
                onChange={(event) => setPassword(event.target.value)}
                autoComplete="current-password"
              />
            </Field>
            <button type="submit" className="btn-primary w-full justify-center" disabled={submitting}>
              <LockKeyhole className="h-4 w-4" aria-hidden="true" />
              {submitting ? 'Autenticando…' : 'Entrar'}
            </button>
          </form>

          <div className="mt-6 border-t border-line pt-4">
            <p className="text-xs leading-5 text-muted">
              ¿Sin backend? Cambia a MOCK para explorar la consola con una identidad simulada; sus cambios solo viven en el navegador.
            </p>
            <div className="mt-3 flex gap-2">
              <button
                type="button"
                className={mode === 'mock' ? 'btn-primary' : 'btn-secondary'}
                onClick={() => setMode('mock')}
              >
                Usar MOCK simulado
              </button>
              <button
                type="button"
                className={mode === 'local' ? 'btn-primary' : 'btn-secondary'}
                onClick={() => setMode('local')}
              >
                LOCAL DEMO
              </button>
            </div>
          </div>
        </div>

        <Notice tone="warning" className="mt-4" title="Entorno de desarrollo">
          No hay operaciones reales, datos de producción ni credenciales de demostración. El administrador local se crea con la CLI y debe cambiar la contraseña en el primer acceso.
        </Notice>
      </div>
    </div>
  );
}
