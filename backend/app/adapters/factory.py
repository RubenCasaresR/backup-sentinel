"""Adapter construction. REAL mode is deliberately unavailable."""
from dataclasses import dataclass

from backend.app.adapters.simulated import (
    SimulatedBackupEngine,
    SimulatedRestoreEngine,
    SimulatedStorageEngine,
    SimulatedTransferEngine,
    SimulatedVerificationEngine,
)
from backend.app.models.enums import ExecutionMode


class RealAdaptersDisabled(RuntimeError):
    pass


@dataclass(frozen=True)
class AdapterBundle:
    backup: object
    transfer: object
    storage: object
    verification: object
    restore: object
    mode: ExecutionMode


def build_adapters(mode=ExecutionMode.SIMULATED):
    if mode is not ExecutionMode.SIMULATED:
        raise RealAdaptersDisabled('Real engine adapters are disabled in Phase 3')
    return AdapterBundle(
        backup=SimulatedBackupEngine(),
        transfer=SimulatedTransferEngine(),
        storage=SimulatedStorageEngine(),
        verification=SimulatedVerificationEngine(),
        restore=SimulatedRestoreEngine(),
        mode=ExecutionMode.SIMULATED,
    )
