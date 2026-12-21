import type {
  Alert,
  AlertCreate,
  AlertSeverity,
  AlertStatus,
  AlertUpdate,
  AppNotification,
  AuditEvent,
  AuditOutcome,
  AutomationHistoryItem,
  AutomationRunResult,
  AutomationSummary,
  AutomationTaskType,
  BackupArtifact,
  BackupCopy,
  BackupJob,
  BackupJobCreate,
  BackupPolicy,
  BackupPolicyCreate,
  BackupSchedule,
  BackupScheduleCreate,
  BackupSchedulePatch,
  DashboardSummary,
  ErrorEnvelope,
  HealthResponse,
  HostingAccount,
  HostingAccountCreate,
  HostingAccountPatch,
  JobSimulationRequest,
  JobSimulationResponse,
  ManagedSystem,
  ManagedSystemCreate,
  ManagedSystemPatch,
  MonitoringCheckResult,
  MonitoringComponentsResponse,
  MonitoringSummary,
  NeuboxBackupListRead,
  NeuboxEventRead,
  NeuboxOverviewRead,
  NeuboxRestorePreparationRead,
  NeuboxScheduleCreate,
  NeuboxSyncRead,
  NeuboxVerifyRead,
  NotificationStatus,
  Page,
  PageParams,
  QueueJob,
  QueueJobStatus,
  ReconciliationReport,
  ReconciliationRequest,
  RestoreRequest,
  RestoreRequestCreate,
  RestoreSimulationRequest,
  RestoreSimulationResponse,
  RestoreStatus,
  RetentionPlan,
  RetentionPreviewRequest,
  RPOReport,
  ScheduleKind,
  ScheduleOccurrenceStatus,
  SchedulePreviewRequest,
  SchedulePreviewResponse,
  StorageCapacity,
  StorageHealth,
  StorageHealthScenario,
  StorageLocation,
  StorageLocationCreate,
  StorageLocationPatch,
  StorageSummary,
  UsageBySystemResponse,
  VerificationStatus,
  AuthenticityStatus,
  EncryptionStatus,
  CatalogStatus,
  RecoveryStatus,
  JobStatus,
  JobType,
  SystemStatus,
  Criticality,
  SystemType,
  AgentStatus,
  Frequency,
  AccountStatus,
  StorageStatus,
  StorageType,
  UUID,
  Agent,
  Approval,
  ApprovalCreate,
  ApprovalDecisionRequest,
  ApprovalStatus,
  AuthSessionRead,
  ChangePasswordRequest,
  CsrfResponse,
  CurrentUserResponse,
  LoginRequest,
  LoginResponse,
  PasswordResetRequest,
  Permission,
  Role,
  SecurityEvent,
  SecuritySummary,
  SecurityUser,
  SensitiveOperation,
  SessionStatus,
  UserCreate,
  UserPatch,
  UserStatus,
} from '@/types/api';

export type ApiMode = 'mock' | 'local';

export interface ApiFilters extends PageParams {
  [key: string]: unknown;
}

export interface BackupSentinelApi {
  getHealth(): Promise<HealthResponse>;
  getDashboard(): Promise<DashboardSummary>;

  getCsrf(): Promise<CsrfResponse>;
  login(payload: LoginRequest): Promise<LoginResponse>;
  getCurrentUser(): Promise<CurrentUserResponse>;
  logout(): Promise<void>;
  changePassword(payload: ChangePasswordRequest): Promise<void>;

  listUsers(filters: ApiFilters & { status?: UserStatus }): Promise<Page<SecurityUser>>;
  getUser(id: UUID): Promise<SecurityUser>;
  createUser(payload: UserCreate): Promise<SecurityUser>;
  updateUser(id: UUID, payload: UserPatch): Promise<SecurityUser>;
  resetUserPassword(id: UUID, payload: PasswordResetRequest): Promise<void>;
  listRoles(): Promise<Role[]>;
  listPermissions(): Promise<Permission[]>;

  getSecuritySummary(): Promise<SecuritySummary>;
  listSecurityEvents(limit?: number): Promise<SecurityEvent[]>;
  listSecuritySessions(filters: ApiFilters & { status?: SessionStatus }): Promise<Page<AuthSessionRead>>;
  revokeSecuritySession(id: UUID): Promise<void>;

