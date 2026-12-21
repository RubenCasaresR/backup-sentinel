"""Safe MariaDB command construction, private option validation and dump checks."""
from __future__ import annotations

import configparser
import gzip
import hashlib
import importlib.util
import json
import os
import re
import shutil
import signal
import stat
import subprocess
import sys
import tempfile
import threading
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

from backend.app.lab.workspace import REPO_ROOT, LabError

ENGINE = 'MariaDB'
EXPORT_FORMAT = 'mariadb-dump/gzip'
CONSISTENCY = 'single-transaction-innodb-no-ddl'
DATABASE_IDENTIFIER = re.compile(r'^[A-Za-z][A-Za-z0-9_]{0,63}$')
LOOPBACK = frozenset({'127.0.0.1', 'localhost', '::1'})
COMPLETION_MARKER = b'-- Dump completed on '
HELPER_PATH = REPO_ROOT / 'agent' / 'lib' / 'sentinel.py'
NORMALIZER_PATH = REPO_ROOT / 'agent' / 'lib' / 'sql_normalize.py'
ALLOWED_CLIENT_OPTIONS = {'host', 'user', 'password', 'protocol', 'port', 'socket'}
DATABASE_SOCKET_NAME = 'mariadb.sock'
FORBIDDEN_SQL_PREFIXES = (
    b'\\!', b'\\.', b'system ', b'source ', b'tee ', b'notee ',
    b'pager ', b'nopager ', b'connect ', b'load data ',
)
CONFIG_KEYS = {'schema_version', 'engine', 'engine_version', 'source', 'recovery', 'tools'}
ENDPOINT_KEYS = {'host', 'port', 'database', 'options_file'}
TOOL_KEYS = {'mariadb', 'mariadb_dump'}


@dataclass(frozen=True)
class DatabaseEndpoint:
    label: str
    host: str
    port: int
    database: str
    options_file: Path

    def instance_sha256(self):
        return hashlib.sha256(f'{self.host}:{self.port}'.encode()).hexdigest()


@dataclass(frozen=True)
class DatabaseTools:
    mariadb: Path
    mariadb_dump: Path
    python: Path
    helper: Path


@dataclass(frozen=True)
class DatabaseConfig:
    path: Path
    engine_version: str
    source: DatabaseEndpoint
    recovery: DatabaseEndpoint
    tools: DatabaseTools


def _json_load(path):
    try:
        with Path(path).open(encoding='utf-8') as stream:
            return json.load(stream)
    except (OSError, ValueError) as error:
        raise LabError('database_config_invalid', 'The database configuration is not valid JSON') from error


def _loopback(host):
    return isinstance(host, str) and host in LOOPBACK


def _port(value):
    if not isinstance(value, int) or isinstance(value, bool) or not 1 <= value <= 65535:
        raise LabError('database_config_invalid', 'A database port is invalid')
    return value


def _identifier(value):
    if not isinstance(value, str) or DATABASE_IDENTIFIER.fullmatch(value) is None:
        raise LabError('database_config_invalid', 'A database identifier is invalid')
    return value


def _options_path(workspace, value, expected_parent):
    if not isinstance(value, str) or not value or value.startswith('/') or '\\' in value:
        raise LabError('database_config_invalid', 'A private client option path is invalid')
    relative = workspace.safe_relative(value)
    path = workspace.root / relative
    if path.parent != workspace.root / expected_parent:
        raise LabError('database_config_invalid', 'A private client option path is outside its authorized directory')
    return path


def _endpoint(workspace, value, label, expected_parent):
    if not isinstance(value, dict) or set(value) != ENDPOINT_KEYS:
        raise LabError('database_config_invalid', f'The {label} database endpoint is invalid')
    host = value['host']
    if not _loopback(host):
        raise LabError('database_endpoint_not_local', f'The {label} database endpoint must use a loopback host')
    database = _identifier(value['database'])
    return DatabaseEndpoint(
        label=label,
        host=host,
        port=_port(value['port']),
        database=database,
        options_file=_options_path(workspace, value['options_file'], expected_parent),
    )


def _tool_entry(value, label):
    if not isinstance(value, str) or not value or len(value) > 500 or '\x00' in value or '\n' in value:
        raise LabError('database_config_invalid', f'The {label} tool path is invalid')
    if any(char in value for char in (';', '|', '&', '`', '$', '>', '<')):
        raise LabError('database_config_invalid', f'The {label} tool path contains unsafe characters')
    return value


