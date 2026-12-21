import { ApiError, type ApiFilters, type BackupSentinelApi } from '@/api/client';
import { isRestoreSimulationEligible, isRestoreTerminal } from '@/lib/restore';
import { APP_VERSION } from '@/lib/version';
import {
  mockAccounts,
  mockAgents,
  mockAlerts,
  mockArtifacts,
  mockAudit,
  mockCopies,
  mockHealthSnapshots,
  mockJobs,
  mockNeuboxAccounts,
  mockNeuboxEvents,
  mockNeuboxPackages,
  mockNotifications,
  mockOccurrences,
  mockPolicies,
  mockQueueJobs,
  mockRestorations,
  mockSchedules,
  mockStorage,
  mockSystems,
} from '@/api/mock/data';
import type {
  Alert,
  Approval,
  ApprovalCreate,
  ApprovalDecisionRequest,
  AuditEvent,
  AuthSessionRead,
  AutomationRunResult,
  AutomationSummary,
  BackupArtifact,
  BackupJob,
  BackupPolicy,
  BackupSchedule,
  BackupScheduleCreate,
  BackupSchedulePatch,
  ComponentHealth,
  ComponentHealthSnapshot,
  ComponentKind,
  CsrfResponse,
  CurrentUserResponse,
  DashboardSummary,
  HealthResponse,
  HostingAccount,
  LoginRequest,
  LoginResponse,
  ManagedSystem,
  MonitoringCheckResult,
  MonitoringComponentsResponse,
  MonitoringSummary,
  NeuboxBackupListRead,
  NeuboxEventRead,
  NeuboxOperationLimits,
  NeuboxOverviewRead,
  NeuboxPackageRead,
  NeuboxRestorePreparationRead,
  NeuboxScheduleCreate,
  NeuboxSyncRead,
  NeuboxVerifyRead,
  Page,
  PageParams,
  PasswordResetRequest,
  Permission,
  ReconciliationIssue,
  ReconciliationReport,
  RestoreRequest,
  RetentionCandidate,
  Role,
  RPOReport,
  RPOStatus,
  RPOSystem,
  ScheduleKind,
  SchedulePreviewRequest,
  SchedulePreviewResponse,
  SecurityEvent,
  SecuritySummary,
  SecurityUser,
  StorageCapacity,
  StorageHealth,
  StorageLocation,
  StorageSummary,
  UsageBySystemResponse,
  UserCreate,
  UserPatch,
  UserStatus,
} from '@/types/api';

const DAY = 24 * 60 * 60 * 1000;
const SHA = '0123456789abcdef';

function nowIso(): string {
  return new Date().toISOString();
}

function newId(): string {
  return crypto.randomUUID();
}

function clone<T>(value: T): T {
  return structuredClone(value);
}

function notFound(entity: string, id: string): never {
  throw new ApiError(404, `${entity}_not_found`, `${entity} no encontrado en los datos demo (${id}).`);
}

function searchable(value: unknown): string {
  try {
    return JSON.stringify(value).toLowerCase();
  } catch {
    return '';
  }
}

function paginate<T>(items: T[], filters: PageParams = {}): Page<T> {
  const page = Math.max(1, filters.page ?? 1);
  const pageSize = Math.min(100, Math.max(1, filters.page_size ?? 25));
  const search = (filters.search ?? '').trim().toLowerCase();
  const searched = search ? items.filter((item) => searchable(item).includes(search)) : items;
  const sort = filters.sort;
  const direction = filters.order === 'asc' ? 1 : -1;
  const sorted = sort
    ? [...searched].sort((a, b) => {
        const left = (a as Record<string, unknown>)[sort];
        const right = (b as Record<string, unknown>)[sort];
        if (left === right) return 0;
        if (left === undefined || left === null) return 1;
        if (right === undefined || right === null) return -1;
        return String(left).localeCompare(String(right), 'es', { numeric: true }) * direction;
      })
    : [...searched];
  const total = sorted.length;
  const start = (page - 1) * pageSize;
  return {
    items: clone(sorted.slice(start, start + pageSize)),
    total,
    page,
    page_size: pageSize,
    pages: Math.ceil(total / pageSize),
  };
}

function daysSince(value: string): number {
  return Math.max(0, Math.floor((Date.now() - new Date(value).getTime()) / DAY));
}

function audit(action: string, entityType: string, entityId: string, outcome: AuditEvent['outcome'] = 'SUCCESS', details: Record<string, unknown> = {}): void {
  mockAudit.unshift({
    id: newId(),
    occurred_at: nowIso(),
    actor: 'admin@localhost.invalid',
    action,
    entity_type: entityType,
    entity_id: entityId,
    outcome,
    details: { ...details, simulated: true },
    request_id: `mock-${newId().slice(0, 8)}`,
    is_demo: true,
  });
}

function storageUsage(location: StorageLocation): number {
  const total = location.total_bytes ?? location.configured_capacity_bytes ?? 0;
  const used = location.used_bytes ?? 0;
  if (total <= 0) return 0;
  return Math.round((used / total) * 1000) / 10;
}

function capacityLevel(location: StorageLocation): string {
  const usage = storageUsage(location);
  if (usage >= location.block_percent) return 'critical';
  if (usage >= location.critical_percent) return 'critical';
  if (usage >= location.warning_percent) return 'warning';
  return 'normal';
}

function retentionCandidates(): RetentionCandidate[] {
  return mockArtifacts
    .filter((artifact) => {
      const policy = mockPolicies.find((item) => item.id === artifact.retention_policy_id);
      const retentionDays = policy?.retention_days ?? 30;
      return daysSince(artifact.created_at) > retentionDays && !artifact.is_pinned;
    })
    .map((artifact) => ({
      artifact_id: artifact.id,
      system_id: artifact.system_id,
      policy_id: artifact.retention_policy_id,
      created_at: artifact.created_at,
      age_days: daysSince(artifact.created_at),
      size_bytes: artifact.size_bytes,
      reason: 'Excede la ventana de retención de la política demo.',
      protected: false,
      protected_reasons: [],
      reclaimable: true,
    }));
}

function dashboard(): DashboardSummary {
  const systemsWithoutRecent = mockSystems
    .filter((system) => system.status === 'ACTIVE')
    .filter((system) => {
      const latest = mockArtifacts
        .filter((artifact) => artifact.system_id === system.id && artifact.verification_status === 'VERIFIED')
        .sort((a, b) => b.created_at.localeCompare(a.created_at))[0];
      return !latest || daysSince(latest.created_at) > 7;
    })
    .map((system) => {
      const latest = mockArtifacts
        .filter((artifact) => artifact.system_id === system.id && artifact.verification_status === 'VERIFIED')
        .sort((a, b) => b.created_at.localeCompare(a.created_at))[0];
      return { id: system.id, name: system.name, last_verified_backup_at: latest?.created_at ?? null };
    });

  const recentExecutions = [...mockJobs]
    .sort((a, b) => b.requested_at.localeCompare(a.requested_at))
    .slice(0, 6)
    .map((job) => ({
      id: job.id,
      system_id: job.system_id,
      system_name: mockSystems.find((system) => system.id === job.system_id)?.name ?? 'Sistema desconocido',
      job_type: job.job_type,
      status: job.status,
      requested_at: job.requested_at,
      finished_at: job.finished_at,
      execution_mode: job.execution_mode,
      is_demo: true,
    }));

  const trendDays = Array.from({ length: 7 }, (_, index) => {
    const date = new Date(Date.now() - (6 - index) * DAY);
    return date.toISOString().slice(0, 10);
  });
  const trends = trendDays.map((day) => ({
    day,
    completed_jobs: mockJobs.filter(
      (job) => job.status === 'COMPLETED' && job.finished_at?.slice(0, 10) === day,
    ).length,
    artifacts_created: mockArtifacts.filter((artifact) => artifact.created_at.slice(0, 10) === day).length,
  }));

  const totalCapacity = mockStorage.reduce(
    (sum, location) => sum + (location.total_bytes ?? location.configured_capacity_bytes ?? 0),
    0,
  );
  const available = mockStorage.reduce((sum, location) => sum + (location.available_bytes ?? 0), 0);
  const used = mockStorage.reduce((sum, location) => sum + (location.used_bytes ?? 0), 0);
  const verified = mockArtifacts.filter((artifact) => artifact.verification_status === 'VERIFIED');

  return {
    generated_at: nowIso(),
    mode: 'MOCK',
    simulated: true,
    systems_total: mockSystems.length,
    systems_active: mockSystems.filter((system) => system.status === 'ACTIVE').length,
    systems_without_recent_backup_count: systemsWithoutRecent.length,
    systems_without_recent_backup: systemsWithoutRecent,
    pending_jobs: mockJobs.filter((job) => ['REQUESTED', 'QUEUED', 'RUNNING', 'ENCRYPTING', 'TRANSFERRING', 'VERIFYING'].includes(job.status)).length,
    failed_jobs: mockJobs.filter((job) => job.status === 'FAILED').length,
    verified_backups: verified.length,
    pending_verification: mockArtifacts.filter((artifact) => artifact.verification_status === 'PENDING').length,
    open_alerts: mockAlerts.filter((alert) => alert.status !== 'RESOLVED').length,
    storage: {
      used_bytes: used,
      verified_bytes: verified.reduce((sum, artifact) => sum + artifact.size_bytes, 0),
      configured_capacity_bytes: totalCapacity || null,
      available_bytes: available || null,
      capacity_verified: false,
      simulated: true,
      note: 'Capacidad configurada de demostración; no medida en un disco real.',
    },
    recent_executions: recentExecutions,
    activity: [...mockAudit]
      .sort((a, b) => b.occurred_at.localeCompare(a.occurred_at))
      .slice(0, 6)
      .map((event) => ({
        id: event.id,
        occurred_at: event.occurred_at,
        actor: event.actor,
        action: event.action,
        entity_type: event.entity_type,
        entity_id: event.entity_id,
        outcome: event.outcome,
        is_demo: event.is_demo,
      })),
    trends,
    platform_status: mockAlerts.some((alert) => alert.status === 'OPEN' && ['HIGH', 'CRITICAL'].includes(alert.severity))
      ? 'requires_attention'
      : 'operational',
    demo_records: {
      hosting_accounts: mockAccounts.length,
      systems: mockSystems.length,
      agents: mockAgents.length,
      policies: mockPolicies.length,
      backups: mockArtifacts.length,
      jobs: mockJobs.length,
      storage_locations: mockStorage.length,
      alerts: mockAlerts.length,
      restorations: mockRestorations.length,
      audit_events: mockAudit.length,
    },
    real_records: {},
    notes: [
      'Datos MOCK deterministas en memoria; los cambios se pierden al recargar.',
      'No representa conexiones, credenciales, discos ni restauraciones reales.',
    ],
  };
}

