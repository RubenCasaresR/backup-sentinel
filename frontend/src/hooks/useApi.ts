import { useMemo } from 'react';
import { apiForMode } from '@/api';
import { useApiMode } from '@/app/ApiModeProvider';

export function useApi() {
  const { mode, setMode, label } = useApiMode();
  const api = useMemo(() => apiForMode(mode), [mode]);
  return { api, mode, setMode, label };
}