def load_database_config(workspace, path=None, *, require_options=False, require_tools=False):
    config_path = Path(path) if path is not None else workspace.database_config
    if config_path.is_symlink() or not config_path.is_file():
        raise LabError('database_config_missing', 'The Phase 9.2 database configuration is missing or unsafe')
    data = _json_load(config_path)
    if not isinstance(data, dict) or set(data) != CONFIG_KEYS:
        raise LabError('database_config_invalid', 'The database configuration fields are not supported')
    if data['schema_version'] != 1 or data['engine'] != ENGINE:
        raise LabError('database_config_invalid', 'The database configuration engine or schema is unsupported')
    engine_version = data['engine_version']
    if not isinstance(engine_version, str) or not 1 <= len(engine_version) <= 80:
        raise LabError('database_config_invalid', 'The MariaDB version declaration is invalid')
    source = _endpoint(workspace, data['source'], 'source', 'database-origin')
    recovery = _endpoint(workspace, data['recovery'], 'recovery', 'database-recovery')
    if source.database != recovery.database:
        raise LabError('database_schema_renaming_unsupported', 'Source and recovery must use the same logical database name')
    if (source.host, source.port) == (recovery.host, recovery.port):
        raise LabError('database_endpoint_not_isolated', 'The recovery endpoint must be an independent MariaDB instance')
    tools_value = data['tools']
    if not isinstance(tools_value, dict) or set(tools_value) != TOOL_KEYS:
        raise LabError('database_config_invalid', 'The database tool fields are invalid')
    tools = DatabaseTools(
        mariadb=resolve_executable(_tool_entry(tools_value['mariadb'], 'mariadb'), 'mariadb'),
        mariadb_dump=resolve_executable(_tool_entry(tools_value['mariadb_dump'], 'mariadb-dump'), 'mariadb-dump'),
        python=Path(sys.executable),
        helper=HELPER_PATH,
    )
    if require_options:
        validate_options_file(source)
        validate_options_file(recovery)
    if require_tools:
        missing = [name for name, value in (('mariadb', tools.mariadb), ('mariadb-dump', tools.mariadb_dump), ('python3', tools.python), ('helper', tools.helper)) if not value.is_file()]
        if missing:
            raise LabError('database_tool_missing', 'Required MariaDB laboratory tools are unavailable', {'missing': missing})
    return DatabaseConfig(path=config_path, engine_version=engine_version, source=source, recovery=recovery, tools=tools)


def resolve_executable(value, label):
    candidate = Path(value)
    if '/' in value:
        if not candidate.is_absolute():
            raise LabError('database_tool_invalid', f'The {label} tool path must be absolute')
        resolved = candidate.resolve()
        if not resolved.is_file() or not os.access(resolved, os.X_OK):
            raise LabError('database_tool_missing', f'The configured {label} tool is unavailable')
        return resolved
    found = shutil.which(value)
    if found is None:
        return Path(value)
    resolved = Path(found).resolve()
    if not resolved.is_file() or not os.access(resolved, os.X_OK):
        raise LabError('database_tool_missing', f'The configured {label} tool is unavailable')
    return resolved


def validate_options_file(endpoint):
    path = endpoint.options_file
    if path.is_symlink() or not path.is_file():
        raise LabError('database_options_missing', 'A private MariaDB client option file is missing or unsafe')
    info = path.lstat()
    if not stat.S_ISREG(info.st_mode) or stat.S_IMODE(info.st_mode) != 0o600:
        raise LabError('database_options_permissions', 'A MariaDB client option file must be regular with mode 0600')
    if info.st_uid != os.getuid():
        raise LabError('database_options_owner', 'A MariaDB client option file has an unexpected owner')
    parser = configparser.ConfigParser(interpolation=None)
    try:
        with path.open(encoding='utf-8') as stream:
            parser.read_file(stream)
    except (OSError, configparser.Error) as error:
        raise LabError('database_options_invalid', 'A private MariaDB client option file is invalid') from error
    if set(parser.sections()) != {'client'} or not set(parser['client']) <= ALLOWED_CLIENT_OPTIONS:
        raise LabError('database_options_invalid', 'Only a closed [client] option set is accepted')
    client = parser['client']
    protocol = client.get('protocol')
    if client.get('host') != endpoint.host or protocol not in {'tcp', 'socket'}:
        raise LabError('database_endpoint_not_authorized', 'A private client option file targets an unauthorized endpoint')
    if 'port' in client and client.get('port') != str(endpoint.port):
        raise LabError('database_endpoint_not_authorized', 'A private client option port does not match the configuration')
    if not client.get('user') or not client.get('password'):
        raise LabError('database_options_invalid', 'A private client option file lacks credentials')
    if protocol == 'socket':
        socket_value = client.get('socket')
        socket_path = Path(socket_value) if socket_value else None
        if (
            socket_path is None
            or not socket_path.is_absolute()
            or socket_path.parent != endpoint.options_file.parent
            or socket_path.name != DATABASE_SOCKET_NAME
        ):
            raise LabError(
                'database_socket_not_authorized',
                'A socket client option must point to mariadb.sock beside its private option file',
            )
    elif 'socket' in client:
        raise LabError('database_options_invalid', 'A socket option requires protocol=socket')
    return endpoint