  listApprovals(
    filters: ApiFilters & { status?: ApprovalStatus; operation?: SensitiveOperation },
  ): Promise<Page<Approval>>;
  createApproval(payload: ApprovalCreate): Promise<Approval>;
  decideApproval(id: UUID, payload: ApprovalDecisionRequest): Promise<Approval>;

  listAccounts(filters: ApiFilters & { status?: AccountStatus; provider?: string }): Promise<Page<HostingAccount>>;
  createAccount(payload: HostingAccountCreate): Promise<HostingAccount>;
  getAccount(id: UUID): Promise<HostingAccount>;
  updateAccount(id: UUID, payload: HostingAccountPatch): Promise<HostingAccount>;

  listSystems(
    filters: ApiFilters & {
      hosting_account_id?: UUID;
      status?: SystemStatus;
      criticality?: Criticality;
      system_type?: SystemType;
    },
  ): Promise<Page<ManagedSystem>>;
  createSystem(payload: ManagedSystemCreate): Promise<ManagedSystem>;
  getSystem(id: UUID): Promise<ManagedSystem>;
  updateSystem(id: UUID, payload: ManagedSystemPatch): Promise<ManagedSystem>;

  listAgents(filters: ApiFilters & { hosting_account_id?: UUID; status?: AgentStatus }): Promise<Page<Agent>>;
  getAgent(id: UUID): Promise<Agent>;

  listPolicies(
    filters: ApiFilters & { system_id?: UUID; enabled?: boolean; frequency?: Frequency },
  ): Promise<Page<BackupPolicy>>;
  createPolicy(payload: BackupPolicyCreate): Promise<BackupPolicy>;
  getPolicy(id: UUID): Promise<BackupPolicy>;

  listBackups(
    filters: ApiFilters & {
      system_id?: UUID;
      verification_status?: VerificationStatus;
      authenticity_status?: AuthenticityStatus;
      encryption_status?: EncryptionStatus;
      storage_location_id?: UUID;
      catalog_status?: CatalogStatus;
      recovery_status?: RecoveryStatus;
      backup_type?: JobType;
      is_pinned?: boolean;
    },
  ): Promise<Page<BackupArtifact>>;
  getBackup(id: UUID): Promise<BackupArtifact>;
  listBackupCopies(id: UUID, filters?: PageParams): Promise<Page<BackupCopy>>;

  listJobs(
    filters: ApiFilters & { system_id?: UUID; status?: JobStatus; job_type?: JobType },
  ): Promise<Page<BackupJob>>;
  createJob(payload: BackupJobCreate): Promise<BackupJob>;
  getJob(id: UUID): Promise<BackupJob>;
  simulateJob(id: UUID, payload: JobSimulationRequest): Promise<JobSimulationResponse>;

  listStorage(
    filters: ApiFilters & { storage_type?: StorageType; status?: StorageStatus; is_primary?: boolean; root_alias?: string },
  ): Promise<Page<StorageLocation>>;
  createStorage(payload: StorageLocationCreate): Promise<StorageLocation>;
  getStorage(id: UUID): Promise<StorageLocation>;
  updateStorage(id: UUID, payload: StorageLocationPatch): Promise<StorageLocation>;
  getStorageCapacity(id: UUID): Promise<StorageCapacity>;
  getStorageHealth(id: UUID, scenario?: StorageHealthScenario): Promise<StorageHealth>;
  getStorageSummary(): Promise<StorageSummary>;
  getStorageUsageBySystem(): Promise<UsageBySystemResponse>;
  listStorageAlerts(
    filters: ApiFilters & { status?: AlertStatus; severity?: AlertSeverity; storage_location_id?: UUID },
  ): Promise<Page<Alert>>;
  previewReconciliation(payload: ReconciliationRequest): Promise<ReconciliationReport>;

  previewRetention(payload: RetentionPreviewRequest): Promise<RetentionPlan>;

  listRestorations(
    filters: ApiFilters & { status?: RestoreStatus; artifact_id?: UUID },
  ): Promise<Page<RestoreRequest>>;
  createRestoration(payload: RestoreRequestCreate): Promise<RestoreRequest>;
  getRestoration(id: UUID): Promise<RestoreRequest>;
  simulateRestoration(id: UUID, payload: RestoreSimulationRequest): Promise<RestoreSimulationResponse>;

