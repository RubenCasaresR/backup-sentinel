"""Simulated RPO evidence reporting with explicit non-recoverable states."""
from sqlalchemy import select

from backend.app.core.time import as_utc, utcnow
from backend.app.models.entities import BackupArtifact, System
from backend.app.models.enums import (
    AuthenticityStatus,
    EncryptionStatus,
    ExecutionMode,
    RPOStatus,
    SystemStatus,
    VerificationStatus,
)
from backend.app.schemas.monitoring import RPOReport, RPOSystemRead

STATUS_ORDER = {
    RPOStatus.HEALTHY: 0,
    RPOStatus.AT_RISK: 1,
    RPOStatus.UNKNOWN: 2,
    RPOStatus.NO_BACKUP: 3,
    RPOStatus.BREACHED: 4,
}


class RPOMonitor:
    def __init__(self, session, settings):
        self.session = session
        self.settings = settings

    def _latest(self, system_id, recoverable):
        statement = select(BackupArtifact).where(BackupArtifact.system_id == system_id)
        if recoverable:
            statement = statement.where(
                BackupArtifact.execution_mode != ExecutionMode.LOCAL_LAB,
                BackupArtifact.encryption_status == EncryptionStatus.ENCRYPTED,
                BackupArtifact.authenticity_status == AuthenticityStatus.VERIFIED,
                BackupArtifact.verification_status == VerificationStatus.VERIFIED,
            )
        return self.session.scalar(statement.order_by(BackupArtifact.created_at.desc(), BackupArtifact.id).limit(1))

    def report(self, now=None):
        now = as_utc(now) or utcnow()
        systems = list(
            self.session.scalars(
                select(System).where(System.status == SystemStatus.ACTIVE).order_by(System.name)
            ).all()
        )
        items = []
        counts = {status: 0 for status in RPOStatus}
        threshold = self.settings.rpo_hours
        warning_boundary = threshold * 0.75
        for system in systems:
            received = self._latest(system.id, False)
            recoverable = self._latest(system.id, True)
            last_received = as_utc(received.created_at) if received else None
            last_verified = None
            if recoverable is not None:
                last_verified = as_utc(recoverable.last_verified_at or recoverable.created_at)
            age_hours = round((now - last_verified).total_seconds() / 3600, 2) if last_verified else None
            if received is None:
                status = RPOStatus.NO_BACKUP
                reason = 'No backup artifact has been registered as received.'
            elif recoverable is None:
                status = RPOStatus.UNKNOWN
                reason = 'Artifacts exist, but none is recoverable with verified integrity and authenticity.'
            elif age_hours > threshold:
                status = RPOStatus.BREACHED
                reason = f'The latest recoverable backup is {age_hours} hours old; the configured threshold is {threshold} hours.'
            elif age_hours > warning_boundary:
                status = RPOStatus.AT_RISK
                reason = f'The latest recoverable backup is approaching the {threshold}-hour threshold.'
            else:
                status = RPOStatus.HEALTHY
                reason = 'The latest recoverable backup is within the configured simulated RPO threshold.'
            counts[status] += 1
            items.append(
                RPOSystemRead(
                    system_id=system.id,
                    system_name=system.name,
                    criticality=system.criticality.value,
                    last_received_at=last_received,
                    last_verified_at=last_verified,
                    age_hours=age_hours,
                    status=status,
                    simulated=True,
                    reason=reason,
                )
            )
        overall = RPOStatus.UNKNOWN
        if systems:
            overall = max((item.status for item in items), key=lambda value: STATUS_ORDER[value])
        return RPOReport(
            generated_at=now,
            mode='SIMULATED',
            simulated=True,
            threshold_hours=threshold,
            overall_status=overall,
            systems_total=len(systems),
            healthy=counts[RPOStatus.HEALTHY],
            at_risk=counts[RPOStatus.AT_RISK],
            breached=counts[RPOStatus.BREACHED],
            no_backup=counts[RPOStatus.NO_BACKUP],
            unknown=counts[RPOStatus.UNKNOWN],
            items=items,
            notes=[
                'RPO is calculated from simulated administrative artifacts only.',
                'A received artifact is not recoverable until encryption, authenticity and integrity verification pass.',
                'This report does not prove real NEUBOX recovery capability or a guaranteed RTO.',
            ],
        )
