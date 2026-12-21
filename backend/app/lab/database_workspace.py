"""Isolated Phase 9.2 workspace for MariaDB logical backup and recovery."""
from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from backend.app.lab.secure_workspace import SecureLabWorkspace
from backend.app.lab.workspace import REPO_ROOT, RESOURCE_HOLD, LabError, LabLimits
from backend.app.models.enums import SystemType

DEFAULT_PHASE92_ROOT = REPO_ROOT / '.lab' / 'phase92'
FIXTURE_DATABASE = 'ventas_demo'


@dataclass(frozen=True)
class DatabaseLabLimits(LabLimits):
    max_source_bytes: int = 32 * 1024 * 1024
    max_files: int = 100
    max_lab_bytes: int = 256 * 1024 * 1024
    timeout_seconds: int = 180
    max_dump_bytes: int = 16 * 1024 * 1024
    max_dump_uncompressed_bytes: int = 64 * 1024 * 1024
    max_tables: int = 50
    max_rows: int = 250_000


class Phase92DatabaseWorkspace(SecureLabWorkspace):
    """Database laboratory whose origin and recovery endpoints are metadata only."""

    account_name = 'Laboratorio de base de datos Fase 9.2'
    credentials_reference = 'local-lab://phase92-database-metadata-only'
    system_name = 'Sistema ficticio de base de datos Fase 9.2'
    system_domain = 'phase92.lab.invalid'
    system_description = 'Sistema ficticio, local y aislado para respaldo y recuperacion logica MariaDB.'
    storage_name = 'Repositorio de base de datos local Fase 9.2'
    root_alias = 'phase92'
    agent_name = 'local-lab/9.2'
    agent_version = '9.2'
    system_type = SystemType.DATABASE
    authorized_directories = ()
    database_references = (FIXTURE_DATABASE,)

    def __init__(self, root=None, limits=None, hold_path=None):
        super().__init__(
            root=Path(root) if root is not None else DEFAULT_PHASE92_ROOT,
            limits=limits or DatabaseLabLimits(),
            hold_path=Path(hold_path) if hold_path is not None else RESOURCE_HOLD,
        )

    @classmethod
    def from_environment(cls, root=None):
        configured = root or str(DEFAULT_PHASE92_ROOT)
        candidate = Path(configured).expanduser().absolute()
        lab_parent = (REPO_ROOT / '.lab').resolve()
        resolved = candidate.resolve()
        if resolved.parent != lab_parent or not resolved.name.startswith('phase92'):
            raise LabError(
                'unsafe_lab_root',
                'The Phase 9.2 laboratory root must be a direct phase92 directory under the repository .lab directory',
            )
        return cls(resolved)

    @property
    def phase(self):
        return '9.2'

    @property
    def database_origin(self):
        return self.root / 'database-origin'

    @property
    def database_recovery(self):
        return self.root / 'database-recovery'

    @property
    def config(self):
        return self.root / 'config'

    @property
    def database_config(self):
        return self.config / 'database.json'

    @property
    def example_config(self):
        return self.config / 'database.example.json'

    @property
    def restored(self):
        return self.root / 'restored'

    @property
    def checkpoints(self):
        return self.state / 'checkpoints'

    @property
    def fixture_path(self):
        return self.database_origin / 'ventas_demo.sql'

    @property
    def expected_inventory_path(self):
        return self.database_origin / 'expected-inventory.json'

    def ensure_layout(self):
        self._ensure_private_dir(self.root)
        for path in (
            self.database_origin,
            self.database_recovery,
            self.staging,
            self.repository,
            self.restored,
            self.keys,
            self.keys / 'trust',
            self.keys / 'origin',
            self.keys / 'receiver',
            self.keys / 'worker',
            self.reports,
            self.logs,
            self.state,
            self.checkpoints,
            self.config,
            self.quarantine,
        ):
            self._ensure_private_dir(path)
        return self


def workspace_for_cli(root=None):
    return Phase92DatabaseWorkspace.from_environment(root)
