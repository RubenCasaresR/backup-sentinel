export type UUID = string;
export type ISODateTime = string;
export type JsonObject = Record<string, unknown>;

export interface Page<T> {
  items: T[];
  total: number;
  page: number;
  page_size: number;
  pages: number;
}

export interface PageParams {
  page?: number;
  page_size?: number;
  search?: string;
  sort?: string;
  order?: 'asc' | 'desc';
}

export interface ErrorDetail {
  code: string;
  message: string;
  details?: unknown;
}

export interface ErrorEnvelope {
  error: ErrorDetail;
  request_id?: string | null;
}

export const ACCOUNT_STATUSES = ['ACTIVE', 'DISABLED', 'UNVERIFIED', 'ERROR'] as const;
export type AccountStatus = (typeof ACCOUNT_STATUSES)[number];

export const SYSTEM_STATUSES = ['ACTIVE', 'PAUSED', 'DISABLED'] as const;
export type SystemStatus = (typeof SYSTEM_STATUSES)[number];

export const AGENT_STATUSES = ['ONLINE', 'STALE', 'OFFLINE', 'DISABLED'] as const;
export type AgentStatus = (typeof AGENT_STATUSES)[number];

export const CRITICALITIES = ['LOW', 'MEDIUM', 'HIGH', 'CRITICAL'] as const;
export type Criticality = (typeof CRITICALITIES)[number];

export const SYSTEM_TYPES = ['WEBSITE', 'APPLICATION', 'DATABASE', 'MIXED'] as const;
export type SystemType = (typeof SYSTEM_TYPES)[number];

export const CONNECTION_PROTOCOLS = ['FTPS', 'SFTP', 'HTTPS'] as const;
export type ConnectionProtocol = (typeof CONNECTION_PROTOCOLS)[number];

export const EXECUTION_MODES = ['SIMULATED', 'LOCAL_LAB', 'PILOT', 'REAL'] as const;
export type ExecutionMode = (typeof EXECUTION_MODES)[number];

export const JOB_TYPES = ['FULL', 'FILES', 'DATABASE'] as const;
export type JobType = (typeof JOB_TYPES)[number];

export const JOB_STATUSES = [
  'REQUESTED',
  'QUEUED',
  'RUNNING',
  'ENCRYPTING',
  'TRANSFERRING',
  'VERIFYING',
  'COMPLETED',
  'FAILED',
  'CANCELLED',
  'BLOCKED',
] as const;
export type JobStatus = (typeof JOB_STATUSES)[number];

export const ENCRYPTION_STATUSES = ['ENCRYPTED', 'NOT_ENCRYPTED', 'PENDING', 'FAILED'] as const;
export type EncryptionStatus = (typeof ENCRYPTION_STATUSES)[number];

export const AUTHENTICITY_STATUSES = ['VERIFIED', 'PENDING', 'FAILED', 'UNKNOWN'] as const;
export type AuthenticityStatus = (typeof AUTHENTICITY_STATUSES)[number];

export const VERIFICATION_STATUSES = ['VERIFIED', 'PENDING', 'FAILED'] as const;
export type VerificationStatus = (typeof VERIFICATION_STATUSES)[number];

export const STORAGE_TYPES = ['LOCAL', 'EXTERNAL', 'NAS', 'HDD', 'SSD', 'WINDOWS_DIRECTORY'] as const;
export type StorageType = (typeof STORAGE_TYPES)[number];

export const STORAGE_STATUSES = [
  'AVAILABLE',
  'OFFLINE',
  'READ_ONLY',
  'LOW_SPACE',
  'FULL',
  'UNVERIFIED',
  'ERROR',
  'ACTIVE',
  'DEGRADED',
  'UNAVAILABLE',
  'DISABLED',
] as const;
export type StorageStatus = (typeof STORAGE_STATUSES)[number];

export const CATALOG_STATUSES = [
  'CATALOGED',
  'RECEIVED',
  'AUTHENTICATED',
  'VERIFIED',
  'RESTORED',
  'INVALID',
  'MISSING',
] as const;
export type CatalogStatus = (typeof CATALOG_STATUSES)[number];

export const RECOVERY_STATUSES = ['NOT_REQUESTED', 'REQUESTED', 'COMPLETED', 'FAILED', 'BLOCKED'] as const;
export type RecoveryStatus = (typeof RECOVERY_STATUSES)[number];

export const COPY_STATUSES = ['PENDING', 'COPYING', 'VERIFIED', 'FAILED', 'MISSING'] as const;
export type CopyStatus = (typeof COPY_STATUSES)[number];

export const CAPACITY_SOURCES = ['MEASURED', 'SIMULATED', 'CONFIGURED'] as const;
export type CapacitySource = (typeof CAPACITY_SOURCES)[number];

export const RECONCILIATION_STATUSES = ['COMPLETED', 'PARTIAL', 'FAILED'] as const;
export type ReconciliationStatus = (typeof RECONCILIATION_STATUSES)[number];

export const STORAGE_HEALTH_SCENARIOS = [
  'connected',
  'disconnected',
  'read_only',
  'full',
  'wrong_device',
  'mountpoint_without_device',
] as const;
export type StorageHealthScenario = (typeof STORAGE_HEALTH_SCENARIOS)[number];

