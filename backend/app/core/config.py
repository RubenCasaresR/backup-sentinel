"""Runtime configuration. Secrets are referenced, never stored in this module."""
import os
from dataclasses import dataclass, field
from pathlib import Path

BACKEND_ROOT = Path(__file__).resolve().parents[2]
REPO_ROOT = BACKEND_ROOT.parent


def _flag(name, default=False):
    value = os.getenv(name)
    if value is None:
        return default
    return value.strip().lower() in {'1', 'true', 'yes', 'on'}


def _origins():
    configured = os.getenv('SENTINEL_CORS_ORIGINS', '')
    defaults = ('http://localhost:5173', 'http://127.0.0.1:5173')
    if configured:
        return tuple(item.strip() for item in configured.split(',') if item.strip())
    return defaults


def _optional_path_env(name):
    value = (os.getenv(name) or '').strip()
    return value or None


def _storage_roots():
    configured = os.getenv('SENTINEL_STORAGE_ROOTS', '')
    if configured:
        roots = []
        for entry in configured.split(';'):
            entry = entry.strip()
            if not entry:
                continue
            alias, separator, path = entry.partition('=')
            if not separator:
                raise ValueError('storage roots must use alias=path entries')
            roots.append((alias.strip(), path.strip()))
        return tuple(roots)
    return (
        ('primary', str(BACKEND_ROOT / 'var' / 'storage')),
        ('secondary', str(BACKEND_ROOT / 'var' / 'secondary')),
    )