  listAlerts(
    filters: ApiFilters & { status?: AlertStatus; severity?: AlertSeverity; system_id?: UUID },
  ): Promise<Page<Alert>>;
  createAlert(payload: AlertCreate): Promise<Alert>;
  getAlert(id: UUID): Promise<Alert>;
  updateAlert(id: UUID, payload: AlertUpdate): Promise<Alert>;

  listSchedules(
    filters: ApiFilters & { system_id?: UUID; enabled?: boolean; kind?: ScheduleKind },
  ): Promise<Page<BackupSchedule>>;
  createSchedule(payload: BackupScheduleCreate): Promise<BackupSchedule>;
  getSchedule(id: UUID): Promise<BackupSchedule>;
  updateSchedule(id: UUID, payload: BackupSchedulePatch): Promise<BackupSchedule>;
  listUpcomingSchedules(limit?: number): Promise<BackupSchedule[]>;
  previewSchedule(payload: SchedulePreviewRequest): Promise<SchedulePreviewResponse>;
  getAutomationSummary(): Promise<AutomationSummary>;
  listAutomationHistory(
    filters: ApiFilters & {
      schedule_id?: UUID;
      status?: ScheduleOccurrenceStatus;
      queue_status?: QueueJobStatus;
    },
  ): Promise<Page<AutomationHistoryItem>>;
  listAutomationJobs(
    filters: ApiFilters & { status?: QueueJobStatus; task_type?: AutomationTaskType; system_id?: UUID },
  ): Promise<Page<QueueJob>>;
  runAutomationOnce(): Promise<AutomationRunResult>;

  getNeuboxOverview(): Promise<NeuboxOverviewRead>;
  listNeuboxBackups(): Promise<NeuboxBackupListRead>;
  listNeuboxEvents(limit?: number): Promise<NeuboxEventRead[]>;
  syncNeubox(): Promise<NeuboxSyncRead>;
  verifyNeuboxBackup(id: UUID): Promise<NeuboxVerifyRead>;
  prepareNeuboxRestore(id: UUID): Promise<NeuboxRestorePreparationRead>;
  createNeuboxSchedule(payload: NeuboxScheduleCreate): Promise<BackupSchedule>;

  getMonitoringComponents(): Promise<MonitoringComponentsResponse>;
  getMonitoringSummary(): Promise<MonitoringSummary>;
  getMonitoringRpo(): Promise<RPOReport>;
  runMonitoringCheck(): Promise<MonitoringCheckResult>;

  listNotifications(
    filters: ApiFilters & { status?: NotificationStatus; severity?: AlertSeverity; unread_only?: boolean },
  ): Promise<Page<AppNotification>>;
  markNotificationRead(id: UUID): Promise<AppNotification>;

  listAuditEvents(
    filters: ApiFilters & { action?: string; entity_type?: string; outcome?: AuditOutcome; actor?: string },
  ): Promise<Page<AuditEvent>>;
}

const configuredBase = (import.meta.env.VITE_API_BASE_URL as string | undefined)?.trim();
export const API_BASE_URL = (configuredBase || 'http://127.0.0.1:8000').replace(/\/+$/, '');

export class ApiError extends Error {
  readonly status: number;
  readonly code: string;
  readonly details: unknown;
  readonly requestId: string | null;

  constructor(status: number, code: string, message: string, details?: unknown, requestId?: string | null) {
    super(message);
    this.name = 'ApiError';
    this.status = status;
    this.code = code;
    this.details = details;
    this.requestId = requestId ?? null;
  }
}

export function isErrorEnvelope(value: unknown): value is ErrorEnvelope {
  if (!value || typeof value !== 'object') return false;
  const candidate = value as Partial<ErrorEnvelope>;
  return Boolean(
    candidate.error &&
      typeof candidate.error === 'object' &&
      typeof candidate.error.code === 'string' &&
      typeof candidate.error.message === 'string',
  );
}

export const CSRF_COOKIE_NAME = 'sentinel_csrf';
export const SESSION_EXPIRED_EVENT = 'sentinel:session-expired';

let csrfFallbackToken: string | null = null;

function csrfToken(): string | null {
  if (typeof document !== 'undefined') {
    const match = document.cookie
      .split(';')
      .map((part) => part.trim())
      .find((part) => part.startsWith(`${CSRF_COOKIE_NAME}=`));
    if (match) return decodeURIComponent(match.slice(CSRF_COOKIE_NAME.length + 1));
  }
  return csrfFallbackToken;
}

