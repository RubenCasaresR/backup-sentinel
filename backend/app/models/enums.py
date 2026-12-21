"""Stable enumerations shared by models, schemas, services and adapters."""
from enum import Enum


class StringEnum(str, Enum):
    def __str__(self):
        return self.value


class AccountStatus(StringEnum):
    ACTIVE = 'ACTIVE'
    DISABLED = 'DISABLED'
    UNVERIFIED = 'UNVERIFIED'
    ERROR = 'ERROR'


class SystemStatus(StringEnum):
    ACTIVE = 'ACTIVE'
    PAUSED = 'PAUSED'
    DISABLED = 'DISABLED'


class AgentStatus(StringEnum):
    ONLINE = 'ONLINE'
    STALE = 'STALE'
    OFFLINE = 'OFFLINE'
    DISABLED = 'DISABLED'


class Criticality(StringEnum):
    LOW = 'LOW'
    MEDIUM = 'MEDIUM'
    HIGH = 'HIGH'
    CRITICAL = 'CRITICAL'


class SystemType(StringEnum):
    WEBSITE = 'WEBSITE'
    APPLICATION = 'APPLICATION'
    DATABASE = 'DATABASE'
    MIXED = 'MIXED'


class ConnectionProtocol(StringEnum):
    FTPS = 'FTPS'
    SFTP = 'SFTP'
    HTTPS = 'HTTPS'


class ExecutionMode(StringEnum):
    SIMULATED = 'SIMULATED'
    LOCAL_LAB = 'LOCAL_LAB'
    PILOT = 'PILOT'
    REAL = 'REAL'


class JobType(StringEnum):
    FULL = 'FULL'
    FILES = 'FILES'
    DATABASE = 'DATABASE'


class JobStatus(StringEnum):
    REQUESTED = 'REQUESTED'
    QUEUED = 'QUEUED'
    RUNNING = 'RUNNING'
    ENCRYPTING = 'ENCRYPTING'
    TRANSFERRING = 'TRANSFERRING'
    VERIFYING = 'VERIFYING'
    COMPLETED = 'COMPLETED'
    FAILED = 'FAILED'
    CANCELLED = 'CANCELLED'
    BLOCKED = 'BLOCKED'


class EncryptionStatus(StringEnum):
    ENCRYPTED = 'ENCRYPTED'
    NOT_ENCRYPTED = 'NOT_ENCRYPTED'
    PENDING = 'PENDING'
    FAILED = 'FAILED'


class AuthenticityStatus(StringEnum):
    VERIFIED = 'VERIFIED'
    PENDING = 'PENDING'
    FAILED = 'FAILED'
    UNKNOWN = 'UNKNOWN'


class VerificationStatus(StringEnum):
    VERIFIED = 'VERIFIED'
    PENDING = 'PENDING'
    FAILED = 'FAILED'


class StorageType(StringEnum):
    LOCAL = 'LOCAL'
    EXTERNAL = 'EXTERNAL'
    NAS = 'NAS'
    HDD = 'HDD'
    SSD = 'SSD'
    WINDOWS_DIRECTORY = 'WINDOWS_DIRECTORY'


class StorageStatus(StringEnum):
    AVAILABLE = 'AVAILABLE'
    OFFLINE = 'OFFLINE'
    READ_ONLY = 'READ_ONLY'
    LOW_SPACE = 'LOW_SPACE'
    FULL = 'FULL'
    UNVERIFIED = 'UNVERIFIED'
    ERROR = 'ERROR'
    # Phase 3 values are retained so existing administrative rows remain readable.
    ACTIVE = 'ACTIVE'
    DEGRADED = 'DEGRADED'
    UNAVAILABLE = 'UNAVAILABLE'
    DISABLED = 'DISABLED'