function storageSummary(): StorageSummary {
  const capacityTotal = mockStorage.reduce(
    (sum, location) => sum + (location.total_bytes ?? location.configured_capacity_bytes ?? 0),
    0,
  );
  const available = mockStorage.reduce((sum, location) => sum + (location.available_bytes ?? 0), 0);
  const used = mockStorage.reduce((sum, location) => sum + (location.used_bytes ?? 0), 0);
  const backupBytes = mockStorage.reduce((sum, location) => sum + location.backup_bytes, 0);
  const reserved = mockStorage.reduce((sum, location) => sum + location.reserved_bytes, 0);
  const storageAlerts = mockAlerts.filter((alert) => alert.storage_location_id !== null && alert.status !== 'RESOLVED');
  return {
    generated_at: nowIso(),
    mode: 'MOCK',
    simulated: true,
    locations_total: mockStorage.length,
    locations_available: mockStorage.filter((location) => ['AVAILABLE', 'LOW_SPACE'].includes(location.status)).length,
    capacity_total_bytes: capacityTotal,
    available_bytes: available,
    used_bytes: used,
    backup_bytes: backupBytes,
    reserved_bytes: reserved,
    usage_percent: capacityTotal > 0 ? Math.round((used / capacityTotal) * 1000) / 10 : 0,
    capacity_verified: mockStorage.every((location) => location.capacity_verified),
    backups_total: mockArtifacts.length,
    copies_total: mockCopies.length,
    verified_copies: mockCopies.filter((copy) => copy.status === 'VERIFIED').length,
    pending_verification: mockArtifacts.filter((artifact) => artifact.verification_status === 'PENDING').length,
    corrupt_backups: mockArtifacts.filter((artifact) => artifact.catalog_status === 'INVALID').length,
    disconnected_locations: mockStorage.filter((location) => ['OFFLINE', 'UNAVAILABLE'].includes(location.status)).length,
    open_alerts: storageAlerts.length,
    retention_candidates: retentionCandidates().length,
    reclaimable_bytes: retentionCandidates().reduce((sum, candidate) => sum + candidate.size_bytes, 0),
    locations: mockStorage.map((location) => ({
      id: location.id,
      name: location.name,
      status: location.status,
      total_bytes: location.total_bytes,
      available_bytes: location.available_bytes,
      used_bytes: location.used_bytes,
      backup_bytes: location.backup_bytes,
      usage_percent: storageUsage(location),
      capacity_verified: location.capacity_verified,
      is_primary: location.is_primary,
      simulated: true,
    })),
    notes: [
      'Capacidad configurada y salud simulada; no se consultó un sistema de archivos real.',
      'La retención es una vista previa no destructiva.',
    ],
  };
}

function usageBySystem(): UsageBySystemResponse {
  const items = mockSystems.map((system) => {
    const artifacts = mockArtifacts.filter((artifact) => artifact.system_id === system.id);
    const artifactIds = new Set(artifacts.map((artifact) => artifact.id));
    const copies = mockCopies.filter((copy) => artifactIds.has(copy.artifact_id));
    const lastBackup = [...artifacts].sort((a, b) => b.created_at.localeCompare(a.created_at))[0];
    return {
      system_id: system.id,
      system_name: system.name,
      backups_count: artifacts.length,
      verified_backups: artifacts.filter((artifact) => artifact.verification_status === 'VERIFIED').length,
      primary_bytes: artifacts.reduce((sum, artifact) => sum + artifact.size_bytes, 0),
      copy_bytes: copies.reduce((sum, copy) => sum + copy.size_bytes, 0),
      total_bytes: artifacts.reduce((sum, artifact) => sum + artifact.size_bytes, 0) + copies.reduce((sum, copy) => sum + copy.size_bytes, 0),
      last_backup_at: lastBackup?.created_at ?? null,
      simulated: true,
    };
  });
  return {
    generated_at: nowIso(),
    mode: 'MOCK',
    simulated: true,
    items,
    total_bytes: items.reduce((sum, item) => sum + item.total_bytes, 0),
  };
}

function capacity(location: StorageLocation): StorageCapacity {
  const total = location.total_bytes ?? location.configured_capacity_bytes;
  const available = location.available_bytes;
  const used = location.used_bytes;
  return {
    storage_location_id: location.id,
    total_bytes: total,
    available_bytes: available,
    used_bytes: used,
    backup_bytes: location.backup_bytes,
    reserved_bytes: location.reserved_bytes,
    minimum_free_bytes: location.minimum_free_bytes,
    usage_percent: storageUsage(location),
    warning_percent: location.warning_percent,
    critical_percent: location.critical_percent,
    block_percent: location.block_percent,
    level: capacityLevel(location),
    status: location.status,
    writes_allowed: !location.read_only && ['AVAILABLE', 'LOW_SPACE'].includes(location.status),
    capacity_verified: location.capacity_verified,
    source: location.capacity_verified ? 'MEASURED' : 'CONFIGURED',
    simulated: true,
    observed_at: nowIso(),
    note: 'Capacidad de demostración; no proviene de un disco físico.',
  };
}

function health(location: StorageLocation, scenario?: string): StorageHealth {
  let status = location.status;
  let connected = !['OFFLINE', 'UNAVAILABLE'].includes(status);
  let mounted = connected;
  let readOnly = location.read_only;
  let writesAllowed = connected && !readOnly && status !== 'FULL';
  const reasons: string[] = [];
  const notes = ['Escenario de salud simulado para la consola administrativa.'];
  if (scenario === 'disconnected') {
    status = 'OFFLINE';
    connected = false;
    mounted = false;
    writesAllowed = false;
    reasons.push('La ubicación simulada está desconectada.');
  } else if (scenario === 'read_only') {
    status = 'READ_ONLY';
    readOnly = true;
    writesAllowed = false;
    reasons.push('La ubicación simulada está montada en solo lectura.');
  } else if (scenario === 'full') {
    status = 'FULL';
    writesAllowed = false;
    reasons.push('La ubicación simulada no tiene espacio disponible.');
  } else if (scenario === 'wrong_device') {
    status = 'ERROR';
    reasons.push('La identidad del dispositivo simulado no coincide.');
  } else if (scenario === 'mountpoint_without_device') {
    status = 'UNVERIFIED';
    mounted = false;
    writesAllowed = false;
    reasons.push('Punto de montaje simulado sin dispositivo verificado.');
  } else if (status === 'LOW_SPACE') {
    reasons.push('Espacio libre por debajo del umbral configurado.');
  }
  return {
    storage_location_id: location.id,
    name: location.name,
    status,
    level: capacityLevel({ ...location, status }),
    total_bytes: location.total_bytes,
    available_bytes: scenario === 'full' ? 0 : location.available_bytes,
    used_bytes: location.used_bytes,
    backup_bytes: location.backup_bytes,
    reserved_bytes: location.reserved_bytes,
    minimum_free_bytes: location.minimum_free_bytes,
    usage_percent: scenario === 'full' ? 100 : storageUsage(location),
    connected,
    mounted,
    read_only: readOnly,
    device_identity: location.device_identity,
    device_identity_verified: location.device_identity_verified && scenario !== 'wrong_device',
    writes_allowed: writesAllowed,
    capacity_verified: location.capacity_verified,
    simulated: true,
    scenario: scenario ?? null,
    checked_at: nowIso(),
    reasons,
    notes,
  };
}

function reconcile(payload: { storage_location_id?: string | null; include_orphans?: boolean; max_files?: number }): ReconciliationReport {
  const location = payload.storage_location_id
    ? mockStorage.find((item) => item.id === payload.storage_location_id)
    : undefined;
  if (payload.storage_location_id && !location) notFound('storage_location', payload.storage_location_id);
  const artifacts = mockArtifacts
    .filter((artifact) => !location || artifact.storage_location_id === location.id)
    .slice(0, payload.max_files ?? 1000);
  const issues: ReconciliationIssue[] = [];
  for (const artifact of artifacts) {
    if (!artifact.manifest_valid) {
      issues.push({
        type: 'manifest_invalid',
        severity: 'high',
        storage_location_id: artifact.storage_location_id,
        artifact_id: artifact.id,
        reference: artifact.storage_reference,
        message: 'El manifiesto demo no es válido.',
        expected: 'manifest_valid',
        actual: 'invalid',
        simulated: true,
      });
    }
    if (artifact.verification_status === 'FAILED') {
      issues.push({
        type: 'checksum_mismatch',
        severity: 'high',
        storage_location_id: artifact.storage_location_id,
        artifact_id: artifact.id,
        reference: artifact.storage_reference,
        message: 'El checksum demo no coincide con el catálogo.',
        expected: artifact.sha256,
        actual: 'checksum-demo-distinto',
        simulated: true,
      });
    }
  }
  const orphanFiles = payload.include_orphans === false ? 0 : 1;
  if (orphanFiles > 0) {
    issues.push({
      type: 'orphan_file',
      severity: 'medium',
      storage_location_id: location?.id ?? mockStorage[0]!.id,
      artifact_id: null,
      reference: 'orphan/demo-file.tmp',
      message: 'Archivo demo sin entrada en el catálogo.',
      expected: 'catalogado',
      actual: 'sin catálogo',
      simulated: true,
    });
  }
  const byType = issues.reduce<Record<string, number>>((accumulator, issue) => {
    accumulator[issue.type] = (accumulator[issue.type] ?? 0) + 1;
    return accumulator;
  }, {});
  return {
    id: newId(),
    created_at: nowIso(),
    storage_location_id: location?.id ?? null,
    status: issues.length > 0 ? 'PARTIAL' : 'COMPLETED',
    summary: {
      locations_checked: location ? 1 : mockStorage.length,
      artifacts_checked: artifacts.length,
      copies_checked: mockCopies.filter((copy) => artifacts.some((artifact) => artifact.id === copy.artifact_id)).length,
      orphan_files: orphanFiles,
      issues: issues.length,
      by_type: byType,
    },
    issues,
    simulated: true,
  };
}

const COMPONENT_ORDER: ComponentKind[] = [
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
];

const HEALTH_ORDER: ComponentHealth[] = ['HEALTHY', 'DISABLED', 'SIMULATED', 'UNKNOWN', 'DEGRADED', 'UNAVAILABLE'];
const RPO_ORDER: RPOStatus[] = ['HEALTHY', 'AT_RISK', 'UNKNOWN', 'NO_BACKUP', 'BREACHED'];

function timeParts(value: string | null | undefined): [number, number] {
  if (!value) return [0, 0];
  const [hours, minutes] = value.split(':').map(Number);
  return [hours ?? 0, minutes ?? 0];
}

function nextScheduleRun(schedule: { kind: ScheduleKind; local_time?: string | null; weekday?: number | null; day_of_month?: number | null; interval_minutes?: number | null }, from = new Date()): string | null {
  if (schedule.kind === 'MANUAL') return null;
  if (schedule.kind === 'INTERVAL') {
    return new Date(from.getTime() + Math.max(1, schedule.interval_minutes ?? 60) * 60_000).toISOString();
  }
  const [hours, minutes] = timeParts(schedule.local_time);
  const cursor = new Date(from.getTime());
  const candidate = new Date(Date.UTC(cursor.getUTCFullYear(), cursor.getUTCMonth(), cursor.getUTCDate(), hours, minutes));
  if (schedule.kind === 'DAILY') {
    if (candidate <= from) candidate.setUTCDate(candidate.getUTCDate() + 1);
    return candidate.toISOString();
  }
  if (schedule.kind === 'WEEKLY') {
    const target = ((schedule.weekday ?? 0) + 1) % 7;
    let delta = (target - candidate.getUTCDay() + 7) % 7;
    if (delta === 0 && candidate <= from) delta = 7;
    candidate.setUTCDate(candidate.getUTCDate() + delta);
    return candidate.toISOString();
  }
  const day = Math.min(schedule.day_of_month ?? 1, new Date(Date.UTC(cursor.getUTCFullYear(), cursor.getUTCMonth() + 1, 0)).getUTCDate());
  candidate.setUTCDate(day);
  if (candidate <= from) {
    const nextMonth = new Date(Date.UTC(cursor.getUTCFullYear(), cursor.getUTCMonth() + 1, 1, hours, minutes));
    const lastDay = new Date(Date.UTC(nextMonth.getUTCFullYear(), nextMonth.getUTCMonth() + 1, 0)).getUTCDate();
    nextMonth.setUTCDate(Math.min(schedule.day_of_month ?? 1, lastDay));
    return nextMonth.toISOString();
  }
  return candidate.toISOString();
}