export const FREQUENCIES = ['HOURLY', 'DAILY', 'WEEKLY', 'MONTHLY'] as const;
export type Frequency = (typeof FREQUENCIES)[number];

export const RESTORE_STATUSES = [
  'REQUESTED',
  'VALIDATING',
  'READY',
  'RUNNING',
  'COMPLETED',
  'FAILED',
  'REJECTED',
  'BLOCKED',
  'CANCELLED',
] as const;
export type RestoreStatus = (typeof RESTORE_STATUSES)[number];

export const RESTORE_VERIFICATIONS = ['PENDING', 'VERIFIED', 'FAILED', 'BLOCKED'] as const;
export type RestoreVerification = (typeof RESTORE_VERIFICATIONS)[number];

export const ALERT_SEVERITIES = ['INFO', 'LOW', 'MEDIUM', 'HIGH', 'CRITICAL'] as const;
export type AlertSeverity = (typeof ALERT_SEVERITIES)[number];

export const ALERT_STATUSES = ['OPEN', 'ACKNOWLEDGED', 'RESOLVED'] as const;
export type AlertStatus = (typeof ALERT_STATUSES)[number];

export const AUDIT_OUTCOMES = ['SUCCESS', 'FAILURE', 'DENIED'] as const;
export type AuditOutcome = (typeof AUDIT_OUTCOMES)[number];

export const SIMULATION_SCENARIOS = ['success', 'failure', 'incomplete', 'blocked'] as const;
export type SimulationScenario = (typeof SIMULATION_SCENARIOS)[number];

export const SCHEDULE_KINDS = ['DAILY', 'WEEKLY', 'MONTHLY', 'INTERVAL', 'MANUAL'] as const;
export type ScheduleKind = (typeof SCHEDULE_KINDS)[number];

export const AUTOMATION_TASK_TYPES = [
  'BACKUP_FULL',
  'BACKUP_FILES',
  'BACKUP_DATABASE',
  'DETECT_CHANGES',
  'DOWNLOAD_BACKUP',
  'VERIFY_BACKUP',
  'RECONCILE_STORAGE',
  'CAPACITY_CHECK',
  'RETENTION_SIMULATION',
  'COPY_TO_SECONDARY',
  'AGENT_CHECK',
] as const;
export type AutomationTaskType = (typeof AUTOMATION_TASK_TYPES)[number];

export const SCHEDULE_OCCURRENCE_STATUSES = [
  'PENDING',
  'QUEUED',
  'RUNNING',
  'COMPLETED',
  'FAILED',
  'SKIPPED',
  'MISSED',
  'CANCELLED',
] as const;
export type ScheduleOccurrenceStatus = (typeof SCHEDULE_OCCURRENCE_STATUSES)[number];

export const QUEUE_JOB_STATUSES = ['QUEUED', 'RUNNING', 'COMPLETED', 'FAILED', 'CANCELLED', 'DEAD_LETTER'] as const;
export type QueueJobStatus = (typeof QUEUE_JOB_STATUSES)[number];

export const COMPONENT_KINDS = [
  'API',
  'DATABASE',
  'SCHEDULER',
  'QUEUE',
  'BACKUP_ENGINE',
  'TRANSFER_ENGINE',
  'VERIFICATION_ENGINE',
  'RESTORE_ENGINE',
  'PRIMARY_STORAGE',
  'SECONDARY_STORAGE',
  'AGENT',
  'NEUBOX',
  'RESTORE_VERIFICATION',
] as const;
export type ComponentKind = (typeof COMPONENT_KINDS)[number];

export const COMPONENT_HEALTHS = ['HEALTHY', 'DEGRADED', 'UNAVAILABLE', 'UNKNOWN', 'DISABLED', 'SIMULATED'] as const;
export type ComponentHealth = (typeof COMPONENT_HEALTHS)[number];

export const RPO_STATUSES = ['UNKNOWN', 'HEALTHY', 'AT_RISK', 'BREACHED', 'NO_BACKUP'] as const;
export type RPOStatus = (typeof RPO_STATUSES)[number];

export const NOTIFICATION_STATUSES = ['UNREAD', 'READ'] as const;
export type NotificationStatus = (typeof NOTIFICATION_STATUSES)[number];

export interface HostingAccount {
  id: UUID;
  name: string;
  provider: string;
  host: string;
  connection_protocol: ConnectionProtocol;
  credentials_configured: boolean;
  status: AccountStatus;
  created_at: ISODateTime;
  updated_at: ISODateTime;
  last_checked_at: ISODateTime | null;
  is_demo: boolean;
}

export interface HostingAccountCreate {
  name: string;
  provider: string;
  host: string;
  connection_protocol: ConnectionProtocol;
  credentials_reference: string;
  status?: AccountStatus;
}

export interface HostingAccountPatch {
  name?: string;
  provider?: string;
  host?: string;
  connection_protocol?: ConnectionProtocol;
  credentials_reference?: string;
  status?: AccountStatus;
}

export interface ManagedSystem {
  id: UUID;
  hosting_account_id: UUID;
  name: string;
  domain: string;
  system_type: SystemType;
  description: string | null;
  authorized_directories: string[];
  database_references: string[];
  criticality: Criticality;
  status: SystemStatus;
  created_at: ISODateTime;
  updated_at: ISODateTime;
  is_demo: boolean;
}