@dataclass(frozen=True)
class Settings:
    app_name: str = 'Backup Sentinel Central Management API'
    version: str = '0.7.0'
    environment: str = field(default_factory=lambda: os.getenv('SENTINEL_ENV', 'development'))
    database_url: str = field(
        default_factory=lambda: os.getenv(
            'SENTINEL_ADMIN_DATABASE_URL',
            f"sqlite+pysqlite:///{BACKEND_ROOT / 'var' / 'admin.sqlite3'}",
        )
    )
    sql_echo: bool = field(default_factory=lambda: _flag('SENTINEL_SQL_ECHO', False))
    local_only: bool = field(default_factory=lambda: _flag('SENTINEL_LOCAL_ONLY', True))
    allow_simulations: bool = field(default_factory=lambda: _flag('SENTINEL_ALLOW_SIMULATIONS', True))
    auth_mode: str = field(default_factory=lambda: os.getenv('SENTINEL_AUTH_MODE', 'enabled'))
    cors_origins: tuple[str, ...] = field(default_factory=_origins)
    session_cookie_name: str = 'sentinel_session'
    csrf_cookie_name: str = 'sentinel_csrf'
    session_cookie_secure: bool = field(
        default_factory=lambda: _flag('SENTINEL_SECURE_COOKIES', os.getenv('SENTINEL_ENV', 'development') == 'production')
    )
    demo_dataset: str = 'demo-v1'
    recent_backup_hours: int = 24
    max_page_size: int = 100
    database_name: str = 'admin'
    storage_roots: tuple[tuple[str, str], ...] = field(default_factory=_storage_roots)
    storage_warning_percent: int = field(default_factory=lambda: int(os.getenv('SENTINEL_STORAGE_WARNING_PERCENT', '75')))
    storage_critical_percent: int = field(default_factory=lambda: int(os.getenv('SENTINEL_STORAGE_CRITICAL_PERCENT', '90')))
    storage_block_percent: int = field(default_factory=lambda: int(os.getenv('SENTINEL_STORAGE_BLOCK_PERCENT', '95')))
    storage_minimum_free_bytes: int = field(default_factory=lambda: int(os.getenv('SENTINEL_STORAGE_MINIMUM_FREE_BYTES', str(64 * 1024 * 1024))))
    storage_max_scan_files: int = 1000
    automation_worker_concurrency: int = 1
    automation_lease_seconds: int = field(default_factory=lambda: int(os.getenv('SENTINEL_AUTOMATION_LEASE_SECONDS', '300')))
    automation_max_attempts: int = field(default_factory=lambda: int(os.getenv('SENTINEL_AUTOMATION_MAX_ATTEMPTS', '3')))
    automation_retry_cap_seconds: int = field(default_factory=lambda: int(os.getenv('SENTINEL_AUTOMATION_RETRY_CAP_SECONDS', '3600')))
    automation_max_recoveries: int = field(default_factory=lambda: int(os.getenv('SENTINEL_AUTOMATION_MAX_RECOVERIES', '2')))
    rpo_hours: int = field(default_factory=lambda: int(os.getenv('SENTINEL_RPO_HOURS', '24')))
    neubox_worker_config: str | None = field(
        default_factory=lambda: _optional_path_env('SENTINEL_NEUBOX_WORKER_CONFIG')
    )
    neubox_repository_root: str | None = field(
        default_factory=lambda: _optional_path_env('SENTINEL_NEUBOX_REPOSITORY_ROOT')
    )

    def __post_init__(self):
        allowed = ('sqlite+pysqlite://', 'sqlite://', 'postgresql+psycopg://', 'postgresql://')
        if not self.database_url.startswith(allowed):
            raise ValueError('unsupported_admin_database_url')
        if self.real_operations_enabled:
            raise ValueError('real_operations_are_hard_disabled')
        if not self.local_only:
            raise ValueError('administrative_api_must_remain_local_only')
        if self.auth_mode != 'enabled':
            raise ValueError('authentication_must_be_enabled')
        if self.environment not in {'development', 'test', 'production'}:
            raise ValueError('invalid_environment')
        if self.environment == 'production' and not self.session_cookie_secure:
            raise ValueError('secure_cookies_are_required_in_production')
        if not self.cors_origins or any(
            not origin.startswith(('http://', 'https://')) or origin == '*'
            for origin in self.cors_origins
        ):
            raise ValueError('cors_origins_must_be_explicit')
        if not (1 <= self.storage_warning_percent < self.storage_critical_percent < self.storage_block_percent <= 100):
            raise ValueError('invalid_storage_thresholds')
        if self.storage_minimum_free_bytes < 0:
            raise ValueError('invalid_storage_minimum_free_bytes')
        if not 1 <= self.automation_worker_concurrency <= 4:
            raise ValueError('invalid_automation_worker_concurrency')
        if not 10 <= self.automation_lease_seconds <= 3600:
            raise ValueError('invalid_automation_lease_seconds')
        if not 1 <= self.automation_max_attempts <= 10:
            raise ValueError('invalid_automation_max_attempts')
        if not 0 <= self.automation_retry_cap_seconds <= 86400:
            raise ValueError('invalid_automation_retry_cap_seconds')
        if not 0 <= self.automation_max_recoveries <= 10:
            raise ValueError('invalid_automation_max_recoveries')
        if not 1 <= self.rpo_hours <= 8760:
            raise ValueError('invalid_rpo_hours')
        aliases = set()
        for alias, path in self.storage_roots:
            if not alias or not alias.replace('_', '').replace('-', '').isalnum():
                raise ValueError('invalid_storage_root_alias')
            if alias in aliases:
                raise ValueError('duplicate_storage_root_alias')
            aliases.add(alias)
            root = Path(path)
            if not root.is_absolute():
                raise ValueError('storage_root_must_be_absolute')
        if not self.storage_roots:
            raise ValueError('at_least_one_storage_root_is_required')
        for value in (self.neubox_worker_config, self.neubox_repository_root):
            if value is not None and not Path(value).is_absolute():
                raise ValueError('neubox_paths_must_be_absolute')

    @property
    def real_operations_enabled(self):
        return False

    @property
    def simulated_only(self):
        return True

    @property
    def storage_root_map(self):
        return {alias: Path(path) for alias, path in self.storage_roots}