function previewRuns(payload: SchedulePreviewRequest): SchedulePreviewResponse {
  const count = Math.min(25, Math.max(1, payload.count ?? 8));
  const runs: string[] = [];
  let cursor = new Date();
  for (let index = 0; index < count; index += 1) {
    const next = nextScheduleRun(payload, cursor);
    if (!next) break;
    runs.push(next);
    cursor = new Date(new Date(next).getTime() + 1_000);
  }
  return {
    timezone: payload.timezone ?? 'UTC',
    generated_at: nowIso(),
    runs,
    simulated: true,
    notes: [
      'Previsualización demo calculada en UTC; el backend LOCAL aplica la zona IANA y las reglas DST.',
      'Ningún schedule ni operación de respaldo se ejecutó realmente.',
    ],
  };
}

function healthItems(): ComponentHealthSnapshot[] {
  return COMPONENT_ORDER.map((component) => {
    const snapshot = mockHealthSnapshots.find((item) => item.component === component);
    return snapshot
      ? clone(snapshot)
      : {
          id: null,
          component,
          status: 'UNKNOWN',
          source: 'NOT_CHECKED',
          reason: 'Componente sin comprobación persistida.',
          latency_ms: null,
          simulated: true,
          checked_at: null,
          details: {},
        };
  });
}

function worstHealth(items: ComponentHealthSnapshot[]): ComponentHealth {
  let worst = 0;
  for (const item of items) worst = Math.max(worst, HEALTH_ORDER.indexOf(item.status));
  return HEALTH_ORDER[worst] ?? 'UNKNOWN';
}

function buildRpo(): RPOReport {
  const now = Date.now();
  const items: RPOSystem[] = mockSystems
    .filter((system) => system.status === 'ACTIVE')
    .map((system) => {
      const artifacts = mockArtifacts
        .filter((artifact) => artifact.system_id === system.id)
        .sort((left, right) => new Date(right.created_at).getTime() - new Date(left.created_at).getTime());
      const latest = artifacts[0];
      const recoverable = artifacts.find(
        (artifact) =>
          artifact.encryption_status === 'ENCRYPTED' &&
          artifact.authenticity_status === 'VERIFIED' &&
          artifact.verification_status === 'VERIFIED',
      );
      const referenceTime = recoverable?.last_verified_at ?? recoverable?.created_at ?? latest?.created_at ?? null;
      const ageHours = referenceTime
        ? Math.max(0, Math.round(((now - new Date(referenceTime).getTime()) / 3_600_000) * 10) / 10)
        : null;
      let status: RPOStatus = 'UNKNOWN';
      let reason = 'No hay artefactos recuperables verificados.';
      if (!latest) {
        status = 'NO_BACKUP';
        reason = 'No se ha recibido ningún artefacto para este sistema.';
      } else if (referenceTime && ageHours !== null) {
        if (ageHours >= 24) {
          status = 'BREACHED';
          reason = `El artefacto recuperable más reciente tiene ${ageHours} h.`;
        } else if (ageHours >= 18) {
          status = 'AT_RISK';
          reason = `El artefacto recuperable más reciente tiene ${ageHours} h y supera el 75 % del umbral.`;
        } else {
          status = 'HEALTHY';
          reason = `El artefacto recuperable más reciente tiene ${ageHours} h.`;
        }
      }
      return {
        system_id: system.id,
        system_name: system.name,
        criticality: system.criticality,
        last_received_at: latest?.created_at ?? null,
        last_verified_at: recoverable?.last_verified_at ?? null,
        age_hours: ageHours,
        status,
        simulated: true,
        reason,
      };
    });
  let overall: RPOStatus = 'HEALTHY';
  for (const item of items) {
    if (RPO_ORDER.indexOf(item.status) > RPO_ORDER.indexOf(overall)) overall = item.status;
  }
  return {
    generated_at: nowIso(),
    mode: 'SIMULATED',
    simulated: true,
    threshold_hours: 24,
    overall_status: overall,
    systems_total: items.length,
    healthy: items.filter((item) => item.status === 'HEALTHY').length,
    at_risk: items.filter((item) => item.status === 'AT_RISK').length,
    breached: items.filter((item) => item.status === 'BREACHED').length,
    no_backup: items.filter((item) => item.status === 'NO_BACKUP').length,
    unknown: items.filter((item) => item.status === 'UNKNOWN').length,
    items,
    notes: ['RPO demo calculado desde el catálogo persistido; no se ejecutaron motores de respaldo.'],
  };
}

function monitoringCounts(items: ComponentHealthSnapshot[]): Record<string, number> {
  const counts: Record<string, number> = { HEALTHY: 0, SIMULATED: 0, UNKNOWN: 0, DEGRADED: 0, UNAVAILABLE: 0, DISABLED: 0 };
  for (const item of items) counts[item.status] = (counts[item.status] ?? 0) + 1;
  return counts;
}

function buildSummary(): MonitoringSummary {
  const components = healthItems();
  const rpo = buildRpo();
  const queue = mockQueueJobs;
  const overall = worstHealth(components);
  return {
    generated_at: nowIso(),
    mode: 'SIMULATED',
    simulated: true,
    component_counts: monitoringCounts(components),
    overall_component_status: overall,
    components,
    rpo,
    metrics: {
      systems_total: mockSystems.length,
      systems_active: mockSystems.filter((system) => system.status === 'ACTIVE').length,
      jobs_total: mockJobs.length,
      jobs_completed: mockJobs.filter((job) => job.status === 'COMPLETED').length,
      jobs_failed: mockJobs.filter((job) => job.status === 'FAILED').length,
      jobs_pending: mockJobs.filter((job) => ['PENDING', 'RUNNING'].includes(job.status)).length,
      artifacts_total: mockArtifacts.length,
      artifacts_verified: mockArtifacts.filter((artifact) => artifact.verification_status === 'VERIFIED').length,
      alerts_open: mockAlerts.filter((alert) => alert.status === 'OPEN').length,
      notifications_unread: mockNotifications.filter((notification) => notification.status === 'UNREAD').length,
      queue_total: queue.length,
      schedules_enabled: mockSchedules.filter((schedule) => schedule.enabled).length,
      simulated: true,
    },
    notes: ['Monitorización demo: API y base local pueden comprobarse; el resto es simulado o desconocido.'],
  };
}

function ensureAlert(category: string, title: string, message: string, systemId: string | null, severity: Alert['severity']): boolean {
  const existing = mockAlerts.some(
    (alert) => alert.category === category && alert.title === title && alert.system_id === systemId && alert.status !== 'RESOLVED',
  );
  if (existing) return false;
  const timestamp = nowIso();
  const alert: Alert = {
    id: newId(),
    system_id: systemId,
    storage_location_id: null,
    severity,
    status: 'OPEN',
    category,
    title,
    message,
    resolved_at: null,
    created_at: timestamp,
    updated_at: timestamp,
    is_demo: true,
  };
  mockAlerts.unshift(alert);
  mockNotifications.unshift({
    id: newId(),
    alert_id: alert.id,
    severity,
    status: 'UNREAD',
    title,
    message,
    channel: 'IN_APP',
    delivery_status: 'STORED_LOCAL',
    read_at: null,
    created_at: timestamp,
    updated_at: timestamp,
    is_demo: true,
  });
  return true;
}

const MOCK_PERMISSION_CODES: Array<[string, string]> = [
  ['dashboard.read', 'Read the operational dashboard.'],
  ['hosting.read', 'Read hosting accounts.'],
  ['hosting.write', 'Create and update hosting accounts.'],
  ['systems.read', 'Read managed systems.'],
  ['systems.write', 'Create and update managed systems.'],
  ['agents.read', 'Read backup agents.'],
  ['backups.read', 'Read backup artifacts and copies.'],
  ['jobs.read', 'Read backup jobs.'],
  ['jobs.write', 'Create backup jobs.'],
  ['jobs.simulate', 'Run deterministic job simulations.'],
  ['storage.read', 'Read storage locations and summaries.'],
  ['restorations.read', 'Read restoration requests.'],
  ['restorations.write', 'Create restoration requests.'],
  ['alerts.read', 'Read alerts.'],
  ['audit.read', 'Read the append-only audit trail.'],
  ['automation.read', 'Read schedules and automation state.'],
  ['automation.run', 'Run an explicit automation tick.'],
  ['neubox.read', 'Read the NEUBOX pilot repository overview, packages and events.'],
  ['neubox.sync', 'Synchronize verified NEUBOX pilot packages into the catalog.'],
  ['neubox.verify', 'Verify NEUBOX pilot packages locally in read-only mode.'],
  ['neubox.restore_prepare', 'Prepare a blocked controlled NEUBOX pilot restoration request.'],
  ['monitoring.read', 'Read component health and RPO.'],
  ['notifications.read', 'Read in-application notifications.'],
  ['notifications.write', 'Mark notifications as read.'],
  ['users.read', 'Read administrative users.'],
  ['users.write', 'Create and update users and role assignments.'],
  ['users.reset_password', 'Reset another user password.'],
  ['sessions.read', 'Read all administrative sessions.'],
  ['sessions.revoke', 'Revoke administrative sessions.'],
  ['roles.read', 'Read roles and role permissions.'],
  ['permissions.read', 'Read the permission catalog.'],
  ['security.summary.read', 'Read the security center summary.'],
  ['security.events.read', 'Read authentication and security events.'],
  ['approvals.read', 'Read sensitive-operation approvals.'],
  ['approvals.create', 'Request approval for a sensitive operation.'],
  ['approvals.decide', 'Approve or reject a sensitive-operation request.'],
];

const mockPermissions: Permission[] = MOCK_PERMISSION_CODES.map(([code, description]) => ({
  id: code,
  code,
  description,
}));

const mockRoles: Role[] = [
  {
    id: 'role-admin',
    name: 'ADMIN',
    description: 'Control administrativo completo; las operaciones reales siguen bloqueadas.',
    is_system: true,
    permissions: mockPermissions,
  },
  {
    id: 'role-operator',
    name: 'OPERATOR',
    description: 'Operación diaria sin administración de usuarios, auditoría o seguridad.',
    is_system: true,
    permissions: mockPermissions.filter((permission) =>
      !['users.', 'sessions.', 'roles.', 'permissions.', 'security.', 'audit.'].some((prefix) =>
        permission.code.startsWith(prefix),
      ),
    ),
  },
  {
    id: 'role-auditor',
    name: 'AUDITOR',
    description: 'Lectura operativa, auditoría, seguridad y aprobaciones.',
    is_system: true,
    permissions: mockPermissions.filter(
      (permission) =>
        !permission.code.endsWith('.write') &&
        !permission.code.endsWith('.run') &&
        !['neubox.sync', 'neubox.verify', 'neubox.restore_prepare'].includes(permission.code),
    ),
  },
  {
    id: 'role-viewer',
    name: 'VIEWER',
    description: 'Lectura limitada de dashboard, sistemas, respaldos y alertas.',
    is_system: true,
    permissions: mockPermissions.filter((permission) =>
      ['dashboard.read', 'hosting.read', 'systems.read', 'backups.read', 'alerts.read', 'monitoring.read', 'notifications.read', 'neubox.read'].includes(permission.code),
    ),
  },
];

function securityUser(
  id: string,
  name: string,
  username: string,
  roles: string[],
  status: UserStatus = 'ACTIVE',
  mustChangePassword = false,
): SecurityUser {
  const timestamp = nowIso();
  return {
    id,
    name,
    username,
    email: `${username}@localhost.invalid`,
    status,
    roles,
    last_login_at: timestamp,
    password_changed_at: timestamp,
    must_change_password: mustChangePassword,
    security_version: 1,
    created_at: timestamp,
    updated_at: timestamp,
    is_demo: true,
  };
}