def dependency_report(workspace):
    binaries = ('python3', 'gzip', 'tar', 'age', 'age-keygen', 'openssl', 'mariadb', 'mariadb-dump')
    found = {}
    for name in binaries:
        candidates = (
            REPO_ROOT / '.lab' / 'tools' / 'usr' / 'bin' / name,
            REPO_ROOT / '.lab' / 'tools' / 'mariadb' / 'bin' / name,
        )
        local = next((candidate for candidate in candidates if candidate.is_file() and not candidate.is_symlink()), None)
        path = str(local) if local is not None else shutil.which(name)
        found[name] = {'present': path is not None, 'path': path}
    found['helper'] = {'present': HELPER_PATH.is_file(), 'path': str(HELPER_PATH) if HELPER_PATH.is_file() else None}
    config_path = workspace.database_config
    configured = None
    if config_path.is_file() and not config_path.is_symlink():
        try:
            config = load_database_config(workspace, require_tools=False)
            configured = {
                'engine_version': config.engine_version,
                'source_database': config.source.database,
                'source_endpoint_sha256': config.source.instance_sha256(),
                'recovery_database': config.recovery.database,
                'recovery_endpoint_sha256': config.recovery.instance_sha256(),
                'endpoints_isolated': True,
            }
        except LabError as error:
            configured = {'error': error.code}
    return {
        'status': 'OK',
        'phase': '9.2',
        'engine': ENGINE,
        'hold_active': workspace.hold_active(),
        'tools': found,
        'configured_tools': configured,
        'notes': [
            'This command never connects to MariaDB or starts a service.',
            'Physical Stage B remains blocked until explicit authorization.',
        ],
    }


def dump_command(config):
    endpoint = validate_options_file(config.source)
    return [
        str(config.tools.mariadb_dump),
        f'--defaults-file={endpoint.options_file}',
        '--single-transaction',
        '--quick',
        '--skip-lock-tables',
        '--routines',
        '--events',
        '--triggers',
        '--hex-blob',
        '--default-character-set=utf8mb4',
        endpoint.database,
    ]


def client_base(endpoint, tools):
    validate_options_file(endpoint)
    return [
        str(tools.mariadb),
        f'--defaults-file={endpoint.options_file}',
        '--connect-timeout=5',
        '--batch',
        '--skip-column-names',
        endpoint.database,
    ]


def query_command(endpoint, tools, sql):
    _validate_read_only_sql(sql)
    return [*client_base(endpoint, tools), '--execute', sql]


def multi_query_command(endpoint, tools, sql):
    statements = [part.strip() for part in sql.split(';') if part.strip()]
    if not statements:
        raise LabError('database_functional_check_invalid', 'A multi-statement validation query is empty')
    for statement in statements:
        _validate_read_only_sql(statement)
    return [*client_base(endpoint, tools), '--execute', '; '.join(statements)]


def import_command(endpoint, tools):
    validate_options_file(endpoint)
    return [
        str(tools.mariadb),
        f'--defaults-file={endpoint.options_file}',
        '--binary-mode=1',
        '--local-infile=0',
        '--connect-timeout=5',
        '--batch',
        endpoint.database,
    ]


def inventory_command(endpoint, tools):
    validate_options_file(endpoint)
    return [str(tools.python), str(tools.helper), 'inventory', '--options', str(endpoint.options_file), '--database', endpoint.database]


