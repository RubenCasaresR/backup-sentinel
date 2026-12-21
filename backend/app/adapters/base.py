"""Engine interfaces. Phase 3 only supplies simulated implementations."""
from abc import ABC, abstractmethod
from dataclasses import dataclass

from backend.app.models.enums import ExecutionMode


@dataclass(frozen=True)
class EngineResult:
    mode: ExecutionMode
    provenance: str
    ok: bool
    reason: str | None = None


@dataclass(frozen=True)
class BackupPlan(EngineResult):
    size_bytes: int = 0
    sha256: str = ''
    key_id: str = ''
    manifest_version: str = '1'
    storage_reference: str = ''


@dataclass(frozen=True)
class TransferPlan(EngineResult):
    bytes_transferred: int = 0


@dataclass(frozen=True)
class VerificationPlan(EngineResult):
    encrypted: bool = False
    authentic: bool = False
    verified: bool = False


@dataclass(frozen=True)
class RestorePlan(EngineResult):
    report_reference: str = ''


class BackupEngine(ABC):
    @abstractmethod
    def plan(self, system_id, job_id, size_bytes):
        raise NotImplementedError


class TransferEngine(ABC):
    @abstractmethod
    def transfer(self, system_id, job_id, size_bytes):
        raise NotImplementedError


class StorageEngine(ABC):
    @abstractmethod
    def inspect(self, location_reference, configured_bytes, available_bytes):
        raise NotImplementedError


class VerificationEngine(ABC):
    @abstractmethod
    def verify(self, system_id, job_id, sha256):
        raise NotImplementedError


class RestoreEngine(ABC):
    @abstractmethod
    def restore(self, artifact_id, destination):
        raise NotImplementedError
