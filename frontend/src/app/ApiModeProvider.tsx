import { createContext, useCallback, useContext, useEffect, useMemo, useState, type ReactNode } from 'react';
import type { ApiMode } from '@/api/client';
import { queryClient } from '@/app/queryClient';

interface ApiModeContextValue {
  mode: ApiMode;
  setMode: (mode: ApiMode) => void;
  label: string;
}

const ApiModeContext = createContext<ApiModeContextValue | null>(null);

function requestedMode(): ApiMode | null {
  const requested = new URLSearchParams(window.location.search).get('mode');
  return requested === 'mock' || requested === 'local' ? requested : null;
}

function readMode(): ApiMode {
  const requested = requestedMode();
  if (requested) return requested;
  try {
    return localStorage.getItem('bs-api-mode') === 'local' ? 'local' : 'mock';
  } catch {
    return 'mock';
  }
}

export function ApiModeProvider({ children }: { children: ReactNode }) {
  const [mode, setModeState] = useState<ApiMode>(readMode);

  const setMode = useCallback((next: ApiMode) => {
    setModeState(next);
    try {
      localStorage.setItem('bs-api-mode', next);
    } catch {
      // El modo sigue activo en memoria cuando localStorage no está disponible.
    }
    queryClient.clear();
  }, []);

  useEffect(() => {
    const requested = requestedMode();
    if (!requested) return;
    try {
      localStorage.setItem('bs-api-mode', requested);
    } catch {
      // El modo sigue activo en memoria cuando localStorage no está disponible.
    }
    const url = new URL(window.location.href);
    url.searchParams.delete('mode');
    window.history.replaceState({}, '', `${url.pathname}${url.search}${url.hash}`);
  }, []);

  const value = useMemo<ApiModeContextValue>(
    () => ({
      mode,
      setMode,
      label: mode === 'mock' ? 'MOCK' : 'LOCAL DEMO',
    }),
    [mode, setMode],
  );

  return <ApiModeContext.Provider value={value}>{children}</ApiModeContext.Provider>;
}

export function useApiMode(): ApiModeContextValue {
  const context = useContext(ApiModeContext);
  if (!context) throw new Error('useApiMode debe usarse dentro de ApiModeProvider');
  return context;
}