def _validate_read_only_sql(sql):
    if not isinstance(sql, str) or not sql.strip() or '\x00' in sql or '\n' in sql or '\r' in sql:
        raise LabError('database_functional_check_invalid', 'A functional check SQL statement is invalid')
    stripped = sql.strip()
    if not re.match(r'(?is)^SELECT\b', stripped):
        raise LabError('database_functional_check_invalid', 'Functional checks must be read-only SELECT statements')
    if ';' in stripped.rstrip(';'):
        raise LabError('database_functional_check_invalid', 'Functional checks must contain one SQL statement')


@lru_cache(maxsize=1)
def _normalizer():
    try:
        spec = importlib.util.spec_from_file_location('phase92_sql_normalize', NORMALIZER_PATH)
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        return module.normalize
    except (OSError, AttributeError, ImportError) as error:
        raise LabError('sql_normalizer_missing', 'The existing SQL normalizer could not be loaded') from error


def stream_dump_to_gzip(workspace, config, output_path, *, timeout=None):
    output_path = Path(output_path)
    if output_path.exists() or output_path.is_symlink():
        raise LabError('dump_staging_exists', 'The dump staging path already exists')
    command = dump_command(config)
    timeout = timeout or workspace.limits.timeout_seconds
    stderr = tempfile.TemporaryFile()  # noqa: SIM115 - explicit lifecycle in the finally block
    process = subprocess.Popen(
        command,
        stdout=subprocess.PIPE,
        stderr=stderr,
        start_new_session=True,
    )
    timed_out = threading.Event()

    def expire():
        timed_out.set()
        _kill_process_group(process)

    timer = threading.Timer(timeout, expire)
    timer.daemon = True
    timer.start()
    try:
        with gzip.GzipFile(str(output_path), 'wb', compresslevel=6, mtime=0) as destination:
            try:
                _normalizer()(process.stdout, destination)
            except (ValueError, OSError) as error:
                raise LabError('sql_normalize_failed', 'The SQL dump stream was incomplete or could not be normalized') from error
        try:
            returncode = process.wait(timeout=timeout)
        except subprocess.TimeoutExpired as error:
            _kill_process_group(process)
            raise LabError('database_export_timeout', 'The database export exceeded its explicit timeout') from error
        if timed_out.is_set():
            raise LabError('database_export_timeout', 'The database export exceeded its explicit timeout')
        if returncode != 0:
            raise LabError('database_export_failed', 'mariadb-dump rejected the export operation')
    except Exception:
        if process.poll() is None:
            _kill_process_group(process)
        output_path.unlink(missing_ok=True)
        raise
    finally:
        timer.cancel()
        stderr.close()
    if output_path.is_symlink() or not output_path.is_file():
        raise LabError('database_dump_missing', 'The compressed dump was not created')
    os.chmod(output_path, 0o600)
    return inspect_sql_dump(
        output_path,
        max_compressed=workspace.limits.max_dump_bytes,
        max_uncompressed=workspace.limits.max_dump_uncompressed_bytes,
    )


def _kill_process_group(process):
    try:
        os.killpg(process.pid, signal.SIGKILL)
    except (OSError, ProcessLookupError):
        try:
            process.kill()
        except OSError:
            pass
    try:
        process.wait(timeout=5)
    except subprocess.TimeoutExpired:
        pass


def inspect_sql_dump(path, *, max_compressed, max_uncompressed):
    path = Path(path)
    if path.is_symlink() or not path.is_file():
        raise LabError('database_dump_missing', 'The compressed SQL dump is missing or unsafe')
    compressed_size = path.stat().st_size
    if compressed_size <= 0 or compressed_size > max_compressed:
        raise LabError('database_dump_size', 'The compressed SQL dump is outside the laboratory limit')
    plain_digest = hashlib.sha256()
    expanded = 0
    tail = b''
    has_create_table = False
    try:
        with gzip.open(path, 'rb') as stream:
            for line in stream:
                expanded += len(line)
                if expanded > max_uncompressed:
                    raise LabError('database_dump_expanded_size', 'The expanded SQL dump is outside the laboratory limit')
                plain_digest.update(line)
                tail = (tail + line)[-4096:]
                stripped = line.lstrip(b' \t').lower()
                if stripped.startswith(b'create table '):
                    has_create_table = True
                for prefix in FORBIDDEN_SQL_PREFIXES:
                    if stripped.startswith(prefix):
                        raise LabError('database_sql_client_command_rejected', 'The dump contains a forbidden SQL client command')
    except (OSError, EOFError, gzip.BadGzipFile) as error:
        raise LabError('database_dump_gzip_invalid', 'The SQL dump is not a valid gzip stream') from error
    if COMPLETION_MARKER not in tail:
        raise LabError('database_dump_incomplete', 'The SQL dump lacks the mariadb-dump completion marker')
    if expanded <= 0:
        raise LabError('database_dump_empty', 'The SQL dump is empty')
    return {
        'compressed_size_bytes': compressed_size,
        'compressed_sha256': hashlib.sha256(path.read_bytes()).hexdigest(),
        'uncompressed_size_bytes': expanded,
        'uncompressed_sha256': plain_digest.hexdigest(),
        'completion_marker': True,
        'has_create_table': has_create_table,
    }


