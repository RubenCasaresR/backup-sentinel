"""Isolated Phase 8.2 workspace for encrypted, signed FTPS transfer evidence."""
from __future__ import annotations

from pathlib import Path

from backend.app.lab.workspace import REPO_ROOT, LabError, LabWorkspace

DEFAULT_SECURE_LAB_ROOT = REPO_ROOT / '.lab' / 'phase82'


class SecureLabWorkspace(LabWorkspace):
    account_name = 'Laboratorio local Fase 8.2'
    credentials_reference = 'local-lab://phase82-no-credentials'
    system_name = 'Sistema de prueba Fase 8.2'
    system_domain = 'fase82.lab.invalid'
    system_description = 'Sistema ficticio, local y aislado para la transferencia segura de Fase 8.2.'
    storage_name = 'Repositorio seguro local Fase 8.2'
    root_alias = 'phase82'
    agent_name = 'local-lab/8.2'
    agent_version = '8.2'

    @classmethod
    def from_environment(cls, root=None):
        configured = root or str(DEFAULT_SECURE_LAB_ROOT)
        candidate = Path(configured).expanduser().absolute()
        lab_parent = (REPO_ROOT / '.lab').resolve()
        resolved = candidate.resolve()
        if resolved.parent != lab_parent or not resolved.name.startswith('phase82'):
            raise LabError(
                'unsafe_lab_root',
                'The secure laboratory root must be a direct phase82 directory under the repository .lab directory',
            )
        return cls(resolved)

    @property
    def keys(self):
        return self.root / 'keys'

    @property
    def tls(self):
        return self.root / 'tls'

    @property
    def outgoing(self):
        return self.root / 'outgoing'

    @property
    def incoming(self):
        return self.root / 'incoming'

    @property
    def quarantine(self):
        return self.root / 'quarantine'

    @property
    def trust(self):
        return self.keys / 'trust'

    @property
    def origin_keys(self):
        return self.keys / 'origin'

    @property
    def receiver_keys(self):
        return self.keys / 'receiver'

    @property
    def worker_keys(self):
        return self.keys / 'worker'

    @property
    def worker_repository(self):
        return self.incoming / 'repository'

    @property
    def worker_config(self):
        return self.state / 'worker.json'

    def ensure_layout(self):
        super().ensure_layout()
        for path in (
            self.keys,
            self.tls,
            self.outgoing,
            self.incoming,
            self.quarantine,
            self.trust,
            self.origin_keys,
            self.receiver_keys,
            self.worker_keys,
        ):
            self._ensure_private_dir(path)
        return self


def workspace_for_cli(root=None):
    return SecureLabWorkspace.from_environment(root)