export interface ManagedSystemCreate {
  hosting_account_id: UUID;
  name: string;
  domain: string;
  system_type: SystemType;
  description?: string | null;
  authorized_directories?: string[];
  database_references?: string[];
  criticality?: Criticality;
  status?: SystemStatus;
}

export type ManagedSystemPatch = Partial<Omit<ManagedSystemCreate, 'hosting_account_id'>>;

export interface Agent {
  id: UUID;
  hosting_account_id: UUID;
  name: string;
  version: string;
  capability_profile: JsonObject;
  status: AgentStatus;
  last_communication_at: ISODateTime | null;
  public_key_ids: string[];
  created_at: ISODateTime;
  updated_at: ISODateTime;
  is_demo: boolean;
}

export interface BackupPolicy {
  id: UUID;
  system_id: UUID;
  name: string;
  frequency: Frequency;
  backup_type: JobType;
  retention_days: number;
  retention_copies: number;
  weekly_retention_weeks: number;
  monthly_retention_months: number;
  minimum_copies: number;
  protect_pinned: boolean;
  max_jobs: number;
  storage_budget_bytes: number;
  allowed_window: JsonObject;
  enabled: boolean;
  created_at: ISODateTime;
  updated_at: ISODateTime;
  is_demo: boolean;
}

export interface BackupPolicyCreate {
  system_id: UUID;
  name: string;
  frequency: Frequency;
  backup_type: JobType;
  retention_days: number;
  retention_copies: number;
  weekly_retention_weeks: number;
  monthly_retention_months: number;
  minimum_copies: number;
  protect_pinned: boolean;
  max_jobs: number;
  storage_budget_bytes: number;
  allowed_window: JsonObject;
  enabled: boolean;
}

export interface BackupArtifact {
  id: UUID;
  system_id: UUID;
  hosting_account_id: UUID | null;
  retention_policy_id: UUID | null;
  storage_location_id: UUID;
  backup_type: JobType;
  agent_identity: string | null;
  size_bytes: number;
  sha256: string;
  encryption_status: EncryptionStatus;
  authenticity_status: AuthenticityStatus;
  verification_status: VerificationStatus;
  catalog_status: CatalogStatus;
  recovery_status: RecoveryStatus;
  storage_reference: string;
  manifest_version: string;
  manifest_valid: boolean;
  physical_expected: boolean;
  is_pinned: boolean;
  pin_reason: string | null;
  key_id: string;
  last_verified_at: ISODateTime | null;
  execution_mode: ExecutionMode;
  created_at: ISODateTime;
  updated_at: ISODateTime;
  is_demo: boolean;
}

export interface BackupCopy {
  id: UUID;
  artifact_id: UUID;
  storage_location_id: UUID;
  size_bytes: number;
  sha256: string;
  storage_reference: string;
  status: CopyStatus;
  attempts: number;
  last_error: string | null;
  verified_at: ISODateTime | null;
  created_at: ISODateTime;
  updated_at: ISODateTime;
  is_demo: boolean;
}

export interface BackupJob {
  id: UUID;
  system_id: UUID;
  policy_id: UUID | null;
  backup_artifact_id: UUID | null;
  job_type: JobType;
  requested_at: ISODateTime;
  status: JobStatus;
  priority: number;
  attempts: number;
  started_at: ISODateTime | null;
  finished_at: ISODateTime | null;
  result: string | null;
  execution_mode: ExecutionMode;
  created_at: ISODateTime;
  updated_at: ISODateTime;
  is_demo: boolean;
}

export interface BackupJobCreate {
  system_id: UUID;
  policy_id?: UUID | null;
  job_type?: JobType;
  priority?: number;
  execution_mode?: ExecutionMode;
}

export interface JobSimulationRequest {
  scenario: SimulationScenario;
  artifact_size_bytes?: number;
}

export interface JobSimulationResponse {
  job: BackupJob;
  artifact: BackupArtifact | null;
  mode: ExecutionMode;
  simulated: boolean;
  provenance: string;
  scenario: SimulationScenario;
}

export interface RestoreRequest {
  id: UUID;
  backup_artifact_id: UUID;
  authorized_destination: string;
  status: RestoreStatus;
  requested_at: ISODateTime;
  verification_result: RestoreVerification;
  recovery_report_reference: string | null;
  result: string | null;
  completed_at: ISODateTime | null;
  failure_code?: string | null;
  provenance?: string;
  execution_mode: ExecutionMode;
  created_at: ISODateTime;
  updated_at: ISODateTime;
  is_demo: boolean;
}

export interface RestoreRequestCreate {
  backup_artifact_id: UUID;
  authorized_destination: string;
  execution_mode?: ExecutionMode;
}

export interface RestoreSimulationRequest {
  scenario: SimulationScenario;
}

export interface RestoreSimulationResponse {
  request: RestoreRequest;
  mode: ExecutionMode;
  simulated: boolean;
  provenance: string;
  scenario: SimulationScenario;
}

