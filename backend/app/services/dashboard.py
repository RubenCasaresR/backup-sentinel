"""Dashboard aggregation. Every value is explicitly marked as simulated."""
from datetime import timedelta

from sqlalchemy import func, select

from backend.app.core.time import as_utc, utcnow
from backend.app.models.entities import (
    Alert,
    AuditEvent,
    BackupArtifact,
    BackupJob,
    RestoreRequest,
    StorageLocation,
    System,
)
from backend.app.models.enums import (
    AlertStatus,
    JobStatus,
    VerificationStatus,
)
from backend.app.repositories.admin import count_by
from backend.app.schemas.dashboard import (
    ActivityItem,
    BackupTrend,
    DashboardSummary,
    RecentExecution,
    StorageSummary,
    SystemWithoutRecentBackup,
)

PENDING_JOB_STATES = (
    JobStatus.REQUESTED,
    JobStatus.QUEUED,
    JobStatus.RUNNING,
    JobStatus.ENCRYPTING,
    JobStatus.TRANSFERRING,
    JobStatus.VERIFYING,
)


class DashboardService:
    def __init__(self, session, settings):
        self.session = session
        self.settings = settings

    def summary(self):
        now = utcnow()
        systems = list(self.session.scalars(select(System).order_by(System.name)).all())
        active_systems = [system for system in systems if system.status.value == 'ACTIVE']
        last_verified = dict(
            self.session.execute(
                select(BackupArtifact.system_id, func.max(BackupArtifact.created_at))
                .where(BackupArtifact.verification_status == VerificationStatus.VERIFIED)
                .group_by(BackupArtifact.system_id)
            ).all()
        )
        cutoff = now - timedelta(hours=self.settings.recent_backup_hours)
        without_recent = [
            SystemWithoutRecentBackup(
                id=system.id,
                name=system.name,
                last_verified_backup_at=as_utc(last_verified.get(system.id)),
            )
            for system in active_systems
            if last_verified.get(system.id) is None or as_utc(last_verified[system.id]) < cutoff
        ]
        pending_jobs = count_by(self.session, BackupJob, BackupJob.status.in_(PENDING_JOB_STATES))
        failed_jobs = count_by(self.session, BackupJob, BackupJob.status == JobStatus.FAILED)
        verified_backups = count_by(self.session, BackupArtifact, BackupArtifact.verification_status == VerificationStatus.VERIFIED)
        pending_verification = count_by(self.session, BackupArtifact, BackupArtifact.verification_status == VerificationStatus.PENDING)
        open_alerts = count_by(self.session, Alert, Alert.status == AlertStatus.OPEN)
        used_bytes = self.session.scalar(select(func.coalesce(func.sum(BackupArtifact.size_bytes), 0))) or 0
        verified_bytes = self.session.scalar(
            select(func.coalesce(func.sum(BackupArtifact.size_bytes), 0)).where(BackupArtifact.verification_status == VerificationStatus.VERIFIED)
        ) or 0
        locations = list(self.session.scalars(select(StorageLocation)).all())
        configured = [location.configured_capacity_bytes for location in locations if location.configured_capacity_bytes is not None]
        available = [location.available_bytes for location in locations if location.available_bytes is not None]
        storage = StorageSummary(
            used_bytes=used_bytes,
            verified_bytes=verified_bytes,
            configured_capacity_bytes=sum(configured) if configured else None,
            available_bytes=sum(available) if available else None,
            capacity_verified=bool(locations) and all(location.capacity_verified for location in locations),
            simulated=True,
            note='Storage capacity and availability are simulated placeholders; they have not been verified on NEUBOX or a disk.',
        )
        recent_rows = self.session.execute(
            select(BackupJob, System.name)
            .join(System, BackupJob.system_id == System.id)
            .order_by(BackupJob.requested_at.desc(), BackupJob.id)
            .limit(5)
        ).all()
        recent = [
            RecentExecution(
                id=job.id,
                system_id=job.system_id,
                system_name=system_name,
                job_type=job.job_type,
                status=job.status,
                requested_at=job.requested_at,
                finished_at=job.finished_at,
                execution_mode=job.execution_mode,
                is_demo=job.is_demo,
            )
            for job, system_name in recent_rows
        ]
        activity_rows = self.session.scalars(select(AuditEvent).order_by(AuditEvent.occurred_at.desc(), AuditEvent.id).limit(10)).all()
        activity = [
            ActivityItem(
                id=event.id,
                occurred_at=event.occurred_at,
                actor=event.actor,
                action=event.action,
                entity_type=event.entity_type,
                entity_id=event.entity_id,
                outcome=event.outcome,
                is_demo=event.is_demo,
            )
            for event in activity_rows
        ]
        start = (now - timedelta(days=6)).replace(hour=0, minute=0, second=0, microsecond=0)
        days = [(start + timedelta(days=offset)).date() for offset in range(7)]
        trend = {day: {'completed_jobs': 0, 'artifacts_created': 0} for day in days}
        completed = self.session.scalars(
            select(BackupJob).where(BackupJob.status == JobStatus.COMPLETED, BackupJob.finished_at >= start)
        ).all()
        for job in completed:
            day = as_utc(job.finished_at).date()
            if day in trend:
                trend[day]['completed_jobs'] += 1
        created = self.session.scalars(select(BackupArtifact).where(BackupArtifact.created_at >= start)).all()
        for artifact in created:
            day = as_utc(artifact.created_at).date()
            if day in trend:
                trend[day]['artifacts_created'] += 1
        tendencies = [
            BackupTrend(day=day, completed_jobs=trend[day]['completed_jobs'], artifacts_created=trend[day]['artifacts_created'])
            for day in days
        ]
        platform_status = 'ATTENTION_REQUIRED' if (failed_jobs or open_alerts) else ('EMPTY' if not systems else 'SIMULATED_HEALTHY')
        demo_records = {
            'systems': count_by(self.session, System, System.is_demo.is_(True)),
            'jobs': count_by(self.session, BackupJob, BackupJob.is_demo.is_(True)),
            'artifacts': count_by(self.session, BackupArtifact, BackupArtifact.is_demo.is_(True)),
            'restores': count_by(self.session, RestoreRequest, RestoreRequest.is_demo.is_(True)),
        }
        real_records = {
            'systems': count_by(self.session, System, System.is_demo.is_(False)),
            'jobs': count_by(self.session, BackupJob, BackupJob.is_demo.is_(False)),
            'artifacts': count_by(self.session, BackupArtifact, BackupArtifact.is_demo.is_(False)),
            'restores': count_by(self.session, RestoreRequest, RestoreRequest.is_demo.is_(False)),
        }
        return DashboardSummary(
            generated_at=now,
            mode='SIMULATED',
            simulated=True,
            systems_total=len(systems),
            systems_active=len(active_systems),
            systems_without_recent_backup_count=len(without_recent),
            systems_without_recent_backup=without_recent,
            pending_jobs=pending_jobs,
            failed_jobs=failed_jobs,
            verified_backups=verified_backups,
            pending_verification=pending_verification,
            open_alerts=open_alerts,
            storage=storage,
            recent_executions=recent,
            activity=activity,
            trends=tendencies,
            platform_status=platform_status,
            demo_records=demo_records,
            real_records=real_records,
            notes=[
                'All dashboard metrics are simulated development data.',
                'NEUBOX availability, capacity and account status have not been verified.',
                'Real backup, transfer and restore engines are disabled.',
            ],
        )
