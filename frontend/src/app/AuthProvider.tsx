import { createContext, useCallback, useContext, useEffect, useMemo, useState, type ReactNode } from 'react';
import { ApiError, SESSION_EXPIRED_EVENT, httpApi } from '@/api/client';
import { mockApi } from '@/api/mock/api';
import { useApiMode } from '@/app/ApiModeProvider';
import { queryClient } from '@/app/queryClient';
import type { ChangePasswordRequest, LoginRequest, SecurityUser } from '@/types/api';

type AuthStatus = 'loading' | 'authenticated' | 'anonymous';

interface AuthContextValue {
  status: AuthStatus;
  user: SecurityUser | null;
  permissions: string[];
  error: string | null;
  isAuthenticated: boolean;
  mustChangePassword: boolean;
  isMockIdentity: boolean;
  hasPermission: (permission: string | null | undefined) => boolean;
  login: (payload: LoginRequest) => Promise<SecurityUser>;
  logout: () => Promise<void>;
  refresh: () => Promise<void>;
  changePassword: (payload: ChangePasswordRequest) => Promise<void>;
}

const AuthContext = createContext<AuthContextValue | null>(null);

function messageFor(error: unknown): string {
  if (error instanceof ApiError) {
    if (error.status === 401) return 'Usuario o contraseña incorrectos.';
    if (error.status === 429) return 'Demasiados intentos fallidos. Espera antes de volver a intentarlo.';
    return error.message;
  }
  return 'No fue posible completar la operación de autenticación.';
}

export function AuthProvider({ children }: { children: ReactNode }) {
  const { mode } = useApiMode();
  const [status, setStatus] = useState<AuthStatus>('loading');
  const [user, setUser] = useState<SecurityUser | null>(null);
  const [permissions, setPermissions] = useState<string[]>([]);
  const [error, setError] = useState<string | null>(null);

  const applySession = useCallback((nextUser: SecurityUser, nextPermissions: string[]) => {
    setUser(nextUser);
    setPermissions(nextPermissions);
    setStatus('authenticated');
    setError(null);
  }, []);

  const clearSession = useCallback(() => {
    setUser(null);
    setPermissions([]);
    setStatus('anonymous');
  }, []);

  const refresh = useCallback(async () => {
    setError(null);
    if (mode === 'mock') {
      const session = await mockApi.getCurrentUser();
      applySession(session.user, session.permissions);
      return;
    }
    try {
      const session = await httpApi.getCurrentUser();
      applySession(session.user, session.permissions);
      void httpApi.getCsrf().catch(() => undefined);
    } catch (refreshError) {
      clearSession();
      if (!(refreshError instanceof ApiError && refreshError.status === 401)) {
        setError(messageFor(refreshError));
      }
    }
  }, [applySession, clearSession, mode]);

  useEffect(() => {
    let active = true;
    setStatus('loading');
    setError(null);
    const load = async () => {
      try {
        const session = mode === 'mock' ? await mockApi.getCurrentUser() : await httpApi.getCurrentUser();
        if (active) applySession(session.user, session.permissions);
        if (active && mode === 'local') void httpApi.getCsrf().catch(() => undefined);
      } catch (loadError) {
        if (!active) return;
        clearSession();
        if (!(loadError instanceof ApiError && loadError.status === 401)) {
          setError(messageFor(loadError));
        }
      }
    };
    void load();
    return () => {
      active = false;
    };
  }, [applySession, clearSession, mode]);

  useEffect(() => {
    const onExpired = () => {
      if (mode !== 'local') return;
      clearSession();
      queryClient.clear();
      setError('La sesión expiró. Vuelve a iniciar sesión.');
    };
    window.addEventListener(SESSION_EXPIRED_EVENT, onExpired);
    return () => window.removeEventListener(SESSION_EXPIRED_EVENT, onExpired);
  }, [clearSession, mode]);

  const login = useCallback(
    async (payload: LoginRequest) => {
      setError(null);
      try {
        if (mode === 'mock') {
          const response = await mockApi.login(payload);
          applySession(response.user, response.permissions);
          queryClient.clear();
          return response.user;
        }
        await httpApi.getCsrf();
        const response = await httpApi.login(payload);
        applySession(response.user, response.permissions);
        queryClient.clear();
        return response.user;
      } catch (loginError) {
        setError(messageFor(loginError));
        throw loginError;
      }
    },
    [applySession, mode],
  );

  const logout = useCallback(async () => {
    try {
      if (mode === 'local') await httpApi.logout();
    } catch {
      // La sesión local se limpia igualmente; las cookies se eliminan al expirar.
    } finally {
      clearSession();
      queryClient.clear();
      setError(null);
    }
  }, [clearSession, mode]);

  const changePassword = useCallback(
    async (payload: ChangePasswordRequest) => {
      if (mode === 'mock') {
        throw new ApiError(
          422,
          'mock_only',
          'El modo MOCK no cambia contraseñas reales. Activa LOCAL DEMO para probar la autenticación.',
        );
      }
      await httpApi.changePassword(payload);
      clearSession();
      queryClient.clear();
      setError('Contraseña actualizada. Inicia sesión de nuevo.');
    },
    [clearSession, mode],
  );

  const hasPermission = useCallback(
    (permission: string | null | undefined) => {
      if (!permission) return true;
      if (mode === 'mock') return true;
      return permissions.includes(permission);
    },
    [mode, permissions],
  );

  const value = useMemo<AuthContextValue>(
    () => ({
      status,
      user,
      permissions,
      error,
      isAuthenticated: status === 'authenticated' && user !== null,
      mustChangePassword: user?.must_change_password ?? false,
      isMockIdentity: mode === 'mock',
      hasPermission,
      login,
      logout,
      refresh,
      changePassword,
    }),
    [status, user, permissions, error, mode, hasPermission, login, logout, refresh, changePassword],
  );

  return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>;
}

export function useAuth(): AuthContextValue {
  const context = useContext(AuthContext);
  if (!context) throw new Error('useAuth debe usarse dentro de AuthProvider');
  return context;
}