const mockUsers: SecurityUser[] = [
  securityUser('mock-user-admin', 'Administrador simulado', 'demo-admin', ['ADMIN']),
  securityUser('mock-user-operator', 'Operador simulado', 'demo-operator', ['OPERATOR']),
  securityUser('mock-user-auditor', 'Auditor simulado', 'demo-auditor', ['AUDITOR']),
  securityUser('mock-user-viewer', 'Consulta simulada', 'demo-viewer', ['VIEWER'], 'ACTIVE'),
];

const mockIdentityUser: SecurityUser = {
  ...mockUsers[0]!,
  is_demo: true,
};

const mockSessions: AuthSessionRead[] = [
  {
    id: 'mock-session-current',
    user_id: mockIdentityUser.id,
    username: mockIdentityUser.username,
    status: 'ACTIVE',
    created_at: nowIso(),
    last_seen_at: nowIso(),
    expires_at: new Date(Date.now() + 12 * 60 * 60 * 1000).toISOString(),
    idle_expires_at: new Date(Date.now() + 30 * 60 * 1000).toISOString(),
    revoked_at: null,
    revoke_reason: null,
    current: true,
  },
  {
    id: 'mock-session-auditor',
    user_id: 'mock-user-auditor',
    username: 'demo-auditor',
    status: 'ACTIVE',
    created_at: new Date(Date.now() - 60 * 60 * 1000).toISOString(),
    last_seen_at: new Date(Date.now() - 5 * 60 * 1000).toISOString(),
    expires_at: new Date(Date.now() + 10 * 60 * 60 * 1000).toISOString(),
    idle_expires_at: new Date(Date.now() + 25 * 60 * 1000).toISOString(),
    revoked_at: null,
    revoke_reason: null,
    current: false,
  },
];

const mockApprovals: Approval[] = [
  {
    id: 'mock-approval-restore',
    requester_id: 'mock-user-operator',
    requester_username: 'demo-operator',
    approver_id: null,
    approver_username: null,
    operation: 'RESTORE_REAL',
    resource_type: 'restoration',
    resource_id: 'mock-restoration-1',
    reason: 'Solicitud demo para restaurar una copia en un destino aislado.',
    status: 'PENDING',
    decision: null,
    decision_reason: null,
    decided_at: null,
    expires_at: new Date(Date.now() + 24 * 60 * 60 * 1000).toISOString(),
    created_at: new Date(Date.now() - 20 * 60 * 1000).toISOString(),
    updated_at: new Date(Date.now() - 20 * 60 * 1000).toISOString(),
    execution_allowed: false,
    blocked_reason: 'effective_simulation_only',
    is_demo: true,
  },
];

const mockSecurityEvents: SecurityEvent[] = [
  {
    id: 'mock-security-event-login',
    occurred_at: nowIso(),
    category: 'auth',
    action: 'auth.login',
    actor: mockIdentityUser.username,
    outcome: 'SUCCESS',
    request_id: `mock-${newId().slice(0, 8)}`,
    details: { simulated: true, role: 'ADMIN' },
  },
  {
    id: 'mock-security-event-denied',
    occurred_at: new Date(Date.now() - 10 * 60 * 1000).toISOString(),
    category: 'auth',
    action: 'auth.login',
    actor: 'desconocido@localhost.invalid',
    outcome: 'FAILURE',
    request_id: `mock-${newId().slice(0, 8)}`,
    details: { simulated: true, reason: 'invalid_credentials' },
  },
];

function mockCurrentUser(): CurrentUserResponse {
  return {
    user: clone(mockIdentityUser),
    session_id: 'mock-session-current',
    csrf_token: null,
    expires_at: new Date(Date.now() + 12 * 60 * 60 * 1000).toISOString(),
    permissions: MOCK_PERMISSION_CODES.map(([code]) => code),
  };
}

function mockApprovalPayload(approval: Approval): Approval {
  return {
    ...clone(approval),
    execution_allowed: false,
    blocked_reason: 'effective_simulation_only',
  };
}

const NEUBOX_LIMITS: NeuboxOperationLimits = {
  remote_generation_enabled: false,
  remote_delete_enabled: false,
  remote_cron_enabled: false,
  restore_execution_enabled: false,
  decryption_enabled: false,
  database_execution_enabled: false,
  read_only_repository: true,
};

const NEUBOX_NOTES = [
  'Modo piloto NEUBOX: el repositorio se lee en modo solo lectura; no se descargan paquetes ni se eliminan objetos remotos.',
  'La verificación comprueba firma, manifiesto y cifrado sin descifrar el contenido.',
  'La preparación de restauración registra una solicitud bloqueada para procedimiento manual controlado; no ejecuta restauración ni base de datos.',
  'Las programaciones PILOT solo se ejecutan mediante un tick explícito de automatización.',
];

const NEUBOX_RESTORE_LIMITATIONS = [
  'No se ha descifrado ningún artefacto.',
  'No se ha ejecutado ninguna restauración ni base de datos.',
  'La solicitud queda bloqueada para un procedimiento manual controlado fuera de la plataforma.',
];

let mockNeuboxLastSync: string | null = null;

function neuboxEvent(
  action: string,
  entityType: string,
  entityId: string,
  outcome: NeuboxEventRead['outcome'] = 'SUCCESS',
  details: Record<string, unknown> = {},
): NeuboxEventRead {
  const event: NeuboxEventRead = {
    id: newId(),
    actor: mockIdentityUser.username + '@localhost.invalid',
    action,
    entity_type: entityType,
    entity_id: entityId,
    outcome,
    details: { ...details, simulated: true },
    created_at: nowIso(),
  };
  mockNeuboxEvents.unshift(event);
  return event;
}

function neuboxPackage(backupId: string): NeuboxPackageRead {
  const item = mockNeuboxPackages.find((pkg) => pkg.backup_id === backupId);
  if (!item) throw new ApiError(404, 'neubox_backup_not_found', 'El paquete NEUBOX no existe en los datos demo.');
  return item;
}

function neuboxRestoreFailure(pkg: NeuboxPackageRead): string {
  return pkg.backup_type === 'DATABASE'
    ? 'database_restore_requires_controlled_manual_procedure'
    : 'files_restore_requires_isolated_lab_workspace';
}

function neuboxRegisteredCount(): number {
  return mockNeuboxPackages.filter((pkg) => pkg.registered).length;
}

function buildNeuboxOverview(): NeuboxOverviewRead {
  const verified = mockNeuboxPackages.filter((pkg) => pkg.state === 'VERIFIED');
  const pilotRestorations = mockRestorations.filter((request) => request.execution_mode === 'PILOT');
  return {
    configured: true,
    status: 'OK',
    execution_mode: 'PILOT',
    simulated: true,
    runtime_mode: 'mock',
    repository_initialized: true,
    volume_bound: true,
    volume_id: 'mock-neubox-pilot-volume',
    journal_available: true,
    gaps: [],
    accounts: clone(mockNeuboxAccounts),
    package_count: mockNeuboxPackages.length,
    verified_package_count: verified.length,
    pending_package_count: mockNeuboxPackages.filter((pkg) => pkg.state === 'PENDING').length,
    failed_package_count: mockNeuboxPackages.filter((pkg) => pkg.state === 'FAILED').length,
    registered_artifact_count: neuboxRegisteredCount(),
    repository_package_bytes: mockNeuboxPackages.reduce((sum, pkg) => sum + pkg.package_bytes, 0),
    sandbox_artifact_bytes: mockNeuboxPackages.filter((pkg) => pkg.registered).reduce((sum, pkg) => sum + pkg.package_bytes, 0),
    last_verified_at: verified.map((pkg) => pkg.verified_at).filter((value): value is string => Boolean(value)).sort().at(-1) ?? null,
    last_sync_at: mockNeuboxLastSync,
    restore_request_count: pilotRestorations.length,
    blocked_restore_request_count: pilotRestorations.filter((request) => request.status === 'BLOCKED').length,
    schedules: mockSchedules.filter((schedule) => schedule.execution_mode === 'PILOT').map((schedule) => clone(schedule)),
    recent_events: mockNeuboxEvents.slice(0, 10).map((event) => clone(event)),
    limits: { ...NEUBOX_LIMITS },
    notes: [...NEUBOX_NOTES],
    error_code: null,
  };
}

function buildNeuboxList(): NeuboxBackupListRead {
  return {
    configured: true,
    status: 'OK',
    execution_mode: 'PILOT',
    simulated: true,
    items: clone(mockNeuboxPackages),
    total: mockNeuboxPackages.length,
    gaps: [],
    limits: { ...NEUBOX_LIMITS },
    notes: [...NEUBOX_NOTES],
    error_code: null,
  };
}