export interface Alert {
  id: UUID;
  system_id: UUID | null;
  storage_location_id: UUID | null;
  severity: AlertSeverity;
  status: AlertStatus;
  category: string;
  title: string;
  message: string;
  resolved_at: ISODateTime | null;
  created_at: ISODateTime;
  updated_at: ISODateTime;
  is_demo: boolean;
}

export interface AlertCreate {
  system_id?: UUID | null;
  severity: AlertSeverity;
  category: string;
  title: string;
  message: string;
}

export interface AlertUpdate {
  action: 'ACKNOWLEDGE' | 'RESOLVE';
  evidence?: string | null;
}

export interface BackupSchedule {
  id: UUID;
  system_id: UUID;
  policy_id: UUID | null;
  name: string;
  kind: ScheduleKind;
  timezone: string;
  local_time: string | null;
  weekday: number | null;
  day_of_month: number | null;
  interval_minutes: number | null;
  task_type: AutomationTaskType;
  execution_mode: ExecutionMode;
  priority: number;
  enabled: boolean;
  next_run_at: ISODateTime | null;
  last_run_at: ISODateTime | null;
  max_attempts: number;
  retry_backoff_seconds: number;
  catch_up_grace_minutes: number;
  created_at: ISODateTime;
  updated_at: ISODateTime;
  is_demo: boolean;
}

export interface BackupScheduleCreate {
  system_id: UUID;
  policy_id?: UUID | null;
  name: string;
  kind: ScheduleKind;
  timezone?: string;
  local_time?: string | null;
  weekday?: number | null;
  day_of_month?: number | null;
  interval_minutes?: number | null;
  task_type?: AutomationTaskType;
  priority?: number;
  enabled?: boolean;
  max_attempts?: number;
  retry_backoff_seconds?: number;
  catch_up_grace_minutes?: number;
}

export type BackupSchedulePatch = Partial<Omit<BackupScheduleCreate, 'system_id'>>;

export interface SchedulePreviewRequest {
  kind: ScheduleKind;
  timezone?: string;
  local_time?: string | null;
  weekday?: number | null;
  day_of_month?: number | null;
  interval_minutes?: number | null;
  count?: number;
}

export interface SchedulePreviewResponse {
  timezone: string;
  generated_at: ISODateTime;
  runs: ISODateTime[];
  simulated: boolean;
  notes: string[];
}

export interface ScheduleOccurrence {
  id: UUID;
  schedule_id: UUID;
  scheduled_for: ISODateTime;
  status: ScheduleOccurrenceStatus;
  dedupe_key: string;
  attempt_count: number;
  recovered: boolean;
  failure_code: string | null;
  result: string | null;
  queued_at: ISODateTime | null;
  started_at: ISODateTime | null;
  finished_at: ISODateTime | null;
  created_at: ISODateTime;
  updated_at: ISODateTime;
  is_demo: boolean;
}

export interface QueueJob {
  id: UUID;
  occurrence_id: UUID | null;
  system_id: UUID | null;
  backup_job_id: UUID | null;
  task_type: AutomationTaskType;
  status: QueueJobStatus;
  priority: number;
  idempotency_key: string;
  available_at: ISODateTime;
  attempts: number;
  max_attempts: number;
  retry_base_seconds: number;
  retry_cap_seconds: number;
  lease_token: string | null;
  lease_expires_at: ISODateTime | null;
  heartbeat_at: ISODateTime | null;
  recovery_count: number;
  last_error_code: string | null;
  last_error: string | null;
  result: string | null;
  payload: JsonObject;
  is_simulated: boolean;
  real_operations_blocked: boolean;
  started_at: ISODateTime | null;
  finished_at: ISODateTime | null;
  created_at: ISODateTime;
  updated_at: ISODateTime;
  is_demo: boolean;
}

export interface AutomationHistoryItem {
  occurrence_id: UUID;
  schedule_id: UUID;
  schedule_name: string;
  system_id: UUID;
  task_type: AutomationTaskType;
  scheduled_for: ISODateTime;
  occurrence_status: ScheduleOccurrenceStatus;
  queue_status: QueueJobStatus | null;
  result: string | null;
  attempt_count: number;
  recovered: boolean;
  created_at: ISODateTime;
}

export interface AutomationSummary {
  generated_at: ISODateTime;
  mode: string;
  simulated: boolean;
  schedules_total: number;
  schedules_enabled: number;
  schedules_due: number;
  schedules_manual: number;
  queue_queued: number;
  queue_running: number;
  queue_failed: number;
  queue_dead_letter: number;
  occurrences_completed: number;
  occurrences_failed: number;
  occurrences_missed: number;
  occurrences_recovered: number;
  notifications_unread: number;
  next_run_at: ISODateTime | null;
  last_run_at: ISODateTime | null;
  notes: string[];
}

export interface AutomationRunResult {
  generated_at: ISODateTime;
  mode: string;
  simulated: boolean;
  due_schedules: number;
  enqueued: number;
  missed: number;
  recovered: number;
  recovery_exhausted: number;
  processed: number;
  queue_status: QueueJobStatus | null;
  result: string | null;
  notes: string[];
}

export interface ComponentHealthSnapshot {
  id: UUID | null;
  component: ComponentKind;
  status: ComponentHealth;
  source: string;
  reason: string;
  latency_ms: number | null;
  simulated: boolean;
  checked_at: ISODateTime | null;
  details: JsonObject;
}