class CatalogStatus(StringEnum):
    CATALOGED = 'CATALOGED'
    RECEIVED = 'RECEIVED'
    AUTHENTICATED = 'AUTHENTICATED'
    VERIFIED = 'VERIFIED'
    RESTORED = 'RESTORED'
    INVALID = 'INVALID'
    MISSING = 'MISSING'


class RecoveryStatus(StringEnum):
    NOT_REQUESTED = 'NOT_REQUESTED'
    REQUESTED = 'REQUESTED'
    COMPLETED = 'COMPLETED'
    FAILED = 'FAILED'
    BLOCKED = 'BLOCKED'


class CopyStatus(StringEnum):
    PENDING = 'PENDING'
    COPYING = 'COPYING'
    VERIFIED = 'VERIFIED'
    FAILED = 'FAILED'
    MISSING = 'MISSING'


class CapacitySource(StringEnum):
    MEASURED = 'MEASURED'
    SIMULATED = 'SIMULATED'
    CONFIGURED = 'CONFIGURED'


class ReconciliationStatus(StringEnum):
    COMPLETED = 'COMPLETED'
    PARTIAL = 'PARTIAL'
    FAILED = 'FAILED'


class StorageHealthScenario(StringEnum):
    CONNECTED = 'connected'
    DISCONNECTED = 'disconnected'
    READ_ONLY = 'read_only'
    FULL = 'full'
    WRONG_DEVICE = 'wrong_device'
    MOUNTPOINT_WITHOUT_DEVICE = 'mountpoint_without_device'


class Frequency(StringEnum):
    HOURLY = 'HOURLY'
    DAILY = 'DAILY'
    WEEKLY = 'WEEKLY'
    MONTHLY = 'MONTHLY'


class RestoreStatus(StringEnum):
    REQUESTED = 'REQUESTED'
    VALIDATING = 'VALIDATING'
    READY = 'READY'
    RUNNING = 'RUNNING'
    COMPLETED = 'COMPLETED'
    FAILED = 'FAILED'
    REJECTED = 'REJECTED'
    BLOCKED = 'BLOCKED'
    CANCELLED = 'CANCELLED'


class RestoreVerification(StringEnum):
    PENDING = 'PENDING'
    VERIFIED = 'VERIFIED'
    FAILED = 'FAILED'
    BLOCKED = 'BLOCKED'


class AlertSeverity(StringEnum):
    INFO = 'INFO'
    LOW = 'LOW'
    MEDIUM = 'MEDIUM'
    HIGH = 'HIGH'
    CRITICAL = 'CRITICAL'


class AlertStatus(StringEnum):
    OPEN = 'OPEN'
    ACKNOWLEDGED = 'ACKNOWLEDGED'
    RESOLVED = 'RESOLVED'


class AuditOutcome(StringEnum):
    SUCCESS = 'SUCCESS'
    FAILURE = 'FAILURE'
    DENIED = 'DENIED'


class SimulationScenario(StringEnum):
    SUCCESS = 'success'
    FAILURE = 'failure'
    INCOMPLETE = 'incomplete'
    BLOCKED = 'blocked'


class ScheduleKind(StringEnum):
    DAILY = 'DAILY'
    WEEKLY = 'WEEKLY'
    MONTHLY = 'MONTHLY'
    INTERVAL = 'INTERVAL'
    MANUAL = 'MANUAL'


class AutomationTaskType(StringEnum):
    BACKUP_FULL = 'BACKUP_FULL'
    BACKUP_FILES = 'BACKUP_FILES'
    BACKUP_DATABASE = 'BACKUP_DATABASE'
    DETECT_CHANGES = 'DETECT_CHANGES'
    DOWNLOAD_BACKUP = 'DOWNLOAD_BACKUP'
    VERIFY_BACKUP = 'VERIFY_BACKUP'
    RECONCILE_STORAGE = 'RECONCILE_STORAGE'
    CAPACITY_CHECK = 'CAPACITY_CHECK'
    RETENTION_SIMULATION = 'RETENTION_SIMULATION'
    COPY_TO_SECONDARY = 'COPY_TO_SECONDARY'
    AGENT_CHECK = 'AGENT_CHECK'


