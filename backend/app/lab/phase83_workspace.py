"""Isolated Phase 8.3 workspace for automated local-lab backups."""
from __future__ import annotations

from pathlib import Path

from backend.app.lab.secure_workspace import SecureLabWorkspace
from backend.app.lab.workspace import REPO_ROOT, LabError

DEFAULT_PHASE83_ROOT = REPO_ROOT / '.lab' / 'phase83'


class Phase83LabWorkspace(SecureLabWorkspace):
    account_name = 'Laboratorio local Fase 8.3'
    credentials_reference = 'local-lab://phase83-no-credentials'
    system_name = 'Sistema de prueba Fase 8.3'
    system_domain = 'fase83.lab.invalid'
    system_description = 'Sistema ficticio, local y aislado para la automatizacion de Fase 8.3.'
    storage_name = 'Repositorio seguro local Fase 8.3'
    root_alias = 'phase83'
    agent_name = 'local-lab/8.3'
    agent_version = '8.3'

    @classmethod
    def from_environment(cls, root=None):
        configured = root or str(DEFAULT_PHASE83_ROOT)
        candidate = Path(configured).expanduser().absolute()
        lab_parent = (REPO_ROOT / '.lab').resolve()
        resolved = candidate.resolve()
        if resolved.parent != lab_parent or not resolved.name.startswith('phase83'):
            raise LabError(
                'unsafe_lab_root',
                'The Phase 8.3 laboratory root must be a direct phase83 directory under the repository .lab directory',
            )
        return cls(resolved)

    @property
    def phase(self):
        return '8.3'


def workspace_for_cli(root=None):
    return Phase83LabWorkspace.from_environment(root)
