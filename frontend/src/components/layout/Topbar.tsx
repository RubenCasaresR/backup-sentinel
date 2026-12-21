import { useQuery } from '@tanstack/react-query';
import { Bell, ChevronDown, KeyRound, LogOut, Menu, Moon, RefreshCw, ShieldCheck, Sun } from 'lucide-react';
import { useState } from 'react';
import { NavLink, useLocation } from 'react-router-dom';
import { useApi } from '@/hooks/useApi';
import { useAuth } from '@/app/AuthProvider';
import { useTheme } from '@/app/ThemeProvider';
import { ModeBadge } from '@/components/ui/Badge';
import { cn } from '@/lib/cn';
import { formatRelative, shortId } from '@/lib/format';

const LABELS: Record<string, string> = {
  dashboard: 'Dashboard',
  'hosting-accounts': 'Cuentas de hosting',
  systems: 'Sistemas',
  agents: 'Agentes',
  backups: 'Respaldos',
  jobs: 'Trabajos',
  storage: 'Almacenamiento',
  retention: 'Retención',
  restorations: 'Restauración',
  alerts: 'Alertas',
  automation: 'Automatización',
  monitoring: 'Monitorización',
  notifications: 'Notificaciones',
  audit: 'Auditoría',
  users: 'Usuarios',
  roles: 'Roles y permisos',
  security: 'Centro de seguridad',
  approvals: 'Aprobaciones',
  settings: 'Configuración',
};

function crumbs(pathname: string) {
  const parts = pathname.split('/').filter(Boolean);
  const result = [{ label: 'Inicio', to: '/dashboard' }];
  if (parts.length === 0) return result;
  const section = parts[0] ?? '';
  const sectionLabel = LABELS[section] ?? section;
  if (parts.length === 1) return [...result, { label: sectionLabel, to: `/${section}` }];
  return [
    ...result,
    { label: sectionLabel, to: `/${section}` },
    { label: `Detalle ${shortId(parts[1], 8)}`, to: pathname },
  ];
}