class ScheduleOccurrenceStatus(StringEnum):
    PENDING = 'PENDING'
    QUEUED = 'QUEUED'
    RUNNING = 'RUNNING'
    COMPLETED = 'COMPLETED'
    FAILED = 'FAILED'
    SKIPPED = 'SKIPPED'
    MISSED = 'MISSED'
    CANCELLED = 'CANCELLED'


class QueueJobStatus(StringEnum):
    QUEUED = 'QUEUED'
    RUNNING = 'RUNNING'
    COMPLETED = 'COMPLETED'
    FAILED = 'FAILED'
    CANCELLED = 'CANCELLED'
    DEAD_LETTER = 'DEAD_LETTER'


class ComponentKind(StringEnum):
    API = 'API'
    DATABASE = 'DATABASE'
    SCHEDULER = 'SCHEDULER'
    QUEUE = 'QUEUE'
    BACKUP_ENGINE = 'BACKUP_ENGINE'
    TRANSFER_ENGINE = 'TRANSFER_ENGINE'
    VERIFICATION_ENGINE = 'VERIFICATION_ENGINE'
    RESTORE_ENGINE = 'RESTORE_ENGINE'
    PRIMARY_STORAGE = 'PRIMARY_STORAGE'
    SECONDARY_STORAGE = 'SECONDARY_STORAGE'
    AGENT = 'AGENT'
    NEUBOX = 'NEUBOX'
    RESTORE_VERIFICATION = 'RESTORE_VERIFICATION'


class ComponentHealth(StringEnum):
    HEALTHY = 'HEALTHY'
    DEGRADED = 'DEGRADED'
    UNAVAILABLE = 'UNAVAILABLE'
    UNKNOWN = 'UNKNOWN'
    DISABLED = 'DISABLED'
    SIMULATED = 'SIMULATED'


class RPOStatus(StringEnum):
    UNKNOWN = 'UNKNOWN'
    HEALTHY = 'HEALTHY'
    AT_RISK = 'AT_RISK'
    BREACHED = 'BREACHED'
    NO_BACKUP = 'NO_BACKUP'


class NotificationStatus(StringEnum):
    UNREAD = 'UNREAD'
    READ = 'READ'


class UserStatus(StringEnum):
    ACTIVE = 'ACTIVE'
    DISABLED = 'DISABLED'
    LOCKED = 'LOCKED'
    PENDING_PASSWORD_CHANGE = 'PENDING_PASSWORD_CHANGE'


class SessionStatus(StringEnum):
    ACTIVE = 'ACTIVE'
    REVOKED = 'REVOKED'
    EXPIRED = 'EXPIRED'


class ApprovalStatus(StringEnum):
    PENDING = 'PENDING'
    APPROVED = 'APPROVED'
    REJECTED = 'REJECTED'
    EXPIRED = 'EXPIRED'
    CANCELLED = 'CANCELLED'


class ApprovalDecision(StringEnum):
    APPROVE = 'APPROVE'
    REJECT = 'REJECT'


class SensitiveOperation(StringEnum):
    RESTORE_REAL = 'RESTORE_REAL'
    DELETE_BACKUP = 'DELETE_BACKUP'
    REMOTE_CLEANUP = 'REMOTE_CLEANUP'
    RETENTION_EXECUTE = 'RETENTION_EXECUTE'
    REPLICATE_REAL = 'REPLICATE_REAL'
    NEUBOX_CONNECT = 'NEUBOX_CONNECT'
    EXECUTE_COMMAND = 'EXECUTE_COMMAND'
    MODIFY_CREDENTIALS = 'MODIFY_CREDENTIALS'
    ENABLE_REAL_ENGINE = 'ENABLE_REAL_ENGINE'
