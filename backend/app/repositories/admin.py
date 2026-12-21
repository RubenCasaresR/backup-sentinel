"""Repositories for administrative entities."""
from typing import ClassVar

from sqlalchemy import func, select

from backend.app.models.entities import (
    Agent,
    Alert,
    AuditEvent,
    BackupArtifact,
    BackupCopy,
    BackupJob,
    BackupPolicy,
    BackupSchedule,
    ComponentHealthSnapshot,
    HostingAccount,
    JobQueueItem,
    Notification,
    RestoreRequest,
    ScheduleOccurrence,
    StorageCapacitySnapshot,
    StorageLocation,
    StorageReconciliationReport,
    System,
)
from backend.app.models.enums import NotificationStatus
from backend.app.repositories.base import BaseRepository


class HostingAccountRepository(BaseRepository):
    model = HostingAccount
    sortable: ClassVar[dict] = {
        'name': HostingAccount.name,
        'provider': HostingAccount.provider,
        'status': HostingAccount.status,
        'created_at': HostingAccount.created_at,
        'last_checked_at': HostingAccount.last_checked_at,
    }

    def list(self, params, status=None, provider=None):
        statement = select(HostingAccount)
        if status is not None:
            statement = statement.where(HostingAccount.status == status)
        if provider:
            statement = statement.where(HostingAccount.provider == provider)
        clause = self.search_clause((HostingAccount.name, HostingAccount.host, HostingAccount.provider), params.search)
        if clause is not None:
            statement = statement.where(clause)
        return self.paginate(statement, params, self.sortable, 'created_at')


class SystemRepository(BaseRepository):
    model = System
    sortable: ClassVar[dict] = {
        'name': System.name,
        'domain': System.domain,
        'status': System.status,
        'criticality': System.criticality,
        'created_at': System.created_at,
    }

    def list(self, params, account_id=None, status=None, criticality=None, system_type=None):
        statement = select(System)
        if account_id is not None:
            statement = statement.where(System.hosting_account_id == account_id)
        if status is not None:
            statement = statement.where(System.status == status)
        if criticality is not None:
            statement = statement.where(System.criticality == criticality)
        if system_type is not None:
            statement = statement.where(System.system_type == system_type)
        clause = self.search_clause((System.name, System.domain, System.description), params.search)
        if clause is not None:
            statement = statement.where(clause)
        return self.paginate(statement, params, self.sortable, 'created_at')


class AgentRepository(BaseRepository):
    model = Agent
    sortable: ClassVar[dict] = {
        'name': Agent.name,
        'status': Agent.status,
        'last_communication_at': Agent.last_communication_at,
        'created_at': Agent.created_at,
    }

    def list(self, params, account_id=None, status=None):
        statement = select(Agent)
        if account_id is not None:
            statement = statement.where(Agent.hosting_account_id == account_id)
        if status is not None:
            statement = statement.where(Agent.status == status)
        clause = self.search_clause((Agent.name, Agent.version), params.search)
        if clause is not None:
            statement = statement.where(clause)
        return self.paginate(statement, params, self.sortable, 'name')


class BackupPolicyRepository(BaseRepository):
    model = BackupPolicy
    sortable: ClassVar[dict] = {
        'name': BackupPolicy.name,
        'created_at': BackupPolicy.created_at,
        'frequency': BackupPolicy.frequency,
    }

    def list(self, params, system_id=None, enabled=None, frequency=None):
        statement = select(BackupPolicy)
        if system_id is not None:
            statement = statement.where(BackupPolicy.system_id == system_id)
        if enabled is not None:
            statement = statement.where(BackupPolicy.enabled == enabled)
        if frequency is not None:
            statement = statement.where(BackupPolicy.frequency == frequency)
        clause = self.search_clause((BackupPolicy.name,), params.search)
        if clause is not None:
            statement = statement.where(clause)
        return self.paginate(statement, params, self.sortable, 'created_at')


class BackupJobRepository(BaseRepository):
    model = BackupJob
    sortable: ClassVar[dict] = {
        'requested_at': BackupJob.requested_at,
        'status': BackupJob.status,
        'priority': BackupJob.priority,
        'created_at': BackupJob.created_at,
        'finished_at': BackupJob.finished_at,
    }

    def list(self, params, system_id=None, status=None, job_type=None):
        statement = select(BackupJob)
        if system_id is not None:
            statement = statement.where(BackupJob.system_id == system_id)
        if status is not None:
            statement = statement.where(BackupJob.status == status)
        if job_type is not None:
            statement = statement.where(BackupJob.job_type == job_type)
        clause = self.search_clause((BackupJob.result,), params.search)
        if clause is not None:
            statement = statement.where(clause)
        return self.paginate(statement, params, self.sortable, 'requested_at')