function toQueryString(filters: Record<string, unknown>): string {
  const params = new URLSearchParams();
  for (const [key, value] of Object.entries(filters)) {
    if (value === undefined || value === null || value === '') continue;
    params.set(key, String(value));
  }
  const query = params.toString();
  return query ? `?${query}` : '';
}

async function request<T>(
  path: string,
  options: {
    method?: 'GET' | 'POST' | 'PATCH' | 'DELETE';
    body?: unknown;
    filters?: Record<string, unknown>;
    timeoutMs?: number;
  } = {},
): Promise<T> {
  const controller = new AbortController();
  const timeout = window.setTimeout(() => controller.abort(), options.timeoutMs ?? 12_000);
  const method = options.method ?? 'GET';
  const url = `${API_BASE_URL}${path}${options.filters ? toQueryString(options.filters) : ''}`;
  const token = method === 'GET' ? null : csrfToken();
  try {
    const response = await fetch(url, {
      method,
      headers: {
        Accept: 'application/json',
        ...(options.body === undefined ? {} : { 'Content-Type': 'application/json' }),
        ...(token ? { 'X-CSRF-Token': token } : {}),
      },
      body: options.body === undefined ? undefined : JSON.stringify(options.body),
      credentials: 'include',
      signal: controller.signal,
    });
    const text = await response.text();
    let payload: unknown = null;
    if (text) {
      try {
        payload = JSON.parse(text) as unknown;
      } catch {
        payload = text;
      }
    }
    if (!response.ok) {
      if (response.status === 401 && !path.endsWith('/auth/login') && !path.endsWith('/auth/me')) {
        csrfFallbackToken = null;
        window.dispatchEvent(new CustomEvent(SESSION_EXPIRED_EVENT));
      }
      if (isErrorEnvelope(payload)) {
        throw new ApiError(
          response.status,
          payload.error.code,
          payload.error.message,
          payload.error.details,
          payload.request_id,
        );
      }
      throw new ApiError(response.status, 'http_error', 'La API local devolvió una respuesta no válida.');
    }
    return payload as T;
  } catch (error) {
    if (error instanceof ApiError) throw error;
    if (error instanceof DOMException && error.name === 'AbortError') {
      throw new ApiError(0, 'timeout', 'La API local no respondió dentro del tiempo esperado.');
    }
    throw new ApiError(
      0,
      'network_error',
      'No fue posible conectar con la API local. Verifica que esté en 127.0.0.1:8000 y que el modo LOCAL DEMO esté activo.',
    );
  } finally {
    window.clearTimeout(timeout);
  }
}

const read = <T>(path: string, filters?: Record<string, unknown>) => request<T>(path, { filters });
const write = <T>(path: string, method: 'POST' | 'PATCH', body: unknown) => request<T>(path, { method, body });
const remove = <T>(path: string) => request<T>(path, { method: 'DELETE' });
const idPath = (base: string, id: string) => `${base}/${encodeURIComponent(id)}`;