export interface MonitoringComponentsResponse {
  generated_at: ISODateTime;
  mode: string;
  simulated: boolean;
  items: ComponentHealthSnapshot[];
  counts: Record<string, number>;
  notes: string[];
}

export interface RPOSystem {
  system_id: UUID;
  system_name: string;
  criticality: Criticality;
  last_received_at: ISODateTime | null;
  last_verified_at: ISODateTime | null;
  age_hours: number | null;
  status: RPOStatus;
  simulated: boolean;
  reason: string;
}

export interface RPOReport {
  generated_at: ISODateTime;
  mode: string;
  simulated: boolean;
  threshold_hours: number;
  overall_status: RPOStatus;
  systems_total: number;
  healthy: number;
  at_risk: number;
  breached: number;
  no_backup: number;
  unknown: number;
  items: RPOSystem[];
  notes: string[];
}

export interface PlatformMetrics {
  systems_total: number;
  systems_active: number;
  jobs_total: number;
  jobs_completed: number;
  jobs_failed: number;
  jobs_pending: number;
  artifacts_total: number;
  artifacts_verified: number;
  alerts_open: number;
  notifications_unread: number;
  queue_total: number;
  schedules_enabled: number;
  simulated: boolean;
}

export interface MonitoringSummary {
  generated_at: ISODateTime;
  mode: string;
  simulated: boolean;
  component_counts: Record<string, number>;
  overall_component_status: ComponentHealth;
  components: ComponentHealthSnapshot[];
  rpo: RPOReport;
  metrics: PlatformMetrics;
  notes: string[];
}

export interface MonitoringCheckResult {
  generated_at: ISODateTime;
  mode: string;
  simulated: boolean;
  checked: number;
  alerts_created: number;
  notifications_created: number;
  items: ComponentHealthSnapshot[];
  notes: string[];
}

export interface AppNotification {
  id: UUID;
  alert_id: UUID | null;
  severity: AlertSeverity;
  status: NotificationStatus;
  title: string;
  message: string;
  channel: string;
  delivery_status: string;
  read_at: ISODateTime | null;
  created_at: ISODateTime;
  updated_at: ISODateTime;
  is_demo: boolean;
}

export interface AuditEvent {
  id: UUID;
  occurred_at: ISODateTime;
  actor: string;
  action: string;
  entity_type: string;
  entity_id: string;
  outcome: AuditOutcome;
  details: JsonObject;
  request_id: string | null;
  is_demo: boolean;
}

export interface RecentExecution {
  id: UUID;
  system_id: UUID;
  system_name: string;
  job_type: JobType;
  status: JobStatus;
  requested_at: ISODateTime;
  finished_at: ISODateTime | null;
  execution_mode: ExecutionMode;
  is_demo: boolean;
}

export interface ActivityItem {
  id: UUID;
  occurred_at: ISODateTime;
  actor: string;
  action: string;
  entity_type: string;
  entity_id: string;
  outcome: AuditOutcome;
  is_demo: boolean;
}

export interface BackupTrend {
  day: string;
  completed_jobs: number;
  artifacts_created: number;
}

export interface SystemWithoutRecentBackup {
  id: UUID;
  name: string;
  last_verified_backup_at: ISODateTime | null;
}

export interface DashboardStorageSummary {
  used_bytes: number;
  verified_bytes: number;
  configured_capacity_bytes: number | null;
  available_bytes: number | null;
  capacity_verified: boolean;
  simulated: boolean;
  note: string;
}

export interface DashboardSummary {
  generated_at: ISODateTime;
  mode: string;
  simulated: boolean;
  systems_total: number;
  systems_active: number;
  systems_without_recent_backup_count: number;
  systems_without_recent_backup: SystemWithoutRecentBackup[];
  pending_jobs: number;
  failed_jobs: number;
  verified_backups: number;
  pending_verification: number;
  open_alerts: number;
  storage: DashboardStorageSummary;
  recent_executions: RecentExecution[];
  activity: ActivityItem[];
  trends: BackupTrend[];
  platform_status: string;
  demo_records: Record<string, number>;
  real_records: Record<string, number>;
  notes: string[];
}

export interface HealthResponse {
  status: string;
  service: string;
  version: string;
  environment: string;
  mode: string;
  simulated_only: boolean;
  real_operations_enabled: boolean;
  database_ok: boolean;
  database_dialect: string;
  generated_at: ISODateTime;
}

export interface StorageLocation {
  id: UUID;
  name: string;
  storage_type: StorageType;
  root_alias: string;
  location_reference: string;
  configured_capacity_bytes: number | null;
  total_bytes: number | null;
  available_bytes: number | null;
  used_bytes: number | null;
  backup_bytes: number;
  reserved_bytes: number;
  minimum_free_bytes: number;
  warning_percent: number;
  critical_percent: number;
  block_percent: number;
  capacity_verified: boolean;
  status: StorageStatus;
  is_primary: boolean;
  read_only: boolean;
  device_identity: string | null;
  device_identity_verified: boolean;
  operation_mode: ExecutionMode;
  last_checked_at: ISODateTime | null;
  last_capacity_at: ISODateTime | null;
  last_error: string | null;
  created_at: ISODateTime;
  updated_at: ISODateTime;
  is_demo: boolean;
}

