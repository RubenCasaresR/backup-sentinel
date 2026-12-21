"""Isolated Phase 9.3 integral recovery-set workspaces."""
from __future__ import annotations

from pathlib import Path

from backend.app.lab.database_workspace import (
    DatabaseLabLimits,
    Phase92DatabaseWorkspace,
)
from backend.app.lab.phase83_workspace import Phase83LabWorkspace
from backend.app.lab.recovery_workspace import Phase91RecoveryWorkspace
from backend.app.lab.workspace import REPO_ROOT, RESOURCE_HOLD, LabError, LabLimits
from backend.app.models.enums import SystemType

PHASE93_ROOT = REPO_ROOT / '.lab' / 'phase93'
PHASE93_SYSTEM_ID = '93000000-0000-4000-8000-000000000001'
PHASE93_CAPTURE_LABEL = 'phase93-integral-001'
PHASE93_DATABASE = 'ventas_demo'
PHASE93_AGENT_VERSION = '9.3'
PHASE93_FILE_FIXTURE = REPO_ROOT / 'backend' / 'app' / 'lab' / 'fixtures' / 'phase93_files'
PHASE93_TRUST_FILENAME = 'trusted-signing-public.pem'


class Phase93FileWorkspace(Phase83LabWorkspace):
    account_name = 'Laboratorio integral Fase 9.3'
    credentials_reference = 'local-lab://phase93-integral-metadata-only'
    system_name = 'Sistema ficticio integral Fase 9.3'
    system_domain = 'phase93.lab.invalid'
    system_description = 'Sistema ficticio, local y aislado para validacion integral de Fase 9.3.'
    storage_name = 'Repositorio integral local Fase 9.3'
    root_alias = 'phase93'
    agent_name = 'local-lab/9.3'
    agent_version = PHASE93_AGENT_VERSION
    system_type = SystemType.APPLICATION

    def __init__(self, root=None, limits=None, hold_path=None):
        super().__init__(
            root=Path(root) if root is not None else PHASE93_ROOT / 'capture' / 'files',
            limits=limits or LabLimits(),
            hold_path=Path(hold_path) if hold_path is not None else RESOURCE_HOLD,
        )

    @property
    def phase(self):
        return '9.3'


class Phase93FileRecoveryWorkspace(Phase91RecoveryWorkspace):
    account_name = 'Laboratorio integral Fase 9.3'
    credentials_reference = 'local-lab://phase93-integral-metadata-only'
    system_name = 'Sistema ficticio integral Fase 9.3'
    system_domain = 'phase93.lab.invalid'
    system_description = 'Sistema ficticio, local y aislado para recuperacion integral de Fase 9.3.'
    storage_name = 'Repositorio integral local Fase 9.3'
    root_alias = 'phase93'
    agent_name = 'local-lab/9.3'
    agent_version = PHASE93_AGENT_VERSION
    system_type = SystemType.APPLICATION

    def __init__(self, root=None, limits=None, hold_path=None):
        super().__init__(
            root=Path(root) if root is not None else PHASE93_ROOT / 'recovery' / 'files',
            limits=limits or LabLimits(),
            hold_path=Path(hold_path) if hold_path is not None else RESOURCE_HOLD,
        )

    @property
    def phase(self):
        return '9.3'


class Phase93DatabaseWorkspace(Phase92DatabaseWorkspace):
    account_name = 'Laboratorio integral Fase 9.3'
    credentials_reference = 'local-lab://phase93-integral-metadata-only'
    system_name = 'Sistema ficticio integral Fase 9.3'
    system_domain = 'phase93.lab.invalid'
    system_description = 'Sistema ficticio, local y aislado para base de datos integral de Fase 9.3.'
    storage_name = 'Repositorio integral local Fase 9.3'
    root_alias = 'phase93'
    agent_name = 'local-lab/9.3'
    agent_version = PHASE93_AGENT_VERSION
    system_type = SystemType.APPLICATION
    authorized_directories = ()
    database_references = (PHASE93_DATABASE,)

    def __init__(self, root=None, limits=None, hold_path=None):
        super().__init__(
            root=Path(root) if root is not None else PHASE93_ROOT / 'capture' / 'database',
            limits=limits or DatabaseLabLimits(),
            hold_path=Path(hold_path) if hold_path is not None else RESOURCE_HOLD,
        )

    @property
    def phase(self):
        return '9.3'


class Phase93SetVerificationWorkspace(Phase83LabWorkspace):
    """Read-only workspace whose trust store is the copied Recovery Set."""

    agent_name = 'local-lab/9.3'
    agent_version = PHASE93_AGENT_VERSION

    def __init__(self, root, limits=None):
        super().__init__(root=Path(root), limits=limits or LabLimits(), hold_path=RESOURCE_HOLD)

    @property
    def phase(self):
        return '9.3'

    @property
    def trust(self):
        return self.root / 'trust'

    def ensure_layout(self):
        if self.root.is_symlink() or not self.root.is_dir():
            raise LabError('recovery_set_missing', 'The Recovery Set directory is missing or unsafe')
        return self