export const httpApi: BackupSentinelApi = {
  getHealth: () => read<HealthResponse>('/health'),
  getDashboard: () => read<DashboardSummary>('/api/v1/dashboard/summary'),

  getCsrf: async () => {
    const response = await read<CsrfResponse>('/api/v1/auth/csrf');
    csrfFallbackToken = response.csrf_token;
    return response;
  },
  login: async (payload) => {
    const response = await write<LoginResponse>('/api/v1/auth/login', 'POST', payload);
    csrfFallbackToken = response.csrf_token;
    return response;
  },
  getCurrentUser: () => read<CurrentUserResponse>('/api/v1/auth/me'),
  logout: async () => {
    try {
      await write<void>('/api/v1/auth/logout', 'POST', {});
    } finally {
      csrfFallbackToken = null;
    }
  },
  changePassword: async (payload) => {
    try {
      await write<void>('/api/v1/auth/change-password', 'POST', payload);
    } finally {
      csrfFallbackToken = null;
    }
  },

  listUsers: (filters) => read<Page<SecurityUser>>('/api/v1/users', filters as Record<string, unknown>),
  getUser: (id) => read<SecurityUser>(idPath('/api/v1/users', id)),
  createUser: (payload) => write<SecurityUser>('/api/v1/users', 'POST', payload),
  updateUser: (id, payload) => write<SecurityUser>(idPath('/api/v1/users', id), 'PATCH', payload),
  resetUserPassword: (id, payload) =>
    write<void>(`${idPath('/api/v1/users', id)}/reset-password`, 'POST', payload),
  listRoles: () => read<Role[]>('/api/v1/roles'),
  listPermissions: () => read<Permission[]>('/api/v1/permissions'),

  getSecuritySummary: () => read<SecuritySummary>('/api/v1/security/summary'),
  listSecurityEvents: (limit = 100) => read<SecurityEvent[]>('/api/v1/security/events', { limit }),
  listSecuritySessions: (filters) =>
    read<Page<AuthSessionRead>>('/api/v1/security/sessions', filters as Record<string, unknown>),
  revokeSecuritySession: (id) => remove<void>(idPath('/api/v1/security/sessions', id)),

  listApprovals: (filters) =>
    read<Page<Approval>>('/api/v1/approvals', filters as Record<string, unknown>),
  createApproval: (payload) => write<Approval>('/api/v1/approvals', 'POST', payload),
  decideApproval: (id, payload) =>
    write<Approval>(`${idPath('/api/v1/approvals', id)}/decision`, 'POST', payload),

  listAccounts: (filters) =>
    read<Page<HostingAccount>>('/api/v1/hosting-accounts', filters as Record<string, unknown>),
  createAccount: (payload) => write<HostingAccount>('/api/v1/hosting-accounts', 'POST', payload),
  getAccount: (id) => read<HostingAccount>(idPath('/api/v1/hosting-accounts', id)),
  updateAccount: (id, payload) => write<HostingAccount>(idPath('/api/v1/hosting-accounts', id), 'PATCH', payload),

  listSystems: (filters) => read<Page<ManagedSystem>>('/api/v1/systems', filters as Record<string, unknown>),
  createSystem: (payload) => write<ManagedSystem>('/api/v1/systems', 'POST', payload),
  getSystem: (id) => read<ManagedSystem>(idPath('/api/v1/systems', id)),
  updateSystem: (id, payload) => write<ManagedSystem>(idPath('/api/v1/systems', id), 'PATCH', payload),

  listAgents: (filters) => read<Page<Agent>>('/api/v1/agents', filters as Record<string, unknown>),
  getAgent: (id) => read<Agent>(idPath('/api/v1/agents', id)),

  listPolicies: (filters) => read<Page<BackupPolicy>>('/api/v1/policies', filters as Record<string, unknown>),
  createPolicy: (payload) => write<BackupPolicy>('/api/v1/policies', 'POST', payload),
  getPolicy: (id) => read<BackupPolicy>(idPath('/api/v1/policies', id)),

  listBackups: (filters) => read<Page<BackupArtifact>>('/api/v1/backups', filters as Record<string, unknown>),
  getBackup: (id) => read<BackupArtifact>(idPath('/api/v1/backups', id)),
  listBackupCopies: (id, filters = {}) =>
    read<Page<BackupCopy>>(`${idPath('/api/v1/backups', id)}/copies`, filters as Record<string, unknown>),

  listJobs: (filters) => read<Page<BackupJob>>('/api/v1/jobs', filters as Record<string, unknown>),
  createJob: (payload) => write<BackupJob>('/api/v1/jobs', 'POST', payload),
  getJob: (id) => read<BackupJob>(idPath('/api/v1/jobs', id)),
  simulateJob: (id, payload) =>
    write<JobSimulationResponse>(`${idPath('/api/v1/jobs', id)}/simulate`, 'POST', payload),

  listStorage: (filters) => read<Page<StorageLocation>>('/api/v1/storage', filters as Record<string, unknown>),
  createStorage: (payload) => write<StorageLocation>('/api/v1/storage', 'POST', payload),
  getStorage: (id) => read<StorageLocation>(idPath('/api/v1/storage', id)),
  updateStorage: (id, payload) => write<StorageLocation>(idPath('/api/v1/storage', id), 'PATCH', payload),
  getStorageCapacity: (id) => read<StorageCapacity>(`${idPath('/api/v1/storage', id)}/capacity`),
  getStorageHealth: (id, scenario) =>
    read<StorageHealth>(`${idPath('/api/v1/storage', id)}/health`, scenario ? { scenario } : undefined),
  getStorageSummary: () => read<StorageSummary>('/api/v1/storage/summary'),
  getStorageUsageBySystem: () => read<UsageBySystemResponse>('/api/v1/storage/usage-by-system'),
  listStorageAlerts: (filters) =>
    read<Page<Alert>>('/api/v1/storage/alerts', filters as Record<string, unknown>),
  previewReconciliation: (payload) =>
    write<ReconciliationReport>('/api/v1/storage/reconciliation/preview', 'POST', payload),

  previewRetention: (payload) => write<RetentionPlan>('/api/v1/retention/preview', 'POST', payload),

  listRestorations: (filters) =>
    read<Page<RestoreRequest>>('/api/v1/restorations', filters as Record<string, unknown>),
  createRestoration: (payload) => write<RestoreRequest>('/api/v1/restorations', 'POST', payload),
  getRestoration: (id) => read<RestoreRequest>(idPath('/api/v1/restorations', id)),
  simulateRestoration: (id, payload) =>
    write<RestoreSimulationResponse>(`${idPath('/api/v1/restorations', id)}/simulate`, 'POST', payload),

  listAlerts: (filters) => read<Page<Alert>>('/api/v1/alerts', filters as Record<string, unknown>),
  createAlert: (payload) => write<Alert>('/api/v1/alerts', 'POST', payload),
  getAlert: (id) => read<Alert>(idPath('/api/v1/alerts', id)),
  updateAlert: (id, payload) => write<Alert>(idPath('/api/v1/alerts', id), 'PATCH', payload),

  listSchedules: (filters) => read<Page<BackupSchedule>>('/api/v1/schedules', filters as Record<string, unknown>),
  createSchedule: (payload) => write<BackupSchedule>('/api/v1/schedules', 'POST', payload),
  getSchedule: (id) => read<BackupSchedule>(idPath('/api/v1/schedules', id)),
  updateSchedule: (id, payload) => write<BackupSchedule>(idPath('/api/v1/schedules', id), 'PATCH', payload),
  listUpcomingSchedules: (limit = 10) => read<BackupSchedule[]>('/api/v1/schedules/upcoming', { limit }),
  previewSchedule: (payload) =>
    write<SchedulePreviewResponse>('/api/v1/schedules/preview', 'POST', payload),
  getAutomationSummary: () => read<AutomationSummary>('/api/v1/automation/summary'),
  listAutomationHistory: (filters) =>
    read<Page<AutomationHistoryItem>>('/api/v1/automation/history', filters as Record<string, unknown>),
  listAutomationJobs: (filters) =>
    read<Page<QueueJob>>('/api/v1/automation/jobs', filters as Record<string, unknown>),
  runAutomationOnce: () => write<AutomationRunResult>('/api/v1/automation/run', 'POST', {}),

  getNeuboxOverview: () => read<NeuboxOverviewRead>('/api/v1/neubox/overview'),
  listNeuboxBackups: () => read<NeuboxBackupListRead>('/api/v1/neubox/backups'),
  listNeuboxEvents: (limit = 20) => read<NeuboxEventRead[]>('/api/v1/neubox/events', { limit }),
  syncNeubox: () => write<NeuboxSyncRead>('/api/v1/neubox/sync', 'POST', {}),
  verifyNeuboxBackup: (id) =>
    write<NeuboxVerifyRead>(`${idPath('/api/v1/neubox/backups', id)}/verify`, 'POST', {}),
  prepareNeuboxRestore: (id) =>
    write<NeuboxRestorePreparationRead>(`${idPath('/api/v1/neubox/backups', id)}/restore-preparation`, 'POST', {}),
  createNeuboxSchedule: (payload) => write<BackupSchedule>('/api/v1/neubox/schedules', 'POST', payload),

  getMonitoringComponents: () => read<MonitoringComponentsResponse>('/api/v1/monitoring/components'),
  getMonitoringSummary: () => read<MonitoringSummary>('/api/v1/monitoring/summary'),
  getMonitoringRpo: () => read<RPOReport>('/api/v1/monitoring/rpo'),
  runMonitoringCheck: () => write<MonitoringCheckResult>('/api/v1/monitoring/check', 'POST', {}),

  listNotifications: (filters) =>
    read<Page<AppNotification>>('/api/v1/notifications', filters as Record<string, unknown>),
  markNotificationRead: (id) =>
    write<AppNotification>(`${idPath('/api/v1/notifications', id)}/read`, 'PATCH', {}),

  listAuditEvents: (filters) =>
    read<Page<AuditEvent>>('/api/v1/audit-events', filters as Record<string, unknown>),
};