export interface StorageLocationCreate {
  name: string;
  storage_type: StorageType;
  root_alias: string;
  location_reference: string;
  configured_capacity_bytes?: number | null;
  total_bytes?: number | null;
  available_bytes?: number | null;
  reserved_bytes?: number;
  minimum_free_bytes?: number;
  warning_percent?: number;
  critical_percent?: number;
  block_percent?: number;
  is_primary?: boolean;
  read_only?: boolean;
  device_identity?: string | null;
  device_identity_verified?: boolean;
  operation_mode?: ExecutionMode;
}

export interface StorageLocationPatch {
  name?: string;
  configured_capacity_bytes?: number | null;
  total_bytes?: number | null;
  available_bytes?: number | null;
  reserved_bytes?: number;
  minimum_free_bytes?: number;
  warning_percent?: number;
  critical_percent?: number;
  block_percent?: number;
  is_primary?: boolean;
  read_only?: boolean;
  device_identity?: string | null;
  device_identity_verified?: boolean;
}

export interface StorageCapacity {
  storage_location_id: UUID;
  total_bytes: number | null;
  available_bytes: number | null;
  used_bytes: number | null;
  backup_bytes: number;
  reserved_bytes: number;
  minimum_free_bytes: number;
  usage_percent: number;
  warning_percent: number;
  critical_percent: number;
  block_percent: number;
  level: string;
  status: StorageStatus;
  writes_allowed: boolean;
  capacity_verified: boolean;
  source: CapacitySource;
  simulated: boolean;
  observed_at: ISODateTime;
  note: string;
}

export interface StorageHealth {
  storage_location_id: UUID;
  name: string;
  status: StorageStatus;
  level: string;
  total_bytes: number | null;
  available_bytes: number | null;
  used_bytes: number | null;
  backup_bytes: number;
  reserved_bytes: number;
  minimum_free_bytes: number;
  usage_percent: number;
  connected: boolean;
  mounted: boolean;
  read_only: boolean;
  device_identity: string | null;
  device_identity_verified: boolean;
  writes_allowed: boolean;
  capacity_verified: boolean;
  simulated: boolean;
  scenario: string | null;
  checked_at: ISODateTime;
  reasons: string[];
  notes: string[];
}

export interface StorageLocationSummary {
  id: UUID;
  name: string;
  status: StorageStatus;
  total_bytes: number | null;
  available_bytes: number | null;
  used_bytes: number | null;
  backup_bytes: number;
  usage_percent: number;
  capacity_verified: boolean;
  is_primary: boolean;
  simulated: boolean;
}

export interface StorageSummary {
  generated_at: ISODateTime;
  mode: string;
  simulated: boolean;
  locations_total: number;
  locations_available: number;
  capacity_total_bytes: number;
  available_bytes: number;
  used_bytes: number;
  backup_bytes: number;
  reserved_bytes: number;
  usage_percent: number;
  capacity_verified: boolean;
  backups_total: number;
  copies_total: number;
  verified_copies: number;
  pending_verification: number;
  corrupt_backups: number;
  disconnected_locations: number;
  open_alerts: number;
  retention_candidates: number;
  reclaimable_bytes: number;
  locations: StorageLocationSummary[];
  notes: string[];
}

export interface UsageBySystem {
  system_id: UUID;
  system_name: string;
  backups_count: number;
  verified_backups: number;
  primary_bytes: number;
  copy_bytes: number;
  total_bytes: number;
  last_backup_at: ISODateTime | null;
  simulated: boolean;
}

export interface UsageBySystemResponse {
  generated_at: ISODateTime;
  mode: string;
  simulated: boolean;
  items: UsageBySystem[];
  total_bytes: number;
}

export interface ReconciliationRequest {
  storage_location_id?: UUID | null;
  include_orphans?: boolean;
  max_files?: number;
}

export interface ReconciliationIssue {
  type: string;
  severity: string;
  storage_location_id: UUID | null;
  artifact_id: UUID | null;
  reference: string | null;
  message: string;
  expected: string | null;
  actual: string | null;
  simulated: boolean;
}

export interface ReconciliationReport {
  id: UUID;
  created_at: ISODateTime;
  storage_location_id: UUID | null;
  status: ReconciliationStatus;
  summary: JsonObject;
  issues: ReconciliationIssue[];
  simulated: boolean;
}

export interface RetentionPreviewRequest {
  system_id?: UUID | null;
  policy_id?: UUID | null;
  dry_run?: boolean;
}

export interface RetentionCandidate {
  artifact_id: UUID;
  system_id: UUID;
  policy_id: UUID | null;
  created_at: ISODateTime;
  age_days: number;
  size_bytes: number;
  reason: string;
  protected: boolean;
  protected_reasons: string[];
  reclaimable: boolean;
}

export interface RetentionPlan {
  generated_at: ISODateTime;
  dry_run: boolean;
  execution_enabled: boolean;
  deletion_performed: boolean;
  system_id: UUID | null;
  policy_ids: UUID[];
  total_artifacts: number;
  candidates: RetentionCandidate[];
  retained: RetentionCandidate[];
  reclaimable_bytes: number;
  warnings: string[];
  notes: string[];
}