def _tool_environment(tools):
    environment = os.environ.copy()
    binary_dir = str(Path(tools.mariadb).parent)
    environment['PATH'] = binary_dir + os.pathsep + environment.get('PATH', '')
    return environment


def run_inventory(workspace, endpoint, tools, *, timeout=None):
    command = inventory_command(endpoint, tools)
    try:
        result = subprocess.run(
            command,
            check=False,
            capture_output=True,
            timeout=timeout or workspace.limits.timeout_seconds,
            env=_tool_environment(tools),
        )
    except (OSError, subprocess.TimeoutExpired) as error:
        raise LabError('database_inventory_failed', 'The database inventory command could not complete') from error
    if result.returncode != 0:
        raise LabError('database_inventory_failed', 'The database inventory command rejected the database')
    try:
        data = json.loads(result.stdout)
    except ValueError as error:
        raise LabError('database_inventory_invalid', 'The database inventory output is invalid') from error
    validate_inventory(data, workspace.limits)
    return data


def validate_inventory(data, limits):
    if not isinstance(data, dict) or set(data) != {'tables', 'metadata', 'foreign_keys_valid'}:
        raise LabError('database_inventory_invalid', 'The database inventory fields are invalid')
    tables = data['tables']
    if not isinstance(tables, dict) or len(tables) > limits.max_tables:
        raise LabError('database_inventory_invalid', 'The database inventory has too many tables')
    total_rows = 0
    for name, item in tables.items():
        _identifier(name)
        if not isinstance(item, dict) or set(item) != {'rows', 'sha256'}:
            raise LabError('database_inventory_invalid', 'A database table inventory is invalid')
        rows = item['rows']
        if not isinstance(rows, int) or isinstance(rows, bool) or rows < 0:
            raise LabError('database_inventory_invalid', 'A database table row count is invalid')
        total_rows += rows
        if total_rows > limits.max_rows:
            raise LabError('database_rows_limit', 'The database inventory exceeds the row limit')
        _hex(item['sha256'], 'database_inventory_invalid')
    metadata = data['metadata']
    if not isinstance(metadata, dict) or set(metadata) != {'columns', 'views', 'triggers', 'routines', 'events', 'foreign_keys'}:
        raise LabError('database_inventory_invalid', 'The database metadata inventory is invalid')
    for item in metadata.values():
        if not isinstance(item, dict) or set(item) != {'count', 'sha256'}:
            raise LabError('database_inventory_invalid', 'A database metadata inventory is invalid')
        if not isinstance(item['count'], int) or isinstance(item['count'], bool) or item['count'] < 0:
            raise LabError('database_inventory_invalid', 'A database metadata count is invalid')
        _hex(item['sha256'], 'database_inventory_invalid')
    if data['foreign_keys_valid'] is not True:
        raise LabError('database_foreign_key_orphan', 'The database inventory contains orphaned foreign keys')
    return data


def _hex(value, code):
    if not isinstance(value, str) or len(value) != 64 or any(char not in '0123456789abcdef' for char in value):
        raise LabError(code, 'A SHA-256 value is invalid')


def inventory_sha256(inventory):
    encoded = json.dumps(inventory, ensure_ascii=False, sort_keys=True, separators=(',', ':')).encode('utf-8')
    return hashlib.sha256(encoded).hexdigest()