export function Topbar({ onOpenMobile }: { onOpenMobile: () => void }) {
  const { theme, toggleTheme } = useTheme();
  const { api, mode, setMode, label } = useApi();
  const { user, isMockIdentity, logout } = useAuth();
  const [loggingOut, setLoggingOut] = useState(false);
  const location = useLocation();
  const health = useQuery({
    queryKey: ['health', mode],
    queryFn: () => api.getHealth(),
    staleTime: 30_000,
    retry: false,
  });
  const pathCrumbs = crumbs(location.pathname);

  const connection =
    mode === 'mock'
      ? { label: 'Datos demo en memoria', tone: 'info' as const, dot: 'bg-info' }
      : health.isError
        ? { label: 'API no disponible', tone: 'danger' as const, dot: 'bg-danger' }
        : health.isLoading
          ? { label: 'Verificando API', tone: 'warning' as const, dot: 'bg-warning' }
          : { label: `API v${health.data?.version ?? '—'}`, tone: 'success' as const, dot: 'bg-success' };

  return (
    <header className="sticky top-0 z-30 border-b border-line bg-canvas/85 backdrop-blur-xl">
      <div className="flex h-[4.5rem] items-center gap-3 px-4 sm:px-6 lg:px-8">
        <button type="button" className="icon-button lg:hidden" onClick={onOpenMobile} aria-label="Abrir navegación">
          <Menu className="h-4 w-4" aria-hidden="true" />
        </button>

        <div className="min-w-0 flex-1">
          <nav aria-label="Miga de pan" className="hidden items-center gap-2 text-xs text-muted sm:flex">
            {pathCrumbs.map((crumb, index) => (
              <span key={`${crumb.to}-${index}`} className="flex min-w-0 items-center gap-2">
                {index > 0 ? <span aria-hidden="true">/</span> : null}
                {index === pathCrumbs.length - 1 ? (
                  <span className="truncate font-medium text-ink">{crumb.label}</span>
                ) : (
                  <NavLink to={crumb.to} className="truncate transition hover:text-ink">
                    {crumb.label}
                  </NavLink>
                )}
              </span>
            ))}
          </nav>
          <p className="truncate text-sm font-semibold text-ink sm:hidden">{pathCrumbs.at(-1)?.label}</p>
        </div>

        <div className="hidden items-center gap-2 md:flex">
          <span className={cn('flex items-center gap-2 rounded-full border border-line bg-elevated/60 px-3 py-1.5 text-xs text-muted')}>
            <span className={cn('h-1.5 w-1.5 rounded-full', connection.dot)} aria-hidden="true" />
            {connection.label}
            {mode === 'local' && health.isError ? (
              <button type="button" className="text-accent hover:underline" onClick={() => void health.refetch()} aria-label="Reintentar conexión">
                <RefreshCw className="h-3 w-3" aria-hidden="true" />
              </button>
            ) : null}
          </span>
          <span className="hidden text-[0.68rem] text-muted xl:inline">
            {health.data?.generated_at ? `Actualizado ${formatRelative(health.data.generated_at)}` : ''}
          </span>
        </div>

        <label className="relative hidden sm:block">
          <span className="sr-only">Cambiar fuente de datos</span>
          <select
            value={mode}
            onChange={(event) => setMode(event.target.value === 'local' ? 'local' : 'mock')}
            className="h-9 appearance-none rounded-xl border border-line bg-elevated/70 pl-3 pr-8 text-xs font-semibold text-ink transition hover:border-accent/40 focus:border-accent"
          >
            <option value="mock">MOCK</option>
            <option value="local">LOCAL DEMO</option>
          </select>
          <ChevronDown className="pointer-events-none absolute right-2.5 top-1/2 h-3.5 w-3.5 -translate-y-1/2 text-muted" aria-hidden="true" />
        </label>

        <NavLink
          to="/alerts"
          className="icon-button relative"
          aria-label="Ver alertas"
        >
          <Bell className="h-4 w-4" aria-hidden="true" />
          <span className="absolute right-1.5 top-1.5 h-1.5 w-1.5 rounded-full bg-warning" aria-hidden="true" />
        </NavLink>

        <button type="button" className="icon-button" onClick={toggleTheme} aria-label={theme === 'dark' ? 'Activar tema claro' : 'Activar tema oscuro'}>
          {theme === 'dark' ? <Sun className="h-4 w-4" aria-hidden="true" /> : <Moon className="h-4 w-4" aria-hidden="true" />}
        </button>

        <div className="hidden items-center gap-3 border-l border-line pl-3 lg:flex">
          <div className="flex h-9 w-9 items-center justify-center rounded-full bg-accent/15 text-xs font-bold uppercase text-accent ring-1 ring-accent/20">
            {user?.name.slice(0, 2) ?? '—'}
          </div>
          <div className="min-w-0">
            <p className="truncate text-xs font-semibold text-ink">{user?.name ?? 'Sin sesión'}</p>
            <p className="truncate text-[0.68rem] text-muted">
              {isMockIdentity ? 'Identidad simulada · MOCK' : `${user?.username ?? ''} · ${user?.roles.join(', ') ?? ''}`}
            </p>
          </div>
          {isMockIdentity ? (
            <ShieldCheck className="h-4 w-4 text-info" aria-label="Identidad simulada, sin autenticación real" />
          ) : (
            <>
              <NavLink to="/change-password" className="icon-button" aria-label="Cambiar contraseña">
                <KeyRound className="h-4 w-4" aria-hidden="true" />
              </NavLink>
              <button
                type="button"
                className="icon-button"
                aria-label="Cerrar sesión"
                disabled={loggingOut}
                onClick={() => {
                  setLoggingOut(true);
                  void logout().finally(() => setLoggingOut(false));
                }}
              >
                <LogOut className="h-4 w-4" aria-hidden="true" />
              </button>
            </>
          )}
        </div>
      </div>
      <div className="flex items-center gap-2 border-t border-line/60 px-4 py-1.5 md:hidden">
        <ModeBadge mode={label as 'MOCK' | 'LOCAL DEMO'} />
        <span className="truncate text-[0.68rem] text-muted">
          {isMockIdentity ? 'Identidad simulada' : connection.label}
        </span>
        {!isMockIdentity ? (
          <div className="ml-auto flex items-center gap-1">
            <NavLink to="/change-password" className="icon-button" aria-label="Cambiar contraseña">
              <KeyRound className="h-4 w-4" aria-hidden="true" />
            </NavLink>
            <button
              type="button"
              className="icon-button"
              aria-label="Cerrar sesión"
              disabled={loggingOut}
              onClick={() => {
                setLoggingOut(true);
                void logout().finally(() => setLoggingOut(false));
              }}
            >
              <LogOut className="h-4 w-4" aria-hidden="true" />
            </button>
          </div>
        ) : null}
      </div>
    </header>
  );
}