export const USER_STATUSES = ['ACTIVE', 'DISABLED', 'LOCKED', 'PENDING_PASSWORD_CHANGE'] as const;
export type UserStatus = (typeof USER_STATUSES)[number];

export const SESSION_STATUSES = ['ACTIVE', 'REVOKED', 'EXPIRED'] as const;
export type SessionStatus = (typeof SESSION_STATUSES)[number];

export const APPROVAL_STATUSES = ['PENDING', 'APPROVED', 'REJECTED', 'EXPIRED', 'CANCELLED'] as const;
export type ApprovalStatus = (typeof APPROVAL_STATUSES)[number];

export const APPROVAL_DECISIONS = ['APPROVE', 'REJECT'] as const;
export type ApprovalDecision = (typeof APPROVAL_DECISIONS)[number];

export const SENSITIVE_OPERATIONS = [
  'RESTORE_REAL',
  'DELETE_BACKUP',
  'REMOTE_CLEANUP',
  'RETENTION_EXECUTE',
  'REPLICATE_REAL',
  'NEUBOX_CONNECT',
  'EXECUTE_COMMAND',
  'MODIFY_CREDENTIALS',
  'ENABLE_REAL_ENGINE',
] as const;
export type SensitiveOperation = (typeof SENSITIVE_OPERATIONS)[number];

export const ROLE_NAMES = ['ADMIN', 'OPERATOR', 'AUDITOR', 'VIEWER'] as const;
export type RoleName = (typeof ROLE_NAMES)[number];

export interface Permission {
  id: UUID;
  code: string;
  description: string;
}

export interface Role {
  id: UUID;
  name: string;
  description: string;
  is_system: boolean;
  permissions: Permission[];
}

export interface SecurityUser {
  id: UUID;
  name: string;
  username: string;
  email: string | null;
  status: UserStatus;
  roles: string[];
  last_login_at: ISODateTime | null;
  password_changed_at: ISODateTime | null;
  must_change_password: boolean;
  security_version: number;
  created_at: ISODateTime;
  updated_at: ISODateTime;
  is_demo: boolean;
}

export interface UserCreate {
  name: string;
  username: string;
  email?: string | null;
  password: string;
  roles: string[];
  must_change_password?: boolean;
}

export interface UserPatch {
  name?: string;
  email?: string | null;
  status?: UserStatus;
  roles?: string[];
}

export interface PasswordResetRequest {
  new_password: string;
  reason?: string;
}

export interface ChangePasswordRequest {
  current_password: string;
  new_password: string;
}

export interface CurrentUserResponse {
  user: SecurityUser;
  session_id: UUID;
  csrf_token?: string | null;
  expires_at: ISODateTime;
  permissions: string[];
}

export interface LoginRequest {
  username: string;
  password: string;
}

export interface LoginResponse extends CurrentUserResponse {
  csrf_token: string;
}

export interface CsrfResponse {
  csrf_token: string;
  header_name: string;
}

export interface AuthSessionRead {
  id: UUID;
  user_id: UUID;
  username: string;
  status: SessionStatus;
  created_at: ISODateTime;
  last_seen_at: ISODateTime;
  expires_at: ISODateTime;
  idle_expires_at: ISODateTime;
  revoked_at: ISODateTime | null;
  revoke_reason: string | null;
  current: boolean;
}

export interface SecuritySummary {
  users_total: number;
  users_active: number;
  users_locked: number;
  sessions_active: number;
  failed_logins_24h: number;
  successful_logins_24h: number;
  audit_events_24h: number;
  pending_approvals: number;
  real_operations_enabled: boolean;
  simulation_only: boolean;
  generated_at: ISODateTime;
}

export interface SecurityEvent {
  id: string;
  occurred_at: ISODateTime;
  category: string;
  action: string;
  actor: string;
  outcome: string;
  request_id: string | null;
  details: JsonObject;
}

export interface Approval {
  id: UUID;
  requester_id: UUID;
  requester_username: string;
  approver_id: UUID | null;
  approver_username: string | null;
  operation: SensitiveOperation;
  resource_type: string;
  resource_id: string | null;
  reason: string;
  status: ApprovalStatus;
  decision: ApprovalDecision | null;
  decision_reason: string | null;
  decided_at: ISODateTime | null;
  expires_at: ISODateTime;
  created_at: ISODateTime;
  updated_at: ISODateTime;
  execution_allowed: boolean;
  blocked_reason: string;
  is_demo: boolean;
}

export interface ApprovalCreate {
  operation: SensitiveOperation;
  resource_type: string;
  resource_id?: string | null;
  reason: string;
  ttl_hours?: number;
}

export interface ApprovalDecisionRequest {
  decision: ApprovalDecision;
  reason: string;
}

export interface NeuboxOperationLimits {
  remote_generation_enabled: boolean;
  remote_delete_enabled: boolean;
  remote_cron_enabled: boolean;
  restore_execution_enabled: boolean;
  decryption_enabled: boolean;
  database_execution_enabled: boolean;
  read_only_repository: boolean;
}