def routine_counts(workspace, endpoint, tools):
    sql = "SELECT ROUTINE_TYPE, COUNT(*) FROM information_schema.routines WHERE routine_schema = DATABASE() GROUP BY ROUTINE_TYPE ORDER BY ROUTINE_TYPE"
    output = run_query(workspace, endpoint, tools, sql)
    counts = {'PROCEDURE': 0, 'FUNCTION': 0}
    for line in output.splitlines():
        parts = line.split('\t')
        if len(parts) != 2 or parts[0] not in counts:
            raise LabError('database_inventory_invalid', 'The routine inventory is invalid')
        try:
            counts[parts[0]] = int(parts[1])
        except ValueError as error:
            raise LabError('database_inventory_invalid', 'The routine inventory count is invalid') from error
    return counts


def inventory_summary(inventory, routines=None):
    tables = inventory['tables']
    rows = sum(item['rows'] for item in tables.values())
    metadata = inventory['metadata']
    procedures = routines['PROCEDURE'] if routines is not None else metadata['routines']['count']
    functions = routines['FUNCTION'] if routines is not None else 0
    return {
        'tables': len(tables),
        'rows': rows,
        'objects': {
            'tables': len(tables),
            'views': metadata['views']['count'],
            'triggers': metadata['triggers']['count'],
            'procedures': procedures,
            'functions': functions,
            'events': metadata['events']['count'],
            'foreign_keys': metadata['foreign_keys']['count'],
        },
        'table_rows': {name: item['rows'] for name, item in sorted(tables.items())},
    }


def run_query(workspace, endpoint, tools, sql, *, timeout=None):
    command = query_command(endpoint, tools, sql)
    try:
        result = subprocess.run(
            command,
            check=False,
            capture_output=True,
            timeout=timeout or workspace.limits.timeout_seconds,
            env=_tool_environment(tools),
        )
    except (OSError, subprocess.TimeoutExpired) as error:
        raise LabError('database_query_failed', 'A database validation query could not complete') from error
    if result.returncode != 0:
        raise LabError('database_query_failed', 'A database validation query was rejected')
    try:
        return result.stdout.decode('utf-8').strip()
    except UnicodeDecodeError as error:
        raise LabError('database_query_invalid', 'A database validation query returned invalid text') from error


def preflight_source(workspace, config):
    validate_options_file(config.source)
    endpoint = config.source
    sql = (
        "SELECT VERSION(); "
        "SELECT COUNT(*) FROM information_schema.tables WHERE table_schema=DATABASE() AND TABLE_TYPE='BASE TABLE' AND ENGINE <> 'InnoDB'; "
        "SELECT COUNT(*) FROM information_schema.tables WHERE table_schema=DATABASE()"
    )
    command = multi_query_command(endpoint, config.tools, sql)
    try:
        result = subprocess.run(
            command,
            check=False,
            capture_output=True,
            timeout=workspace.limits.timeout_seconds,
            env=_tool_environment(config.tools),
        )
    except (OSError, subprocess.TimeoutExpired) as error:
        raise LabError('database_unavailable', 'The source MariaDB instance is unavailable') from error
    if result.returncode != 0:
        raise LabError('database_preflight_failed', 'The source MariaDB preflight was rejected')
    lines = result.stdout.decode('utf-8', errors='replace').splitlines()
    if len(lines) != 3:
        raise LabError('database_preflight_invalid', 'The source MariaDB preflight output is invalid')
    version, nontransactional, tables = lines
    try:
        nontransactional = int(nontransactional)
        tables = int(tables)
    except ValueError as error:
        raise LabError('database_preflight_invalid', 'The source MariaDB preflight counts are invalid') from error
    if nontransactional != 0:
        raise LabError('database_nontransactional_tables', 'The source database contains non-InnoDB base tables')
    if tables > workspace.limits.max_tables:
        raise LabError('database_tables_limit', 'The source database exceeds the table limit')
    return {'version': version[:80], 'tables': tables, 'nontransactional_tables': 0}


