import { httpApi, type ApiMode, type BackupSentinelApi } from '@/api/client';
import { mockApi } from '@/api/mock/api';

export { ApiError, API_BASE_URL, httpApi, isErrorEnvelope } from '@/api/client';
export type { ApiMode, BackupSentinelApi } from '@/api/client';
export { mockApi } from '@/api/mock/api';

export function apiForMode(mode: ApiMode): BackupSentinelApi {
  return mode === 'local' ? httpApi : mockApi;
}