export interface NeuboxGapRead {
  site_id: string;
  source_id: string;
  agent_id: string;
  max_verified_sequence: number;
  missing_sequences: number[];
}

export interface NeuboxAccountRead {
  id: string;
  site_id: string;
  source_id: string;
  agent_id: string;
  signing_key_ids: string[];
}

export interface NeuboxArtifactRead {
  name: string;
  ciphertext_size_bytes: number;
  ciphertext_sha256: string;
  plaintext_size_bytes: number;
  received_bytes: number;
  state: string;
}

export interface NeuboxEventRead {
  id: UUID;
  actor: string;
  action: string;
  entity_type: string;
  entity_id: string;
  outcome: AuditOutcome;
  details: JsonObject;
  created_at: ISODateTime;
}

export interface NeuboxPackageRead {
  backup_id: string;
  account_id: string;
  site_id: string;
  source_id: string;
  agent_id: string;
  sequence_number: number;
  backup_type: JobType;
  state: string;
  manifest_sha256: string;
  signature_sha256: string;
  manifest_size_bytes: number;
  package_bytes: number;
  content_bytes: number;
  received_at: ISODateTime | null;
  verified_at: ISODateTime | null;
  artifacts: NeuboxArtifactRead[];
  package_reference: string | null;
  ack_reference: string | null;
  error_code: string | null;
  receipt_id: string | null;
  registered: boolean;
  artifact_id: UUID | null;
  verification_status: VerificationStatus | null;
  catalog_status: CatalogStatus | null;
  recovery_status: RecoveryStatus | null;
  job_status: JobStatus | null;
  execution_mode: ExecutionMode | null;
  restore_request_id: UUID | null;
  restore_status: RestoreStatus | null;
  restore_failure_code: string | null;
  ready_for_restore_preparation: boolean;
}

export interface NeuboxOverviewRead {
  configured: boolean;
  status: string;
  execution_mode: ExecutionMode;
  simulated: boolean;
  runtime_mode: string;
  repository_initialized: boolean;
  volume_bound: boolean;
  volume_id: string | null;
  journal_available: boolean;
  gaps: NeuboxGapRead[];
  accounts: NeuboxAccountRead[];
  package_count: number;
  verified_package_count: number;
  pending_package_count: number;
  failed_package_count: number;
  registered_artifact_count: number;
  repository_package_bytes: number;
  sandbox_artifact_bytes: number;
  last_verified_at: ISODateTime | null;
  last_sync_at: ISODateTime | null;
  restore_request_count: number;
  blocked_restore_request_count: number;
  schedules: BackupSchedule[];
  recent_events: NeuboxEventRead[];
  limits: NeuboxOperationLimits;
  notes: string[];
  error_code: string | null;
}

export interface NeuboxBackupListRead {
  configured: boolean;
  status: string;
  execution_mode: ExecutionMode;
  simulated: boolean;
  items: NeuboxPackageRead[];
  total: number;
  gaps: NeuboxGapRead[];
  limits: NeuboxOperationLimits;
  notes: string[];
  error_code: string | null;
}

export interface NeuboxSyncIssueRead {
  backup_id: string;
  error_code: string;
}

export interface NeuboxSyncRead {
  status: string;
  execution_mode: ExecutionMode;
  simulated: boolean;
  remote_operations_enabled: boolean;
  generated_at: ISODateTime;
  total_jobs: number;
  registered_count: number;
  reused_count: number;
  failed_count: number;
  skipped_count: number;
  packages: NeuboxPackageRead[];
  issues: NeuboxSyncIssueRead[];
  gaps: NeuboxGapRead[];
  limits: NeuboxOperationLimits;
}

export interface NeuboxVerifyRead {
  backup_id: string;
  status: string;
  verified: boolean;
  execution_mode: ExecutionMode;
  simulated: boolean;
  error_code: string | null;
  artifact_id: UUID | null;
  artifact_updated: boolean;
  receipt_id: string | null;
  manifest_sha256: string | null;
  signature_sha256: string | null;
  manifest_size_bytes: number | null;
  package_bytes: number | null;
  artifacts: NeuboxArtifactRead[];
  verified_at: ISODateTime | null;
}

export interface NeuboxRestorePreparationRead {
  backup_id: string;
  restore_request_id: UUID;
  artifact_id: UUID;
  backup_type: JobType;
  status: RestoreStatus;
  verification_result: RestoreVerification;
  execution_mode: ExecutionMode;
  provenance: string;
  failure_code: string | null;
  result: string | null;
  authorized_destination: string;
  created: boolean;
  reused: boolean;
  restore_execution_enabled: boolean;
  database_execution_enabled: boolean;
  decryption_enabled: boolean;
  limitations: string[];
}

export interface NeuboxScheduleCreate {
  system_id?: UUID | null;
  name?: string;
  kind?: ScheduleKind;
  timezone?: string;
  local_time?: string | null;
  weekday?: number | null;
  day_of_month?: number | null;
  interval_minutes?: number | null;
  task_type?: 'DOWNLOAD_BACKUP' | 'VERIFY_BACKUP';
  priority?: number;
  enabled?: boolean;
  max_attempts?: number;
  retry_backoff_seconds?: number;
  catch_up_grace_minutes?: number;
}