export const mockApi: BackupSentinelApi = {
  getHealth: async (): Promise<HealthResponse> => ({
    status: 'ok',
    service: 'backup-sentinel-mock',
    version: `${APP_VERSION}-mock`,
    environment: 'mock',
    mode: 'SIMULATED',
    simulated_only: true,
    real_operations_enabled: false,
    database_ok: true,
    database_dialect: 'mock',
    generated_at: nowIso(),
  }),

  getDashboard: async () => dashboard(),

  getCsrf: async (): Promise<CsrfResponse> => ({
    csrf_token: 'mock-csrf-token',
    header_name: 'X-CSRF-Token',
  }),
  login: async (payload: LoginRequest): Promise<LoginResponse> => {
    if (!payload.username.trim() || !payload.password) {
      throw new ApiError(401, 'invalid_credentials', 'Credenciales simuladas no válidas.');
    }
    return {
      ...mockCurrentUser(),
      csrf_token: 'mock-csrf-token',
    };
  },
  getCurrentUser: async () => mockCurrentUser(),
  logout: async () => {},
  changePassword: async () => {
    throw new ApiError(
      422,
      'mock_only',
      'El modo MOCK no cambia contraseñas reales. Activa LOCAL DEMO para probar la autenticación.',
    );
  },

  listUsers: async (filters) => {
    const term = filters.search?.trim().toLowerCase();
    const items = mockUsers.filter(
      (user) =>
        (!filters.status || user.status === filters.status) &&
        (!term || [user.name, user.username, user.email ?? ''].some((value) => value.toLowerCase().includes(term))),
    );
    return paginate(items, filters);
  },
  getUser: async (id) => {
    const user = mockUsers.find((item) => item.id === id);
    if (!user) notFound('user', id);
    return clone(user);
  },
  createUser: async (payload: UserCreate) => {
    if (mockUsers.some((user) => user.username === payload.username.trim().toLowerCase())) {
      throw new ApiError(409, 'duplicate_username', 'Ya existe un usuario con ese identificador.');
    }
    if (payload.password.trim().length < 12) {
      throw new ApiError(422, 'validation_error', 'La contraseña simulada debe tener al menos 12 caracteres.');
    }
    const user = securityUser(
      newId(),
      payload.name.trim(),
      payload.username.trim().toLowerCase(),
      payload.roles,
      'ACTIVE',
      payload.must_change_password ?? true,
    );
    user.email = payload.email?.trim().toLowerCase() || null;
    mockUsers.unshift(user);
    audit('user.create', 'user', user.id, 'SUCCESS', { roles: user.roles });
    return clone(user);
  },
  updateUser: async (id, payload: UserPatch) => {
    const user = mockUsers.find((item) => item.id === id);
    if (!user) notFound('user', id);
    if (payload.name !== undefined) user.name = payload.name.trim();
    if (payload.email !== undefined) user.email = payload.email?.trim().toLowerCase() || null;
    if (payload.status !== undefined) user.status = payload.status;
    if (payload.roles !== undefined) user.roles = payload.roles;
    user.updated_at = nowIso();
    user.security_version += 1;
    audit('user.update', 'user', user.id, 'SUCCESS', { fields: Object.keys(payload) });
    return clone(user);
  },
  resetUserPassword: async (id, payload: PasswordResetRequest) => {
    const user = mockUsers.find((item) => item.id === id);
    if (!user) notFound('user', id);
    if (payload.new_password.trim().length < 12) {
      throw new ApiError(422, 'validation_error', 'La contraseña simulada debe tener al menos 12 caracteres.');
    }
    user.must_change_password = true;
    user.updated_at = nowIso();
    audit('user.password_reset', 'user', id, 'SUCCESS', { simulated: true });
  },
  listRoles: async () => clone(mockRoles),
  listPermissions: async () => clone(mockPermissions),

  getSecuritySummary: async (): Promise<SecuritySummary> => ({
    users_total: mockUsers.length,
    users_active: mockUsers.filter((user) => user.status === 'ACTIVE').length,
    users_locked: mockUsers.filter((user) => user.status === 'LOCKED').length,
    sessions_active: mockSessions.filter((session) => session.status === 'ACTIVE').length,
    failed_logins_24h: mockSecurityEvents.filter((event) => event.outcome === 'FAILURE').length,
    successful_logins_24h: mockSecurityEvents.filter((event) => event.outcome === 'SUCCESS').length,
    audit_events_24h: mockAudit.length,
    pending_approvals: mockApprovals.filter((approval) => approval.status === 'PENDING').length,
    real_operations_enabled: false,
    simulation_only: true,
    generated_at: nowIso(),
  }),
  listSecurityEvents: async (limit = 100) => clone(mockSecurityEvents.slice(0, limit)),
  listSecuritySessions: async (filters) => {
    const items = mockSessions.filter((session) => !filters.status || session.status === filters.status);
    return paginate(items, filters);
  },
  revokeSecuritySession: async (id) => {
    const session = mockSessions.find((item) => item.id === id);
    if (!session) notFound('session', id);
    if (session.status === 'ACTIVE') {
      session.status = 'REVOKED';
      session.revoked_at = nowIso();
      session.revoke_reason = 'revoked_by:demo-admin';
      audit('session.revoke', 'auth_session', id);
    }
  },

  listApprovals: async (filters) => {
    const items = mockApprovals.filter(
      (approval) =>
        (!filters.status || approval.status === filters.status) &&
        (!filters.operation || approval.operation === filters.operation),
    );
    return paginate(items, filters);
  },
  createApproval: async (payload: ApprovalCreate) => {
    const approval: Approval = {
      id: newId(),
      requester_id: mockIdentityUser.id,
      requester_username: mockIdentityUser.username,
      approver_id: null,
      approver_username: null,
      operation: payload.operation,
      resource_type: payload.resource_type,
      resource_id: payload.resource_id ?? null,
      reason: payload.reason,
      status: 'PENDING',
      decision: null,
      decision_reason: null,
      decided_at: null,
      expires_at: new Date(Date.now() + (payload.ttl_hours ?? 24) * 60 * 60 * 1000).toISOString(),
      created_at: nowIso(),
      updated_at: nowIso(),
      execution_allowed: false,
      blocked_reason: 'effective_simulation_only',
      is_demo: true,
    };
    mockApprovals.unshift(approval);
    audit('approval.request', 'approval_request', approval.id, 'SUCCESS', { operation: payload.operation });
    return mockApprovalPayload(approval);
  },
  decideApproval: async (id, payload: ApprovalDecisionRequest) => {
    const approval = mockApprovals.find((item) => item.id === id);
    if (!approval) notFound('approval', id);
    if (approval.status !== 'PENDING') {
      throw new ApiError(409, 'approval_not_pending', 'La solicitud ya no está pendiente.');
    }
    if (approval.requester_id === mockIdentityUser.id) {
      throw new ApiError(409, 'self_approval_forbidden', 'La autoaprobación está bloqueada.');
    }
    approval.status = payload.decision === 'APPROVE' ? 'APPROVED' : 'REJECTED';
    approval.decision = payload.decision;
    approval.decision_reason = payload.reason;
    approval.approver_id = mockIdentityUser.id;
    approval.approver_username = mockIdentityUser.username;
    approval.decided_at = nowIso();
    approval.updated_at = nowIso();
    approval.execution_allowed = false;
    approval.blocked_reason = 'effective_simulation_only';
    audit('approval.decision', 'approval_request', id, 'SUCCESS', { decision: payload.decision });
    return mockApprovalPayload(approval);
  },

  listAccounts: async (filters: ApiFilters & { status?: HostingAccount['status']; provider?: string }) => {
    const items = mockAccounts.filter(
      (account) =>
        (!filters.status || account.status === filters.status) &&
        (!filters.provider || account.provider.toLowerCase().includes(filters.provider.toLowerCase())),
    );
    return paginate(items, filters);
  },
  createAccount: async (payload) => {
    const timestamp = nowIso();
    const account: HostingAccount = {
      id: newId(),
      name: payload.name,
      provider: payload.provider,
      host: payload.host,
      connection_protocol: payload.connection_protocol,
      credentials_configured: Boolean(payload.credentials_reference),
      status: payload.status ?? 'UNVERIFIED',
      created_at: timestamp,
      updated_at: timestamp,
      last_checked_at: null,
      is_demo: true,
    };
    mockAccounts.unshift(account);
    audit('hosting_account.create', 'hosting_account', account.id);
    return clone(account);
  },
  getAccount: async (id) => {
    const account = mockAccounts.find((item) => item.id === id);
    return account ? clone(account) : notFound('hosting_account', id);
  },
  updateAccount: async (id, payload) => {
    const account = mockAccounts.find((item) => item.id === id);
    if (!account) notFound('hosting_account', id);
    Object.assign(account, payload, { updated_at: nowIso() });
    if (payload.credentials_reference) account.credentials_configured = true;
    audit('hosting_account.update', 'hosting_account', id);
    return clone(account);
  },

  listSystems: async (filters: ApiFilters & { hosting_account_id?: string; status?: ManagedSystem['status']; criticality?: ManagedSystem['criticality']; system_type?: ManagedSystem['system_type'] }) => {
    const items = mockSystems.filter(
      (system) =>
        (!filters.hosting_account_id || system.hosting_account_id === filters.hosting_account_id) &&
        (!filters.status || system.status === filters.status) &&
        (!filters.criticality || system.criticality === filters.criticality) &&
        (!filters.system_type || system.system_type === filters.system_type),
    );
    return paginate(items, filters);
  },
  createSystem: async (payload) => {
    const timestamp = nowIso();
    const system: ManagedSystem = {
      id: newId(),
      hosting_account_id: payload.hosting_account_id,
      name: payload.name,
      domain: payload.domain,
      system_type: payload.system_type,
      description: payload.description ?? null,
      authorized_directories: payload.authorized_directories ?? [],
      database_references: payload.database_references ?? [],
      criticality: payload.criticality ?? 'MEDIUM',
      status: payload.status ?? 'ACTIVE',
      created_at: timestamp,
      updated_at: timestamp,
      is_demo: true,
    };
    mockSystems.unshift(system);
    audit('system.create', 'system', system.id);
    return clone(system);
  },
  getSystem: async (id) => {
    const system = mockSystems.find((item) => item.id === id);
    return system ? clone(system) : notFound('system', id);
  },
  updateSystem: async (id, payload) => {
    const system = mockSystems.find((item) => item.id === id);
    if (!system) notFound('system', id);
    Object.assign(system, payload, { updated_at: nowIso() });
    audit('system.update', 'system', id);
    return clone(system);
  },

  listAgents: async (filters: ApiFilters & { hosting_account_id?: string; status?: 'ONLINE' | 'STALE' | 'OFFLINE' | 'DISABLED' }) => {
    const items = mockAgents.filter(
      (agent) =>
        (!filters.hosting_account_id || agent.hosting_account_id === filters.hosting_account_id) &&
        (!filters.status || agent.status === filters.status),
    );
    return paginate(items, filters);
  },
  getAgent: async (id) => {
    const agent = mockAgents.find((item) => item.id === id);
    return agent ? clone(agent) : notFound('agent', id);
  },

  listPolicies: async (filters: ApiFilters & { system_id?: string; enabled?: boolean; frequency?: BackupPolicy['frequency'] }) => {
    const items = mockPolicies.filter(
      (policy) =>
        (!filters.system_id || policy.system_id === filters.system_id) &&
        (filters.enabled === undefined || policy.enabled === filters.enabled) &&
        (!filters.frequency || policy.frequency === filters.frequency),
    );
    return paginate(items, filters);
  },
  createPolicy: async (payload) => {
    const timestamp = nowIso();
    const policy: BackupPolicy = {
      id: newId(),
      ...payload,
      created_at: timestamp,
      updated_at: timestamp,
      is_demo: true,
    };
    mockPolicies.unshift(policy);
    audit('backup_policy.create', 'backup_policy', policy.id);
    return clone(policy);
  },
  getPolicy: async (id) => {
    const policy = mockPolicies.find((item) => item.id === id);
    return policy ? clone(policy) : notFound('backup_policy', id);
  },

  listBackups: async (filters) => {
    const items = mockArtifacts.filter(
      (artifact) =>
        (!filters.system_id || artifact.system_id === filters.system_id) &&
        (!filters.verification_status || artifact.verification_status === filters.verification_status) &&
        (!filters.authenticity_status || artifact.authenticity_status === filters.authenticity_status) &&
        (!filters.encryption_status || artifact.encryption_status === filters.encryption_status) &&
        (!filters.storage_location_id || artifact.storage_location_id === filters.storage_location_id) &&
        (!filters.catalog_status || artifact.catalog_status === filters.catalog_status) &&
        (!filters.recovery_status || artifact.recovery_status === filters.recovery_status) &&
        (!filters.backup_type || artifact.backup_type === filters.backup_type) &&
        (filters.is_pinned === undefined || artifact.is_pinned === Boolean(filters.is_pinned)),
    );
    return paginate(items, filters);
  },
  getBackup: async (id) => {
    const artifact = mockArtifacts.find((item) => item.id === id);
    return artifact ? clone(artifact) : notFound('backup', id);
  },
  listBackupCopies: async (id, filters = {}) => {
    if (!mockArtifacts.some((artifact) => artifact.id === id)) notFound('backup', id);
    return paginate(mockCopies.filter((copy) => copy.artifact_id === id), filters);
  },

  listJobs: async (filters) => {
    const items = mockJobs.filter(
      (job) =>
        (!filters.system_id || job.system_id === filters.system_id) &&
        (!filters.status || job.status === filters.status) &&
        (!filters.job_type || job.job_type === filters.job_type),
    );
    return paginate(items, filters);
  },
  createJob: async (payload) => {
    const timestamp = nowIso();
    const job: BackupJob = {
      id: newId(),
      system_id: payload.system_id,
      policy_id: payload.policy_id ?? null,
      backup_artifact_id: null,
      job_type: payload.job_type ?? 'FULL',
      requested_at: timestamp,
      status: 'QUEUED',
      priority: payload.priority ?? 50,
      attempts: 0,
      started_at: null,
      finished_at: null,
      result: null,
      execution_mode: payload.execution_mode ?? 'SIMULATED',
      created_at: timestamp,
      updated_at: timestamp,
      is_demo: true,
    };
    mockJobs.unshift(job);
    audit('backup_job.create', 'backup_job', job.id);
    return clone(job);
  },
  getJob: async (id) => {
    const job = mockJobs.find((item) => item.id === id);
    return job ? clone(job) : notFound('backup_job', id);
  },
  simulateJob: async (id, payload) => {
    const job = mockJobs.find((item) => item.id === id);
    if (!job) notFound('backup_job', id);
    const started = nowIso();
    if (payload.scenario === 'success') {
      job.status = 'COMPLETED';
      const system = mockSystems.find((item) => item.id === job.system_id);
      const artifact: BackupArtifact = {
        id: newId(),
        system_id: job.system_id,
        hosting_account_id: system?.hosting_account_id ?? null,
        retention_policy_id: job.policy_id,
        storage_location_id: mockStorage[0]!.id,
        backup_type: job.job_type,
        agent_identity: 'agent-demo',
        size_bytes: payload.artifact_size_bytes ?? 1024 * 1024,
        sha256: SHA.repeat(4),
        encryption_status: 'ENCRYPTED',
        authenticity_status: 'VERIFIED',
        verification_status: 'VERIFIED',
        catalog_status: 'VERIFIED',
        recovery_status: 'NOT_REQUESTED',
        storage_reference: `primary/simulated/${id}`,
        manifest_version: '1.0',
        manifest_valid: true,
        physical_expected: true,
        is_pinned: false,
        pin_reason: null,
        key_id: 'demo-key-01',
        last_verified_at: started,
        execution_mode: 'SIMULATED',
        created_at: started,
        updated_at: started,
        is_demo: true,
      };
      mockArtifacts.unshift(artifact);
      job.backup_artifact_id = artifact.id;
      job.result = 'Simulación completada. Artefacto de demostración creado.';
      job.attempts += 1;
      job.started_at = started;
      job.finished_at = started;
      job.updated_at = started;
      audit('backup_job.simulate', 'backup_job', job.id, 'SUCCESS', { scenario: payload.scenario });
      return clone({ job, artifact, mode: 'SIMULATED' as const, simulated: true, provenance: 'mock', scenario: payload.scenario });
    }
    job.status = payload.scenario === 'blocked' ? 'BLOCKED' : 'FAILED';
    job.result =
      payload.scenario === 'blocked'
        ? 'Simulación bloqueada por una regla de demostración.'
        : payload.scenario === 'incomplete'
          ? 'Simulación incompleta; no se produjo un artefacto utilizable.'
          : 'La simulación falló.';
    job.attempts += 1;
    job.started_at = started;
    job.finished_at = started;
    job.updated_at = started;
    audit('backup_job.simulate', 'backup_job', job.id, payload.scenario === 'blocked' ? 'DENIED' : 'FAILURE', {
      scenario: payload.scenario,
    });
    return clone({ job, artifact: null, mode: 'SIMULATED' as const, simulated: true, provenance: 'mock', scenario: payload.scenario });
  },

  listStorage: async (filters) => {
    const items = mockStorage.filter(
      (location) =>
        (!filters.storage_type || location.storage_type === filters.storage_type) &&
        (!filters.status || location.status === filters.status) &&
        (filters.is_primary === undefined || location.is_primary === Boolean(filters.is_primary)) &&
        (!filters.root_alias || location.root_alias === filters.root_alias),
    );
    return paginate(items, filters);
  },
  createStorage: async (payload) => {
    const timestamp = nowIso();
    const total = payload.total_bytes ?? payload.configured_capacity_bytes ?? null;
    const available = payload.available_bytes ?? null;
    const location: StorageLocation = {
      id: newId(),
      name: payload.name,
      storage_type: payload.storage_type,
      root_alias: payload.root_alias,
      location_reference: payload.location_reference,
      configured_capacity_bytes: payload.configured_capacity_bytes ?? null,
      total_bytes: total,
      available_bytes: available,
      used_bytes: total !== null && available !== null ? total - available : null,
      backup_bytes: 0,
      reserved_bytes: payload.reserved_bytes ?? 0,
      minimum_free_bytes: payload.minimum_free_bytes ?? 0,
      warning_percent: payload.warning_percent ?? 75,
      critical_percent: payload.critical_percent ?? 90,
      block_percent: payload.block_percent ?? 95,
      capacity_verified: false,
      status: 'UNVERIFIED',
      is_primary: payload.is_primary ?? false,
      read_only: payload.read_only ?? false,
      device_identity: payload.device_identity ?? null,
      device_identity_verified: payload.device_identity_verified ?? false,
      operation_mode: 'SIMULATED',
      last_checked_at: null,
      last_capacity_at: null,
      last_error: null,
      created_at: timestamp,
      updated_at: timestamp,
      is_demo: true,
    };
    mockStorage.unshift(location);
    audit('storage.create', 'storage_location', location.id);
    return clone(location);
  },
  getStorage: async (id) => {
    const location = mockStorage.find((item) => item.id === id);
    return location ? clone(location) : notFound('storage_location', id);
  },
  updateStorage: async (id, payload) => {
    const location = mockStorage.find((item) => item.id === id);
    if (!location) notFound('storage_location', id);
    Object.assign(location, payload, { updated_at: nowIso() });
    if (location.total_bytes !== null && location.available_bytes !== null) {
      location.used_bytes = location.total_bytes - location.available_bytes;
    }
    audit('storage.update', 'storage_location', id);
    return clone(location);
  },
  getStorageCapacity: async (id) => {
    const location = mockStorage.find((item) => item.id === id);
    return location ? capacity(location) : notFound('storage_location', id);
  },
  getStorageHealth: async (id, scenario) => {
    const location = mockStorage.find((item) => item.id === id);
    return location ? health(location, scenario) : notFound('storage_location', id);
  },
  getStorageSummary: async () => storageSummary(),
  getStorageUsageBySystem: async () => usageBySystem(),
  listStorageAlerts: async (filters) => {
    const items = mockAlerts.filter(
      (alert) =>
        alert.storage_location_id !== null &&
        (!filters.status || alert.status === filters.status) &&
        (!filters.severity || alert.severity === filters.severity) &&
        (!filters.storage_location_id || alert.storage_location_id === filters.storage_location_id),
    );
    return paginate(items, filters);
  },
  previewReconciliation: async (payload) => reconcile(payload),

  previewRetention: async (payload) => {
    if (payload.dry_run === false) {
      throw new ApiError(403, 'retention_execution_disabled', 'La ejecución de retención está deshabilitada; solo se permite vista previa.');
    }
    const sorted = [...mockArtifacts].sort((a, b) => a.created_at.localeCompare(b.created_at));
    const matching = sorted.filter(
      (artifact) =>
        (!payload.system_id || artifact.system_id === payload.system_id) &&
        (!payload.policy_id || artifact.retention_policy_id === payload.policy_id),
    );
    const candidates: RetentionCandidate[] = [];
    const retained: RetentionCandidate[] = [];
    for (const artifact of matching) {
      const policy = mockPolicies.find((item) => item.id === artifact.retention_policy_id);
      const retentionDays = policy?.retention_days ?? 30;
      const age = daysSince(artifact.created_at);
      const protectedByRule = artifact.is_pinned || (policy?.protect_pinned ?? true) && artifact.is_pinned;
      const candidate: RetentionCandidate = {
        artifact_id: artifact.id,
        system_id: artifact.system_id,
        policy_id: artifact.retention_policy_id,
        created_at: artifact.created_at,
        age_days: age,
        size_bytes: artifact.size_bytes,
        reason: protectedByRule
          ? 'Protegido por pin de demostración.'
          : age > retentionDays
            ? `Antigüedad de ${age} días; la política demo retiene ${retentionDays} días.`
            : 'Dentro de la ventana de retención demo.',
        protected: protectedByRule,
        protected_reasons: protectedByRule ? ['pin'] : [],
        reclaimable: age > retentionDays && !protectedByRule,
      };
      if (candidate.reclaimable) candidates.push(candidate);
      else retained.push(candidate);
    }
    return {
      generated_at: nowIso(),
      dry_run: true,
      execution_enabled: false,
      deletion_performed: false,
      system_id: payload.system_id ?? null,
      policy_ids: [...new Set(matching.map((artifact) => artifact.retention_policy_id).filter((value): value is string => Boolean(value)))],
      total_artifacts: matching.length,
      candidates,
      retained,
      reclaimable_bytes: candidates.reduce((sum, candidate) => sum + candidate.size_bytes, 0),
      warnings: candidates.length ? ['Vista previa no destructiva: no se eliminará ningún artefacto.'] : [],
      notes: ['La retención demo aplica un cálculo simplificado sobre datos de ejemplo.'],
    };
  },

  listRestorations: async (filters) => {
    const items = mockRestorations.filter(
      (request) =>
        (!filters.status || request.status === filters.status) &&
        (!filters.artifact_id || request.backup_artifact_id === filters.artifact_id),
    );
    return paginate(items, filters);
  },
  createRestoration: async (payload) => {
    const timestamp = nowIso();
    const request: RestoreRequest = {
      id: newId(),
      backup_artifact_id: payload.backup_artifact_id,
      authorized_destination: payload.authorized_destination,
      status: 'REQUESTED',
      requested_at: timestamp,
      verification_result: 'PENDING',
      recovery_report_reference: null,
      result: null,
      completed_at: null,
      execution_mode: payload.execution_mode ?? 'SIMULATED',
      created_at: timestamp,
      updated_at: timestamp,
      is_demo: true,
    };
    mockRestorations.unshift(request);
    audit('restore.create', 'restoration', request.id);
    return clone(request);
  },
  getRestoration: async (id) => {
    const request = mockRestorations.find((item) => item.id === id);
    return request ? clone(request) : notFound('restoration', id);
  },
  simulateRestoration: async (id, payload) => {
    const request = mockRestorations.find((item) => item.id === id);
    if (!request) notFound('restoration', id);
    if (isRestoreTerminal(request.status)) {
      throw new ApiError(409, 'restore_finished', 'The restore request is already in a terminal state');
    }
    if (!isRestoreSimulationEligible(request)) {
      throw new ApiError(403, 'real_operations_disabled', 'Real restore operations are disabled.');
    }
    if (payload.scenario === 'success') {
      request.status = 'COMPLETED';
      request.verification_result = 'VERIFIED';
      request.result = 'Restauración simulada completada.';
      request.recovery_report_reference = `mock-restore-${id.slice(0, 8)}`;
      request.completed_at = nowIso();
    } else if (payload.scenario === 'blocked') {
      request.status = 'BLOCKED';
      request.verification_result = 'BLOCKED';
      request.result = 'Restauración bloqueada por una regla demo.';
      request.completed_at = nowIso();
    } else {
      request.status = 'FAILED';
      request.verification_result = 'FAILED';
      request.result = payload.scenario === 'incomplete' ? 'Restauración demo incompleta.' : 'Restauración demo fallida.';
      request.completed_at = nowIso();
    }
    request.updated_at = nowIso();
    audit('restore.simulate', 'restoration', id, payload.scenario === 'blocked' ? 'DENIED' : payload.scenario === 'success' ? 'SUCCESS' : 'FAILURE', { scenario: payload.scenario });
    return clone({ request, mode: 'SIMULATED' as const, simulated: true, provenance: 'mock', scenario: payload.scenario });
  },

  listAlerts: async (filters) => {
    const term = filters.search?.trim().toLowerCase();
    const items = mockAlerts.filter(
      (alert) =>
        (!filters.status || alert.status === filters.status) &&
        (!filters.severity || alert.severity === filters.severity) &&
        (!filters.system_id || alert.system_id === filters.system_id) &&
        (!term || [alert.title, alert.message, alert.category].some((value) => value.toLowerCase().includes(term))),
    );
    return paginate(items, filters);
  },
  createAlert: async (payload) => {
    const timestamp = nowIso();
    const alert: Alert = {
      id: newId(),
      system_id: payload.system_id ?? null,
      storage_location_id: null,
      severity: payload.severity,
      status: 'OPEN',
      category: payload.category,
      title: payload.title,
      message: payload.message,
      resolved_at: null,
      created_at: timestamp,
      updated_at: timestamp,
      is_demo: true,
    };
    mockAlerts.unshift(alert);
    audit('alert.create', 'alert', alert.id);
    return clone(alert);
  },
  getAlert: async (id) => {
    const alert = mockAlerts.find((item) => item.id === id);
    return alert ? clone(alert) : notFound('alert', id);
  },
  updateAlert: async (id, payload) => {
    const alert = mockAlerts.find((item) => item.id === id);
    if (!alert) notFound('alert', id);
    const evidence = (payload.evidence ?? '').trim();
    if (payload.action === 'RESOLVE') {
      if (evidence.length < 5) {
        throw new ApiError(422, 'validation_error', 'La resolución requiere evidencia de al menos 5 caracteres.');
      }
      alert.status = 'RESOLVED';
      alert.resolved_at = nowIso();
    } else {
      if (alert.status === 'RESOLVED') {
        throw new ApiError(409, 'invalid_state', 'Una alerta resuelta no puede reconocerse.');
      }
      alert.status = 'ACKNOWLEDGED';
    }
    alert.updated_at = nowIso();
    audit(payload.action === 'RESOLVE' ? 'alert.resolve' : 'alert.acknowledge', 'alert', id, 'SUCCESS', {
      evidence: evidence || null,
      simulated: true,
    });
    return clone(alert);
  },

  listSchedules: async (filters) => {
    const term = filters.search?.trim().toLowerCase();
    const items = mockSchedules.filter(
      (schedule) =>
        (!filters.system_id || schedule.system_id === filters.system_id) &&
        (filters.enabled === undefined || schedule.enabled === filters.enabled) &&
        (!filters.kind || schedule.kind === filters.kind) &&
        (!term || [schedule.name, schedule.kind, schedule.timezone].some((value) => value.toLowerCase().includes(term))),
    );
    return paginate(items, filters);
  },
  createSchedule: async (payload: BackupScheduleCreate) => {
    if (!mockSystems.some((system) => system.id === payload.system_id)) notFound('system', payload.system_id);
    if (mockSchedules.some((schedule) => schedule.system_id === payload.system_id && schedule.name === payload.name)) {
      throw new ApiError(409, 'schedule_conflict', 'Ya existe un schedule con ese nombre para el sistema.');
    }
    const timestamp = nowIso();
    const schedule: BackupSchedule = {
      id: newId(),
      system_id: payload.system_id,
      policy_id: payload.policy_id ?? null,
      name: payload.name,
      kind: payload.kind,
      timezone: payload.timezone ?? 'UTC',
      local_time: payload.local_time ?? null,
      weekday: payload.weekday ?? null,
      day_of_month: payload.day_of_month ?? null,
      interval_minutes: payload.interval_minutes ?? null,
      task_type: payload.task_type ?? 'BACKUP_FULL',
      execution_mode: 'SIMULATED',
      priority: payload.priority ?? 50,
      enabled: payload.enabled ?? true,
      next_run_at: null,
      last_run_at: null,
      max_attempts: payload.max_attempts ?? 3,
      retry_backoff_seconds: payload.retry_backoff_seconds ?? 60,
      catch_up_grace_minutes: payload.catch_up_grace_minutes ?? 60,
      created_at: timestamp,
      updated_at: timestamp,
      is_demo: true,
    };
    schedule.next_run_at = schedule.enabled ? nextScheduleRun(schedule) : null;
    mockSchedules.unshift(schedule);
    audit('schedule.create', 'backup_schedule', schedule.id, 'SUCCESS', { kind: schedule.kind, simulated: true });
    return clone(schedule);
  },
  getSchedule: async (id) => {
    const schedule = mockSchedules.find((item) => item.id === id);
    return schedule ? clone(schedule) : notFound('backup_schedule', id);
  },
  updateSchedule: async (id, payload: BackupSchedulePatch) => {
    const schedule = mockSchedules.find((item) => item.id === id);
    if (!schedule) notFound('backup_schedule', id);
    Object.assign(schedule, payload, { updated_at: nowIso() });
    schedule.next_run_at = schedule.enabled ? nextScheduleRun(schedule) : null;
    audit('schedule.update', 'backup_schedule', id, 'SUCCESS', { simulated: true });
    return clone(schedule);
  },
  listUpcomingSchedules: async (limit = 10) =>
    mockSchedules
      .filter((schedule) => schedule.enabled && schedule.next_run_at)
      .sort((left, right) => new Date(left.next_run_at!).getTime() - new Date(right.next_run_at!).getTime())
      .slice(0, Math.min(50, Math.max(1, limit)))
      .map((schedule) => clone(schedule)),
  previewSchedule: async (payload) => previewRuns(payload),
  getAutomationSummary: async (): Promise<AutomationSummary> => {
    const timestamp = nowIso();
    const due = mockSchedules.filter(
      (schedule) => schedule.enabled && schedule.next_run_at && new Date(schedule.next_run_at) <= new Date(timestamp),
    );
    const next = mockSchedules
      .filter((schedule) => schedule.enabled && schedule.next_run_at)
      .sort((left, right) => new Date(left.next_run_at!).getTime() - new Date(right.next_run_at!).getTime())[0];
    return {
      generated_at: timestamp,
      mode: 'SIMULATED',
      simulated: true,
      schedules_total: mockSchedules.length,
      schedules_enabled: mockSchedules.filter((schedule) => schedule.enabled).length,
      schedules_due: due.length,
      schedules_manual: mockSchedules.filter((schedule) => schedule.kind === 'MANUAL').length,
      queue_queued: mockQueueJobs.filter((job) => job.status === 'QUEUED').length,
      queue_running: mockQueueJobs.filter((job) => job.status === 'RUNNING').length,
      queue_failed: mockQueueJobs.filter((job) => job.status === 'FAILED').length,
      queue_dead_letter: mockQueueJobs.filter((job) => job.status === 'DEAD_LETTER').length,
      occurrences_completed: mockOccurrences.filter((item) => item.occurrence_status === 'COMPLETED').length,
      occurrences_failed: mockOccurrences.filter((item) => item.occurrence_status === 'FAILED').length,
      occurrences_missed: mockOccurrences.filter((item) => item.occurrence_status === 'MISSED').length,
      occurrences_recovered: mockOccurrences.filter((item) => item.recovered).length,
      notifications_unread: mockNotifications.filter((notification) => notification.status === 'UNREAD').length,
      next_run_at: next?.next_run_at ?? null,
      last_run_at:
        mockSchedules
          .map((schedule) => schedule.last_run_at)
          .filter((value): value is string => Boolean(value))
          .sort()
          .at(-1) ?? null,
      notes: ['Automatización demo: los ticks son manuales y todas las operaciones están simuladas.'],
    };
  },
  listAutomationHistory: async (filters) => {
    const term = filters.search?.trim().toLowerCase();
    const items = mockOccurrences.filter(
      (item) =>
        (!filters.schedule_id || item.schedule_id === filters.schedule_id) &&
        (!filters.status || item.occurrence_status === filters.status) &&
        (!filters.queue_status || item.queue_status === filters.queue_status) &&
        (!term || [item.schedule_name, item.result, item.task_type].some((value) => String(value ?? '').toLowerCase().includes(term))),
    );
    return paginate(items, filters);
  },
  listAutomationJobs: async (filters) => {
    const term = filters.search?.trim().toLowerCase();
    const items = mockQueueJobs.filter(
      (job) =>
        (!filters.status || job.status === filters.status) &&
        (!filters.task_type || job.task_type === filters.task_type) &&
        (!filters.system_id || job.system_id === filters.system_id) &&
        (!term || [job.idempotency_key, job.last_error, job.result].some((value) => String(value ?? '').toLowerCase().includes(term))),
    );
    return paginate(items, filters);
  },
  runAutomationOnce: async (): Promise<AutomationRunResult> => {
    const queued = mockQueueJobs.find((job) => job.status === 'QUEUED');
    if (queued) {
      const timestamp = nowIso();
      queued.status = 'COMPLETED';
      queued.attempts += 1;
      queued.started_at = timestamp;
      queued.finished_at = timestamp;
      queued.result = 'simulated_manual_tick_completed';
      queued.updated_at = timestamp;
      audit('automation.run', 'queue_job', queued.id, 'SUCCESS', { simulated: true });
    }
    return {
      generated_at: nowIso(),
      mode: 'SIMULATED',
      simulated: true,
      due_schedules: 0,
      enqueued: 0,
      missed: 0,
      recovered: 0,
      recovery_exhausted: 0,
      processed: queued ? 1 : 0,
      queue_status: queued ? 'COMPLETED' : null,
      result: queued ? 'simulated_manual_tick_completed' : 'no_queued_jobs',
      notes: ['Tick manual demo: no se evaluaron schedules reales ni se contactó ningún sistema.'],
    };
  },

  getNeuboxOverview: async () => buildNeuboxOverview(),
  listNeuboxBackups: async () => buildNeuboxList(),
  listNeuboxEvents: async (limit = 20) =>
    mockNeuboxEvents.slice(0, Math.min(100, Math.max(1, limit))).map((event) => clone(event)),
  syncNeubox: async (): Promise<NeuboxSyncRead> => {
    const timestamp = nowIso();
    let registered = 0;
    let reused = 0;
    let failed = 0;
    let skipped = 0;
    for (const pkg of mockNeuboxPackages) {
      if (pkg.state !== 'VERIFIED') {
        failed += 1;
        continue;
      }
      if (pkg.registered && pkg.artifact_id) {
        reused += 1;
        continue;
      }
      const template = mockArtifacts[0];
      if (!template) {
        skipped += 1;
        continue;
      }
      const artifactId = newId();
      const artifact: BackupArtifact = {
        ...template,
        id: artifactId,
        system_id: mockSystems[0]!.id,
        hosting_account_id: mockAccounts[0]!.id,
        retention_policy_id: mockPolicies[0]!.id,
        storage_location_id: mockStorage[0]!.id,
        backup_type: pkg.backup_type,
        agent_identity: pkg.agent_id,
        size_bytes: pkg.package_bytes,
        sha256: pkg.manifest_sha256,
        encryption_status: 'ENCRYPTED',
        authenticity_status: 'VERIFIED',
        verification_status: 'VERIFIED',
        catalog_status: 'VERIFIED',
        recovery_status: 'NOT_REQUESTED',
        storage_reference: pkg.package_reference ?? `packages/${pkg.backup_id}`,
        manifest_version: '1',
        manifest_valid: true,
        physical_expected: true,
        last_verified_at: timestamp,
        execution_mode: 'PILOT',
        created_at: pkg.received_at ?? timestamp,
        updated_at: timestamp,
        is_demo: true,
      };
      mockArtifacts.unshift(artifact);
      pkg.registered = true;
      pkg.artifact_id = artifactId;
      pkg.verification_status = 'VERIFIED';
      pkg.catalog_status = 'VERIFIED';
      pkg.recovery_status = 'NOT_REQUESTED';
      pkg.job_status = 'COMPLETED';
      pkg.execution_mode = 'PILOT';
      pkg.ready_for_restore_preparation = true;
      registered += 1;
    }
    mockNeuboxLastSync = timestamp;
    audit('neubox.sync', 'neubox_repository', 'mock-neubox-repository', 'SUCCESS', {
      registered_count: registered,
      reused_count: reused,
      remote_operations_enabled: false,
      simulated: true,
    });
    neuboxEvent('neubox.sync', 'neubox_repository', 'mock-neubox-repository', 'SUCCESS', {
      registered_count: registered,
      reused_count: reused,
      remote_operations_enabled: false,
    });
    return {
      status: failed ? 'FAILED' : 'OK',
      execution_mode: 'PILOT',
      simulated: true,
      remote_operations_enabled: false,
      generated_at: timestamp,
      total_jobs: mockNeuboxPackages.length,
      registered_count: registered,
      reused_count: reused,
      failed_count: failed,
      skipped_count: skipped,
      packages: clone(mockNeuboxPackages),
      issues: mockNeuboxPackages
        .filter((pkg) => pkg.state !== 'VERIFIED')
        .map((pkg) => ({ backup_id: pkg.backup_id, error_code: pkg.error_code ?? 'neubox_package_not_verified' })),
      gaps: [],
      limits: { ...NEUBOX_LIMITS },
    };
  },
  verifyNeuboxBackup: async (backupId): Promise<NeuboxVerifyRead> => {
    const pkg = neuboxPackage(backupId);
    const timestamp = nowIso();
    const verified = pkg.state === 'VERIFIED';
    if (verified) {
      pkg.receipt_id = `mock-neubox-receipt-${pkg.backup_id.slice(0, 8)}`;
      pkg.verified_at = timestamp;
      const artifact = pkg.artifact_id ? mockArtifacts.find((item) => item.id === pkg.artifact_id) : undefined;
      if (artifact) {
        artifact.verification_status = 'VERIFIED';
        artifact.catalog_status = 'VERIFIED';
        artifact.authenticity_status = 'VERIFIED';
        artifact.last_verified_at = timestamp;
        artifact.updated_at = timestamp;
        pkg.verification_status = 'VERIFIED';
      }
    }
    audit('neubox.verify', 'backup_artifact', pkg.artifact_id ?? pkg.backup_id, verified ? 'SUCCESS' : 'FAILURE', {
      backup_id: pkg.backup_id,
      state: pkg.state,
      decryption_performed: false,
      simulated: true,
    });
    neuboxEvent('neubox.verify', 'neubox_package', pkg.backup_id, verified ? 'SUCCESS' : 'FAILURE', {
      state: pkg.state,
      decryption_performed: false,
    });
    return {
      backup_id: pkg.backup_id,
      status: pkg.state,
      verified,
      execution_mode: 'PILOT',
      simulated: true,
      error_code: verified ? null : pkg.error_code ?? 'neubox_package_not_verified',
      artifact_id: pkg.artifact_id,
      artifact_updated: Boolean(verified && pkg.artifact_id),
      receipt_id: pkg.receipt_id,
      manifest_sha256: pkg.manifest_sha256,
      signature_sha256: pkg.signature_sha256,
      manifest_size_bytes: pkg.manifest_size_bytes,
      package_bytes: pkg.package_bytes,
      artifacts: clone(pkg.artifacts),
      verified_at: pkg.verified_at,
    };
  },
  prepareNeuboxRestore: async (backupId): Promise<NeuboxRestorePreparationRead> => {
    const pkg = neuboxPackage(backupId);
    if (pkg.state !== 'VERIFIED' || !pkg.registered || !pkg.artifact_id) {
      throw new ApiError(
        409,
        'neubox_artifact_not_registered',
        'Sincroniza y verifica el paquete NEUBOX antes de preparar una restauración controlada.',
      );
    }
    const failureCode = neuboxRestoreFailure(pkg);
    const existing = pkg.restore_request_id
      ? mockRestorations.find((request) => request.id === pkg.restore_request_id)
      : undefined;
    if (existing) {
      return {
        backup_id: pkg.backup_id,
        restore_request_id: existing.id,
        artifact_id: pkg.artifact_id,
        backup_type: pkg.backup_type,
        status: existing.status,
        verification_result: existing.verification_result,
        execution_mode: 'PILOT',
        provenance: 'PILOT',
        failure_code: existing.failure_code ?? failureCode,
        result: existing.result,
        authorized_destination: existing.authorized_destination,
        created: false,
        reused: true,
        restore_execution_enabled: false,
        database_execution_enabled: false,
        decryption_enabled: false,
        limitations: [...NEUBOX_RESTORE_LIMITATIONS],
      };
    }
    const timestamp = nowIso();
    const request: RestoreRequest = {
      id: newId(),
      backup_artifact_id: pkg.artifact_id,
      authorized_destination: `restore/neubox-pilot/${pkg.backup_id}`,
      status: 'BLOCKED',
      requested_at: timestamp,
      verification_result: 'BLOCKED',
      recovery_report_reference: null,
      result: failureCode,
      failure_code: failureCode,
      provenance: 'PILOT',
      completed_at: null,
      execution_mode: 'PILOT',
      created_at: timestamp,
      updated_at: timestamp,
      is_demo: true,
    };
    mockRestorations.unshift(request);
    pkg.restore_request_id = request.id;
    pkg.restore_status = 'BLOCKED';
    pkg.restore_failure_code = failureCode;
    pkg.recovery_status = 'BLOCKED';
    pkg.ready_for_restore_preparation = false;
    const artifact = mockArtifacts.find((item) => item.id === pkg.artifact_id);
    if (artifact) {
      artifact.recovery_status = 'BLOCKED';
      artifact.updated_at = timestamp;
    }
    audit('neubox.restore.prepare', 'restoration', request.id, 'SUCCESS', {
      backup_id: pkg.backup_id,
      failure_code: failureCode,
      restore_execution_enabled: false,
      decryption_enabled: false,
      simulated: true,
    });
    neuboxEvent('neubox.restore.prepare', 'restoration', request.id, 'SUCCESS', {
      backup_id: pkg.backup_id,
      failure_code: failureCode,
      restore_execution_enabled: false,
    });
    return {
      backup_id: pkg.backup_id,
      restore_request_id: request.id,
      artifact_id: pkg.artifact_id,
      backup_type: pkg.backup_type,
      status: request.status,
      verification_result: request.verification_result,
      execution_mode: 'PILOT',
      provenance: 'PILOT',
      failure_code: failureCode,
      result: request.result,
      authorized_destination: request.authorized_destination,
      created: true,
      reused: false,
      restore_execution_enabled: false,
      database_execution_enabled: false,
      decryption_enabled: false,
      limitations: [...NEUBOX_RESTORE_LIMITATIONS],
    };
  },
  createNeuboxSchedule: async (payload: NeuboxScheduleCreate): Promise<BackupSchedule> => {
    if (!neuboxRegisteredCount()) {
      throw new ApiError(
        409,
        'neubox_artifact_not_registered',
        'Sincroniza al menos un paquete NEUBOX antes de programar una ventana local.',
      );
    }
    const systemId = payload.system_id ?? mockSystems[0]!.id;
    if (systemId !== mockSystems[0]!.id) {
      throw new ApiError(409, 'neubox_system_required', 'La programación debe apuntar al sistema piloto NEUBOX.');
    }
    const taskType = payload.task_type ?? 'DOWNLOAD_BACKUP';
    if (taskType !== 'DOWNLOAD_BACKUP' && taskType !== 'VERIFY_BACKUP') {
      throw new ApiError(422, 'validation_error', 'Las programaciones PILOT solo permiten sincronización o verificación local.');
    }
    const name = (payload.name ?? 'NEUBOX sync and verify').trim();
    if (mockSchedules.some((schedule) => schedule.system_id === systemId && schedule.name === name)) {
      throw new ApiError(409, 'schedule_conflict', 'Ya existe un schedule con ese nombre para el sistema.');
    }
    const timestamp = nowIso();
    const schedule: BackupSchedule = {
      id: newId(),
      system_id: systemId,
      policy_id: null,
      name,
      kind: payload.kind ?? 'INTERVAL',
      timezone: payload.timezone ?? 'UTC',
      local_time: payload.local_time ?? null,
      weekday: payload.weekday ?? null,
      day_of_month: payload.day_of_month ?? null,
      interval_minutes: payload.interval_minutes ?? 60,
      task_type: taskType,
      execution_mode: 'PILOT',
      priority: payload.priority ?? 50,
      enabled: payload.enabled ?? true,
      next_run_at: null,
      last_run_at: null,
      max_attempts: payload.max_attempts ?? 3,
      retry_backoff_seconds: payload.retry_backoff_seconds ?? 60,
      catch_up_grace_minutes: payload.catch_up_grace_minutes ?? 60,
      created_at: timestamp,
      updated_at: timestamp,
      is_demo: true,
    };
    schedule.next_run_at = schedule.enabled ? nextScheduleRun(schedule) : null;
    mockSchedules.unshift(schedule);
    audit('neubox.schedule.created', 'backup_schedule', schedule.id, 'SUCCESS', {
      task_type: schedule.task_type,
      execution_mode: 'PILOT',
      remote_cron_enabled: false,
      simulated: true,
    });
    neuboxEvent('neubox.schedule.created', 'backup_schedule', schedule.id, 'SUCCESS', {
      task_type: schedule.task_type,
      execution_mode: 'PILOT',
      remote_cron_enabled: false,
    });
    return clone(schedule);
  },

  getMonitoringComponents: async (): Promise<MonitoringComponentsResponse> => {
    const items = healthItems();
    return {
      generated_at: nowIso(),
      mode: 'SIMULATED',
      simulated: true,
      items,
      counts: monitoringCounts(items),
      notes: buildSummary().notes,
    };
  },
  getMonitoringSummary: async () => buildSummary(),
  getMonitoringRpo: async () => buildRpo(),
  runMonitoringCheck: async (): Promise<MonitoringCheckResult> => {
    const timestamp = nowIso();
    for (const snapshot of mockHealthSnapshots) snapshot.checked_at = timestamp;
    let alertsCreated = 0;
    let notificationsCreated = 0;
    for (const item of buildRpo().items) {
      if (item.status === 'BREACHED' || item.status === 'NO_BACKUP') {
        const created = ensureAlert(
          'rpo',
          `RPO ${item.status === 'BREACHED' ? 'incumplido' : 'sin respaldo'} para ${item.system_name}`,
          item.reason,
          item.system_id,
          item.status === 'BREACHED' ? 'HIGH' : 'MEDIUM',
        );
        if (created) {
          alertsCreated += 1;
          notificationsCreated += 1;
        }
      }
    }
    audit('monitoring.check', 'monitoring', 'demo', 'SUCCESS', {
      checked: mockHealthSnapshots.length,
      alerts_created: alertsCreated,
      simulated: true,
    });
    return {
      generated_at: timestamp,
      mode: 'SIMULATED',
      simulated: true,
      checked: mockHealthSnapshots.length,
      alerts_created: alertsCreated,
      notifications_created: notificationsCreated,
      items: healthItems(),
      notes: ['Comprobación demo: solo API y base local se evalúan localmente; el resto es simulado o desconocido.'],
    };
  },

  listNotifications: async (filters) => {
    const term = filters.search?.trim().toLowerCase();
    const items = mockNotifications.filter(
      (notification) =>
        (!filters.status || notification.status === filters.status) &&
        (!filters.severity || notification.severity === filters.severity) &&
        (!filters.unread_only || notification.status === 'UNREAD') &&
        (!term || [notification.title, notification.message].some((value) => value.toLowerCase().includes(term))),
    );
    return paginate(items, filters);
  },
  markNotificationRead: async (id) => {
    const notification = mockNotifications.find((item) => item.id === id);
    if (!notification) notFound('notification', id);
    if (notification.status !== 'READ') {
      notification.status = 'READ';
      notification.read_at = nowIso();
      notification.updated_at = nowIso();
      audit('notification.read', 'notification', id);
    }
    return clone(notification);
  },

  listAuditEvents: async (filters) => {
    const term = filters.search?.trim().toLowerCase();
    const items = mockAudit.filter(
      (event) =>
        (!filters.action || event.action.toLowerCase().includes(filters.action.toLowerCase())) &&
        (!filters.entity_type || event.entity_type === filters.entity_type) &&
        (!filters.outcome || event.outcome === filters.outcome) &&
        (!filters.actor || event.actor.toLowerCase().includes(filters.actor.toLowerCase())) &&
        (!term || [event.action, event.entity_type, event.entity_id].some((value) => value.toLowerCase().includes(term))),
    );
    return paginate(items, filters);
  },
};
