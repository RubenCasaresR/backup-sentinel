"""Isolated Phase 9.1 workspace for physical recovery from encrypted evidence."""
from __future__ import annotations

from pathlib import Path

from backend.app.lab.workspace import REPO_ROOT, LabError, LabLimits, LabWorkspace

DEFAULT_PHASE91_ROOT = REPO_ROOT / '.lab' / 'phase91'


class Phase91RecoveryWorkspace(LabWorkspace):
    """A recovery-only laboratory with no source fixture and no origin access."""

    account_name = 'Laboratorio de recuperacion Fase 9.1'
    credentials_reference = 'local-lab://phase91-recovery-metadata-only'
    system_name = 'Sistema ficticio de recuperacion Fase 9.1'
    system_domain = 'phase91.lab.invalid'
    system_description = 'Sistema ficticio, local y aislado para recuperacion fisica de Fase 9.1.'
    storage_name = 'Repositorio de recuperacion local Fase 9.1'
    root_alias = 'phase91'
    agent_name = 'local-lab/9.1'
    agent_version = '8.3'

    def __init__(self, root=None, limits=None, hold_path=None):
        super().__init__(
            root=Path(root) if root is not None else DEFAULT_PHASE91_ROOT,
            limits=limits or LabLimits(),
            hold_path=hold_path if hold_path is not None else self.hold_path,
        )

    @classmethod
    def from_environment(cls, root=None):
        configured = root or str(DEFAULT_PHASE91_ROOT)
        candidate = Path(configured).expanduser().absolute()
        lab_parent = (REPO_ROOT / '.lab').resolve()
        resolved = candidate.resolve()
        if resolved.parent != lab_parent or not resolved.name.startswith('phase91'):
            raise LabError(
                'unsafe_lab_root',
                'The Phase 9.1 recovery root must be a direct phase91 directory under the repository .lab directory',
            )
        return cls(resolved)

    @property
    def phase(self):
        return '9.1'

    @property
    def restored(self):
        return self.root / 'restored'

    @property
    def quarantine(self):
        return self.root / 'quarantine'

    @property
    def keys(self):
        return self.root / 'keys'

    @property
    def trust(self):
        return self.keys / 'trust'

    @property
    def receiver_keys(self):
        return self.keys / 'receiver'

    @property
    def checkpoints(self):
        return self.state / 'checkpoints'

    def ensure_layout(self):
        self._ensure_private_dir(self.root)
        for path in (
            self.repository,
            self.staging,
            self.restored,
            self.quarantine,
            self.reports,
            self.logs,
            self.state,
            self.checkpoints,
            self.keys,
            self.trust,
            self.receiver_keys,
        ):
            self._ensure_private_dir(path)
        return self


def workspace_for_cli(root=None):
    return Phase91RecoveryWorkspace.from_environment(root)