class BackupArtifactRepository(BaseRepository):
    model = BackupArtifact
    sortable: ClassVar[dict] = {
        'created_at': BackupArtifact.created_at,
        'size_bytes': BackupArtifact.size_bytes,
        'verification_status': BackupArtifact.verification_status,
        'last_verified_at': BackupArtifact.last_verified_at,
    }

    def list(
        self, params, system_id=None, verification_status=None, authenticity_status=None, encryption_status=None,
        storage_location_id=None, catalog_status=None, recovery_status=None, backup_type=None, is_pinned=None,
    ):
        statement = select(BackupArtifact)
        if system_id is not None:
            statement = statement.where(BackupArtifact.system_id == system_id)
        if verification_status is not None:
            statement = statement.where(BackupArtifact.verification_status == verification_status)
        if authenticity_status is not None:
            statement = statement.where(BackupArtifact.authenticity_status == authenticity_status)
        if encryption_status is not None:
            statement = statement.where(BackupArtifact.encryption_status == encryption_status)
        if storage_location_id is not None:
            statement = statement.where(BackupArtifact.storage_location_id == storage_location_id)
        if catalog_status is not None:
            statement = statement.where(BackupArtifact.catalog_status == catalog_status)
        if recovery_status is not None:
            statement = statement.where(BackupArtifact.recovery_status == recovery_status)
        if backup_type is not None:
            statement = statement.where(BackupArtifact.backup_type == backup_type)
        if is_pinned is not None:
            statement = statement.where(BackupArtifact.is_pinned == is_pinned)
        clause = self.search_clause(
            (BackupArtifact.sha256, BackupArtifact.storage_reference, BackupArtifact.key_id, BackupArtifact.agent_identity),
            params.search,
        )
        if clause is not None:
            statement = statement.where(clause)
        return self.paginate(statement, params, self.sortable, 'created_at')


class RestoreRequestRepository(BaseRepository):
    model = RestoreRequest
    sortable: ClassVar[dict] = {
        'requested_at': RestoreRequest.requested_at,
        'status': RestoreRequest.status,
        'created_at': RestoreRequest.created_at,
    }

    def list(self, params, status=None, artifact_id=None):
        statement = select(RestoreRequest)
        if status is not None:
            statement = statement.where(RestoreRequest.status == status)
        if artifact_id is not None:
            statement = statement.where(RestoreRequest.backup_artifact_id == artifact_id)
        clause = self.search_clause((RestoreRequest.authorized_destination, RestoreRequest.result), params.search)
        if clause is not None:
            statement = statement.where(clause)
        return self.paginate(statement, params, self.sortable, 'requested_at')


class StorageLocationRepository(BaseRepository):
    model = StorageLocation
    sortable: ClassVar[dict] = {
        'name': StorageLocation.name,
        'created_at': StorageLocation.created_at,
        'status': StorageLocation.status,
    }

    def list(self, params, storage_type=None, status=None, is_primary=None, root_alias=None):
        statement = select(StorageLocation)
        if storage_type is not None:
            statement = statement.where(StorageLocation.storage_type == storage_type)
        if status is not None:
            statement = statement.where(StorageLocation.status == status)
        if is_primary is not None:
            statement = statement.where(StorageLocation.is_primary == is_primary)
        if root_alias:
            statement = statement.where(StorageLocation.root_alias == root_alias)
        clause = self.search_clause((StorageLocation.name, StorageLocation.location_reference), params.search)
        if clause is not None:
            statement = statement.where(clause)
        return self.paginate(statement, params, self.sortable, 'name')


class BackupCopyRepository(BaseRepository):
    model = BackupCopy
    sortable: ClassVar[dict] = {
        'created_at': BackupCopy.created_at,
        'status': BackupCopy.status,
        'verified_at': BackupCopy.verified_at,
    }

    def list(self, params, artifact_id=None, storage_location_id=None, status=None):
        statement = select(BackupCopy)
        if artifact_id is not None:
            statement = statement.where(BackupCopy.artifact_id == artifact_id)
        if storage_location_id is not None:
            statement = statement.where(BackupCopy.storage_location_id == storage_location_id)
        if status is not None:
            statement = statement.where(BackupCopy.status == status)
        clause = self.search_clause((BackupCopy.storage_reference, BackupCopy.sha256), params.search)
        if clause is not None:
            statement = statement.where(clause)
        return self.paginate(statement, params, self.sortable, 'created_at')


class ReconciliationReportRepository(BaseRepository):
    model = StorageReconciliationReport
    sortable: ClassVar[dict] = {
        'created_at': StorageReconciliationReport.created_at,
        'status': StorageReconciliationReport.status,
    }

    def list(self, params, storage_location_id=None, status=None):
        statement = select(StorageReconciliationReport)
        if storage_location_id is not None:
            statement = statement.where(StorageReconciliationReport.storage_location_id == storage_location_id)
        if status is not None:
            statement = statement.where(StorageReconciliationReport.status == status)
        return self.paginate(statement, params, self.sortable, 'created_at')


class CapacitySnapshotRepository(BaseRepository):
    model = StorageCapacitySnapshot


