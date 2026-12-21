"""Isolated Phase 10.3 NEUBOX receiver and recovery workspace."""
from __future__ import annotations

from pathlib import Path

from backend.app.lab.recovery_workspace import Phase91RecoveryWorkspace
from backend.app.lab.workspace import REPO_ROOT, LabError
from backend.app.models.enums import SystemType

DEFAULT_NEUBOX_ROOT = REPO_ROOT / '.lab' / 'neubox'


class NeuboxLabWorkspace(Phase91RecoveryWorkspace):
    account_name = 'Laboratorio receptor NEUBOX'
    credentials_reference = 'local-lab://neubox-metadata-only'
    system_name = 'Sistema ficticio receptor NEUBOX'
    system_domain = 'neubox.lab.invalid'
    system_description = 'Sistema ficticio, local y aislado para recepcion y restauracion NEUBOX.'
    storage_name = 'Repositorio local NEUBOX'
    root_alias = 'neubox'
    agent_name = 'local-lab/neubox'
    agent_version = '0.1.0'
    system_type = SystemType.APPLICATION
    authorized_directories = ()

    def __init__(self, root=None, limits=None, hold_path=None):
        super().__init__(
            root=Path(root) if root is not None else DEFAULT_NEUBOX_ROOT,
            limits=limits,
            hold_path=hold_path,
        )

    @classmethod
    def from_environment(cls, root=None):
        configured = root or str(DEFAULT_NEUBOX_ROOT)
        candidate = Path(configured).expanduser().absolute()
        lab_parent = (REPO_ROOT / '.lab').resolve()
        resolved = candidate.resolve()
        if resolved.parent != lab_parent or not resolved.name.startswith('neubox'):
            raise LabError(
                'unsafe_lab_root',
                'The NEUBOX root must be a direct neubox directory under the repository .lab directory',
            )
        return cls(resolved)

    @property
    def phase(self):
        return '10.3'

    @property
    def trust_metadata(self):
        return self.keys / 'neubox-trust.json'

    @property
    def recovery_key(self):
        return self.receiver_keys / 'recovery.x25519'

    @property
    def packages(self):
        return self.repository / 'packages'

    @property
    def acks(self):
        return self.repository / 'acks'

    def ensure_layout(self):
        super().ensure_layout()
        self._ensure_private_dir(self.restored / 'restore')
        return self


def workspace_for_cli(root=None):
    return NeuboxLabWorkspace.from_environment(root)
