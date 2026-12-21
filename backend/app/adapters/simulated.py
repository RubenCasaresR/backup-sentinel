"""Deterministic development adapters. They never read files, run commands or
touch the network, and their results are explicitly marked SIMULATED."""
import hashlib

from backend.app.adapters.base import (
    BackupEngine,
    BackupPlan,
    RestoreEngine,
    RestorePlan,
    StorageEngine,
    TransferEngine,
    TransferPlan,
    VerificationEngine,
    VerificationPlan,
)
from backend.app.models.enums import ExecutionMode


class SimulatedBackupEngine(BackupEngine):
    def plan(self, system_id, job_id, size_bytes):
        digest = hashlib.sha256(f'simulated-artifact:{system_id}:{job_id}:{size_bytes}'.encode()).hexdigest()
        return BackupPlan(
            mode=ExecutionMode.SIMULATED,
            provenance='simulated',
            ok=True,
            size_bytes=size_bytes,
            sha256=digest,
            key_id=f'demo-age-key-{str(system_id)[:8]}',
            manifest_version='1',
            storage_reference=f'admin-simulated/{system_id}/{job_id}.age',
        )


class SimulatedTransferEngine(TransferEngine):
    def transfer(self, system_id, job_id, size_bytes):
        return TransferPlan(
            mode=ExecutionMode.SIMULATED,
            provenance='simulated',
            ok=True,
            bytes_transferred=size_bytes,
        )


class SimulatedStorageEngine(StorageEngine):
    def inspect(self, location_reference, configured_bytes, available_bytes):
        return {
            'mode': ExecutionMode.SIMULATED,
            'provenance': 'simulated',
            'location_reference': location_reference,
            'capacity_verified': False,
            'configured_bytes': configured_bytes,
            'available_bytes': available_bytes,
        }


class SimulatedVerificationEngine(VerificationEngine):
    def verify(self, system_id, job_id, sha256):
        return VerificationPlan(
            mode=ExecutionMode.SIMULATED,
            provenance='simulated',
            ok=True,
            encrypted=True,
            authentic=True,
            verified=True,
        )


class SimulatedRestoreEngine(RestoreEngine):
    def restore(self, artifact_id, destination):
        return RestorePlan(
            mode=ExecutionMode.SIMULATED,
            provenance='simulated',
            ok=True,
            report_reference=f'simulated-restore-reports/{artifact_id}.json',
        )