def destination_state(workspace, config):
    validate_options_file(config.recovery)
    endpoint = config.recovery
    sql = (
        "SELECT @@event_scheduler; "
        "SELECT COUNT(*) FROM information_schema.tables WHERE table_schema=DATABASE(); "
        "SELECT COUNT(*) FROM information_schema.routines WHERE routine_schema=DATABASE(); "
        "SELECT COUNT(*) FROM information_schema.events WHERE event_schema=DATABASE()"
    )
    command = multi_query_command(endpoint, config.tools, sql)
    try:
        result = subprocess.run(
            command,
            check=False,
            capture_output=True,
            timeout=workspace.limits.timeout_seconds,
            env=_tool_environment(config.tools),
        )
    except (OSError, subprocess.TimeoutExpired) as error:
        raise LabError('recovery_database_unavailable', 'The recovery MariaDB instance is unavailable') from error
    if result.returncode != 0:
        raise LabError('recovery_database_preflight_failed', 'The recovery MariaDB preflight was rejected')
    lines = result.stdout.decode('utf-8', errors='replace').splitlines()
    if len(lines) != 4:
        raise LabError('recovery_database_preflight_invalid', 'The recovery MariaDB preflight output is invalid')
    scheduler = lines[0].strip().upper()
    try:
        objects = [int(item) for item in lines[1:]]
    except ValueError as error:
        raise LabError('recovery_database_preflight_invalid', 'The recovery MariaDB preflight counts are invalid') from error
    if scheduler not in {'OFF', 'DISABLED'}:
        raise LabError('recovery_scheduler_enabled', 'The recovery database event scheduler must be OFF or DISABLED')
    if any(objects):
        raise LabError('recovery_database_not_empty', 'The recovery database must be empty and independent')
    return {'event_scheduler': scheduler, 'tables': 0, 'routines': 0, 'events': 0}


def run_import(workspace, config, dump_path):
    if config.source.database != config.recovery.database:
        raise LabError('database_schema_renaming_unsupported', 'Schema renaming is not supported')
    command = import_command(config.recovery, config.tools)
    try:
        with gzip.open(dump_path, 'rb') as stream:
            payload = stream.read(workspace.limits.max_dump_uncompressed_bytes + 1)
        if len(payload) > workspace.limits.max_dump_uncompressed_bytes:
            raise LabError('database_import_failed', 'The logical database import exceeds the uncompressed limit')
        result = subprocess.run(
            command,
            check=False,
            input=payload,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            timeout=workspace.limits.timeout_seconds,
            env=_tool_environment(config.tools),
        )
    except (OSError, subprocess.TimeoutExpired, gzip.BadGzipFile) as error:
        raise LabError('database_import_failed', 'The logical database import could not complete') from error
    if result.returncode != 0:
        raise LabError('database_import_failed', 'The logical database import was rejected')
    return {'returncode': 0}


def run_functional_checks(workspace, endpoint, tools, checks):
    if not isinstance(checks, list) or not checks:
        raise LabError('database_expected_invalid', 'Expected functional checks are missing')
    results = []
    for item in checks:
        if not isinstance(item, dict) or set(item) != {'name', 'sql', 'expected'}:
            raise LabError('database_expected_invalid', 'An expected functional check is invalid')
        if not isinstance(item['expected'], str):
            raise LabError('database_expected_invalid', 'An expected functional value must be text')
        actual = run_query(workspace, endpoint, tools, item['sql'])
        results.append(
            {
                'name': str(item['name'])[:80],
                'passed': actual == item['expected'],
                'actual': actual[:500],
                'expected': item['expected'][:500],
            }
        )
    return results


def check_expected_inventory(expected, inventory, routines=None):
    expected_body = expected.get('expected') if isinstance(expected, dict) else None
    if not isinstance(expected_body, dict):
        raise LabError('database_expected_invalid', 'The expected inventory is invalid')
    expected_tables = expected_body.get('tables')
    if not isinstance(expected_tables, dict) or not expected_tables:
        raise LabError('database_expected_invalid', 'The expected inventory has no table counts')
    actual_tables = {name: item['rows'] for name, item in inventory['tables'].items()}
    if actual_tables != expected_tables:
        raise LabError('database_inventory_mismatch', 'The database table inventory does not match the fixture expectation')
    if sum(actual_tables.values()) != expected_body.get('rows'):
        raise LabError('database_inventory_mismatch', 'The database row total does not match the fixture expectation')
    summary = inventory_summary(inventory, routines)
    if summary['objects'] != expected_body.get('objects'):
        raise LabError('database_inventory_mismatch', 'The database object inventory does not match the fixture expectation')
    return summary


def load_expected_fixture(workspace):
    path = workspace.expected_inventory_path
    if path.is_symlink() or not path.is_file():
        raise LabError('database_expected_missing', 'The expected fixture inventory is missing or unsafe')
    data = _json_load(path)
    if not isinstance(data, dict) or data.get('schema_version') != 1:
        raise LabError('database_expected_invalid', 'The expected fixture inventory is unsupported')
    return data