class AlertRepository(BaseRepository):
    model = Alert
    sortable: ClassVar[dict] = {
        'created_at': Alert.created_at,
        'severity': Alert.severity,
        'status': Alert.status,
    }

    def list(self, params, status=None, severity=None, system_id=None):
        statement = select(Alert)
        if status is not None:
            statement = statement.where(Alert.status == status)
        if severity is not None:
            statement = statement.where(Alert.severity == severity)
        if system_id is not None:
            statement = statement.where(Alert.system_id == system_id)
        clause = self.search_clause((Alert.title, Alert.message, Alert.category), params.search)
        if clause is not None:
            statement = statement.where(clause)
        return self.paginate(statement, params, self.sortable, 'created_at')


class AuditEventRepository(BaseRepository):
    model = AuditEvent
    sortable: ClassVar[dict] = {
        'occurred_at': AuditEvent.occurred_at,
        'action': AuditEvent.action,
        'outcome': AuditEvent.outcome,
    }

    def list(self, params, action=None, entity_type=None, outcome=None, actor=None):
        statement = select(AuditEvent)
        if action:
            statement = statement.where(AuditEvent.action == action)
        if entity_type:
            statement = statement.where(AuditEvent.entity_type == entity_type)
        if outcome is not None:
            statement = statement.where(AuditEvent.outcome == outcome)
        if actor:
            statement = statement.where(AuditEvent.actor == actor)
        clause = self.search_clause((AuditEvent.action, AuditEvent.entity_type, AuditEvent.entity_id), params.search)
        if clause is not None:
            statement = statement.where(clause)
        return self.paginate(statement, params, self.sortable, 'occurred_at')


class ScheduleRepository(BaseRepository):
    model = BackupSchedule
    sortable: ClassVar[dict] = {
        'name': BackupSchedule.name,
        'created_at': BackupSchedule.created_at,
        'next_run_at': BackupSchedule.next_run_at,
        'last_run_at': BackupSchedule.last_run_at,
        'priority': BackupSchedule.priority,
        'enabled': BackupSchedule.enabled,
    }

    def list(self, params, system_id=None, enabled=None, kind=None):
        statement = select(BackupSchedule)
        if system_id is not None:
            statement = statement.where(BackupSchedule.system_id == system_id)
        if enabled is not None:
            statement = statement.where(BackupSchedule.enabled == enabled)
        if kind is not None:
            statement = statement.where(BackupSchedule.kind == kind)
        clause = self.search_clause((BackupSchedule.name,), params.search)
        if clause is not None:
            statement = statement.where(clause)
        return self.paginate(statement, params, self.sortable, 'created_at')


class OccurrenceRepository(BaseRepository):
    model = ScheduleOccurrence
    sortable: ClassVar[dict] = {
        'created_at': ScheduleOccurrence.created_at,
        'scheduled_for': ScheduleOccurrence.scheduled_for,
        'status': ScheduleOccurrence.status,
    }


class QueueRepository(BaseRepository):
    model = JobQueueItem
    sortable: ClassVar[dict] = {
        'created_at': JobQueueItem.created_at,
        'available_at': JobQueueItem.available_at,
        'priority': JobQueueItem.priority,
        'status': JobQueueItem.status,
    }

    def list(self, params, status=None, task_type=None, system_id=None):
        statement = select(JobQueueItem)
        if status is not None:
            statement = statement.where(JobQueueItem.status == status)
        if task_type is not None:
            statement = statement.where(JobQueueItem.task_type == task_type)
        if system_id is not None:
            statement = statement.where(JobQueueItem.system_id == system_id)
        clause = self.search_clause((JobQueueItem.idempotency_key, JobQueueItem.last_error), params.search)
        if clause is not None:
            statement = statement.where(clause)
        return self.paginate(statement, params, self.sortable, 'created_at')


class HealthSnapshotRepository(BaseRepository):
    model = ComponentHealthSnapshot


class NotificationRepository(BaseRepository):
    model = Notification
    sortable: ClassVar[dict] = {
        'created_at': Notification.created_at,
        'severity': Notification.severity,
        'status': Notification.status,
    }

    def list(self, params, status=None, severity=None, unread_only=False):
        statement = select(Notification)
        if status is not None:
            statement = statement.where(Notification.status == status)
        if severity is not None:
            statement = statement.where(Notification.severity == severity)
        if unread_only:
            statement = statement.where(Notification.status == NotificationStatus.UNREAD)
        clause = self.search_clause((Notification.title, Notification.message), params.search)
        if clause is not None:
            statement = statement.where(clause)
        return self.paginate(statement, params, self.sortable, 'created_at')


def primary_storage(session):
    return session.scalar(select(StorageLocation).where(StorageLocation.is_primary.is_(True)).order_by(StorageLocation.created_at))


def count_by(session, model, *conditions):
    return session.scalar(select(func.count()).select_from(model).where(*conditions)) or 0
