import gzip
import uuid
from pathlib import Path
from types import SimpleNamespace

import pytest

import backend.app.models  # noqa: F401
from backend.app.lab import database_engine, database_tools
from backend.app.lab.database_engine import (
    create_database_job,
    create_database_recovery_request,
    execute_database_recovery,
    prepare_database_lab,
    run_database_backup,
)
from backend.app.lab.database_tools import (
    dump_command,
    inspect_sql_dump,
    load_database_config,
)
from backend.app.lab.database_workspace import Phase92DatabaseWorkspace
from backend.app.lab.secure import verify_final_artifact
from backend.app.lab.workspace import LabError
from backend.app.models.entities import BackupArtifact, RestoreRequest
from backend.app.models.enums import (
    AutomationTaskType,
    JobType,
    RestoreStatus,
    RestoreVerification,
)
from backend.app.services.scheduler import LOCAL_LAB_JOB_TYPES, LOCAL_LAB_TASKS

FIXTURE = Path('backend/app/lab/fixtures/phase92_ventas_demo.sql')
TABLE_ROWS = {
    'auditoria_demo': 5,
    'clientes': 3,
    'detalle_pedido': 5,
    'inventario_movimientos': 4,
    'pedidos': 3,
    'productos': 3,
}
PASSWORD_MARKER = 'phase92-not-a-real-secret'


def fake_inventory():
    return {
        'tables': {name: {'rows': rows, 'sha256': '0' * 64} for name, rows in TABLE_ROWS.items()},
        'metadata': {
            'columns': {'count': 40, 'sha256': '1' * 64},
            'views': {'count': 1, 'sha256': '1' * 64},
            'triggers': {'count': 1, 'sha256': '1' * 64},
            'routines': {'count': 2, 'sha256': '1' * 64},
            'events': {'count': 1, 'sha256': '1' * 64},
            'foreign_keys': {'count': 4, 'sha256': '1' * 64},
        },
        'foreign_keys_valid': True,
    }


def config_payload(source_port=3306, recovery_port=3307):
    return {
        'schema_version': 1,
        'engine': 'MariaDB',
        'engine_version': '10.11.14-MariaDB',
        'source': {
            'host': '127.0.0.1',
            'port': source_port,
            'database': 'ventas_demo',
            'options_file': 'database-origin/client.cnf',
        },
        'recovery': {
            'host': '127.0.0.1',
            'port': recovery_port,
            'database': 'ventas_demo',
            'options_file': 'database-recovery/client.cnf',
        },
        'tools': {'mariadb': '/bin/true', 'mariadb_dump': '/bin/true'},
    }


def write_options(path, port):
    path.parent.mkdir(mode=0o700, exist_ok=True)
    path.write_text(
        f'[client]\nhost=127.0.0.1\nprotocol=tcp\nport={port}\nuser=lab\npassword={PASSWORD_MARKER}\n'
    )
    path.chmod(0o600)


@pytest.fixture
def workspace(tmp_path):
    return Phase92DatabaseWorkspace(root=tmp_path / 'phase92', hold_path=tmp_path / 'RESOURCE-HOLD')


@pytest.fixture
def prepared(workspace):
    prepare_database_lab(workspace)
    return workspace


def configure(workspace, payload=None):
    payload = payload or config_payload()
    workspace.write_json(workspace.database_config, payload)
    workspace.database_config.chmod(0o600)
    write_options(workspace.root / 'database-origin/client.cnf', payload['source']['port'])
    write_options(workspace.root / 'database-recovery/client.cnf', payload['recovery']['port'])


def fake_dump(workspace, config, output_path, *, timeout=None):
    with gzip.open(output_path, 'wb') as stream:
        stream.write(FIXTURE.read_bytes())
    return inspect_sql_dump(
        output_path,
        max_compressed=workspace.limits.max_dump_bytes,
        max_uncompressed=workspace.limits.max_dump_uncompressed_bytes,
    )


def patch_database(monkeypatch):
    monkeypatch.setattr(database_engine, 'preflight_source', lambda workspace, config: {'version': '10.11.14-MariaDB', 'tables': 7, 'nontransactional_tables': 0})
    monkeypatch.setattr(database_engine, 'run_inventory', lambda workspace, endpoint, tools, timeout=None: fake_inventory())
    monkeypatch.setattr(database_engine, 'routine_counts', lambda workspace, endpoint, tools: {'PROCEDURE': 1, 'FUNCTION': 1})
    monkeypatch.setattr(database_engine, 'stream_dump_to_gzip', fake_dump)
    monkeypatch.setattr(database_engine, 'destination_state', lambda workspace, config: {'event_scheduler': 'OFF', 'tables': 0, 'routines': 0, 'events': 0})
    monkeypatch.setattr(database_engine, 'run_import', lambda workspace, config, dump_path: {'returncode': 0})
    monkeypatch.setattr(
        database_engine,
        'run_functional_checks',
        lambda workspace, endpoint, tools, checks: [
            {'name': item['name'], 'passed': True, 'actual': item['expected'], 'expected': item['expected']}
            for item in checks
        ],
    )


def run_prepared_backup(workspace):
    configure(workspace)
    job = create_database_job(workspace)
    assert job['type'] == 'DATABASE'
    result = run_database_backup(workspace, job_id=job['id'])
    return job['id'], result


def test_phase92_prepare_isolates_database_workspace(prepared):
    assert prepared.database_path.is_file()
    assert prepared.fixture_path.is_file()
    assert prepared.expected_inventory_path.is_file()
    assert prepared.hold_active() is False
    assert prepared.usage_bytes() > 0


def test_phase92_config_rejects_non_loopback_and_same_endpoint(prepared):
    configure(prepared)
    payload = config_payload()
    payload['source']['host'] = '10.0.0.5'
    prepared.write_json(prepared.database_config, payload)
    with pytest.raises(LabError, match='loopback'):
        load_database_config(prepared, require_options=False)

    configure(prepared, config_payload(recovery_port=3306))
    with pytest.raises(LabError, match='independent MariaDB'):
        load_database_config(prepared, require_options=False)


def test_phase92_options_require_private_permissions(prepared):
    configure(prepared)
    options = prepared.root / 'database-origin/client.cnf'
    options.chmod(0o644)
    with pytest.raises(LabError, match='0600'):
        load_database_config(prepared, require_options=True)


def test_phase92_socket_options_are_confined_to_the_private_directory(prepared):
    configure(prepared)
    origin = prepared.root / 'database-origin/client.cnf'
    origin.write_text(
        f'[client]\nhost=127.0.0.1\nprotocol=socket\nsocket={prepared.root / "database-origin/mariadb.sock"}\n'
        f'port=3306\nuser=lab\npassword={PASSWORD_MARKER}\n'
    )
    origin.chmod(0o600)
    loaded = load_database_config(prepared, require_options=True)
    assert loaded.source.options_file == origin

    origin.write_text(
        f'[client]\nhost=127.0.0.1\nprotocol=socket\nsocket={prepared.root / "database-recovery/mariadb.sock"}\n'
        f'port=3306\nuser=lab\npassword={PASSWORD_MARKER}\n'
    )
    origin.chmod(0o600)
    with pytest.raises(LabError, match='mariadb.sock'):
        load_database_config(prepared, require_options=True)

    origin.write_text(
        f'[client]\nhost=127.0.0.1\nprotocol=socket\nport=3306\nuser=lab\npassword={PASSWORD_MARKER}\n'
    )
    origin.chmod(0o600)
    with pytest.raises(LabError, match='mariadb.sock'):
        load_database_config(prepared, require_options=True)


def test_phase92_import_sends_the_decompressed_dump(monkeypatch, tmp_path):
    payload = b'-- deterministic fixture\nSELECT 1;\n'
    dump = tmp_path / 'database.sql.gz'
    with gzip.GzipFile(str(dump), 'wb', compresslevel=6, mtime=0) as stream:
        stream.write(payload)
    captured = {}

    def fake_run(command, **kwargs):
        captured['command'] = command
        captured['input'] = kwargs['input']
        return SimpleNamespace(returncode=0)

    monkeypatch.setattr(database_tools.subprocess, 'run', fake_run)
    monkeypatch.setattr(database_tools, 'import_command', lambda endpoint, tools: ['mariadb'])
    monkeypatch.setattr(database_tools, '_tool_environment', lambda tools: {})
    workspace = SimpleNamespace(limits=SimpleNamespace(max_dump_uncompressed_bytes=1024, timeout_seconds=5))
    config = SimpleNamespace(
        source=SimpleNamespace(database='ventas_demo'),
        recovery=SimpleNamespace(database='ventas_demo'),
        tools=SimpleNamespace(),
    )

    assert database_tools.run_import(workspace, config, dump) == {'returncode': 0}
    assert captured['command'] == ['mariadb']
    assert captured['input'] == payload


def test_phase92_dump_scanner_rejects_incomplete_and_client_commands(tmp_path):
    complete = tmp_path / 'complete.sql.gz'
    with gzip.open(complete, 'wb') as stream:
        stream.write(FIXTURE.read_bytes())
    inspected = inspect_sql_dump(complete, max_compressed=1024 * 1024, max_uncompressed=8 * 1024 * 1024)
    assert inspected['completion_marker'] is True
    assert inspected['has_create_table'] is True

    incomplete = tmp_path / 'incomplete.sql.gz'
    content = FIXTURE.read_text(encoding='utf-8').replace('-- Dump completed on 2026-01-10 10:00:00', '')
    with gzip.open(incomplete, 'wb') as stream:
        stream.write(content.encode())
    with pytest.raises(LabError, match='completion marker'):
        inspect_sql_dump(incomplete, max_compressed=1024 * 1024, max_uncompressed=8 * 1024 * 1024)

    forbidden = tmp_path / 'forbidden.sql.gz'
    with gzip.open(forbidden, 'wb') as stream:
        stream.write(b'\\! touch /tmp/phase92-should-not-exist\n-- Dump completed on 2026-01-10 10:00:00\n')
    with pytest.raises(LabError, match='client command'):
        inspect_sql_dump(forbidden, max_compressed=1024 * 1024, max_uncompressed=8 * 1024 * 1024)


def test_phase92_backup_requires_authorization_when_hold_active(workspace, tmp_path, monkeypatch):
    hold = tmp_path / 'HOLD'
    hold.write_text('hold')
    workspace.hold_path = hold
    prepare_database_lab(workspace, authorized=True)
    configure(workspace)
    with pytest.raises(LabError, match='RESOURCE-HOLD'):
        create_database_job(workspace)


def test_phase92_backup_and_recovery_without_mariadb(prepared, monkeypatch):
    patch_database(monkeypatch)
    artifact_id, backup = run_prepared_backup(prepared)
    assert backup['status'] == 'COMPLETED'
    assert backup['database']['tables'] == 6
    assert backup['database']['rows'] == 23
    assert backup['artifact']['database']['engine'] == 'MariaDB'
    assert verify_final_artifact(prepared, artifact_id).manifest['kind'] == 'backup-sentinel-database-local-lab'
    assert not any(path.suffix in {'.sql', '.gz'} for path in prepared.staging.rglob('*'))
    report_text = (prepared.reports / f'{artifact_id}.json').read_text(encoding='utf-8')
    assert PASSWORD_MARKER not in report_text
    sqlite_bytes = prepared.database_path.read_bytes()
    assert PASSWORD_MARKER.encode() not in sqlite_bytes

    with database_engine._session(prepared) as session:
        artifact = session.get(BackupArtifact, uuid.UUID(artifact_id))
        assert artifact.backup_type is JobType.DATABASE
        assert artifact.database_metadata.tables == 6
        assert artifact.database_metadata.rows == 23

    request = create_database_recovery_request(prepared, artifact_id=artifact_id)
    result = execute_database_recovery(prepared, request_id=request['id'], source_stopped=True)
    assert result['status'] == 'COMPLETED'
    assert result['verification'] == 'VERIFIED'
    assert result['tables_restored'] == 6
    assert result['rows_restored'] == 23
    assert not any(path.name.startswith('decrypt-') for path in prepared.staging.iterdir())
    with database_engine._session(prepared) as session:
        stored = session.get(RestoreRequest, uuid.UUID(request['id']))
        assert stored.status is RestoreStatus.COMPLETED
        assert stored.verification_result is RestoreVerification.VERIFIED
        assert stored.database_recovery.import_completed is True
        assert stored.database_recovery.partial_database_retained is False


def test_phase92_recovery_requires_source_stopped_attestation(prepared, monkeypatch):
    patch_database(monkeypatch)
    artifact_id, _backup = run_prepared_backup(prepared)
    request = create_database_recovery_request(prepared, artifact_id=artifact_id)
    with pytest.raises(LabError, match='source-stopped'):
        execute_database_recovery(prepared, request_id=request['id'], source_stopped=False)
    with database_engine._session(prepared) as session:
        stored = session.get(RestoreRequest, uuid.UUID(request['id']))
        assert stored.status is RestoreStatus.REQUESTED


def test_phase92_tampered_ciphertext_blocks_recovery(prepared, monkeypatch):
    patch_database(monkeypatch)
    artifact_id, _backup = run_prepared_backup(prepared)
    request = create_database_recovery_request(prepared, artifact_id=artifact_id)
    payload = prepared.repository / artifact_id / 'payload.age'
    payload.write_bytes(payload.read_bytes() + b'x')
    with pytest.raises(LabError):
        execute_database_recovery(prepared, request_id=request['id'], source_stopped=True)
    with database_engine._session(prepared) as session:
        stored = session.get(RestoreRequest, uuid.UUID(request['id']))
        assert stored.status is RestoreStatus.FAILED
        assert stored.database_recovery.partial_database_retained is False


def test_phase92_prepare_is_idempotent_and_rejects_fixture_drift(prepared):
    again = prepare_database_lab(prepared)
    assert again['fixture_copied'] is False
    prepared.fixture_path.write_bytes(FIXTURE.read_bytes() + b'\n')
    with pytest.raises(LabError, match='fixture differs'):
        prepare_database_lab(prepared)


def test_phase92_config_rejects_extra_client_options_and_missing_file(prepared):
    configure(prepared)
    options = prepared.root / 'database-origin/client.cnf'
    options.write_text(options.read_text(encoding='utf-8') + 'compress=1\n')
    with pytest.raises(LabError, match='closed'):
        load_database_config(prepared, require_options=True)
    options.unlink()
    with pytest.raises(LabError, match='missing or unsafe'):
        load_database_config(prepared, require_options=True)


def test_phase92_dump_scanner_rejects_size_and_invalid_gzip(tmp_path):
    invalid = tmp_path / 'invalid.sql.gz'
    invalid.write_bytes(b'not-a-gzip-stream')
    with pytest.raises(LabError, match='valid gzip'):
        inspect_sql_dump(invalid, max_compressed=1024, max_uncompressed=1024)
    complete = tmp_path / 'complete.sql.gz'
    with gzip.open(complete, 'wb') as stream:
        stream.write(FIXTURE.read_bytes())
    with pytest.raises(LabError, match='expanded SQL dump'):
        inspect_sql_dump(complete, max_compressed=1024 * 1024, max_uncompressed=100)
    with pytest.raises(LabError, match='compressed SQL dump'):
        inspect_sql_dump(complete, max_compressed=10, max_uncompressed=1024 * 1024)


def test_phase92_dump_command_uses_private_options_and_no_shell(prepared):
    configure(prepared)
    config = load_database_config(prepared, require_options=True, require_tools=True)
    command = dump_command(config)
    assert command[0].endswith('/true')
    assert f'--defaults-file={prepared.root / "database-origin/client.cnf"}' in command
    assert '--single-transaction' in command
    assert '--skip-lock-tables' in command
    assert config.source.database in command
    assert PASSWORD_MARKER not in command
    assert all('\n' not in argument and ';' not in argument for argument in command)


def test_phase92_job_is_reused_and_only_fixture_database_is_authorized(prepared):
    configure(prepared)
    first = create_database_job(prepared)
    second = create_database_job(prepared)
    assert first['created'] is True
    assert second['reused'] is True
    assert second['id'] == first['id']
    payload = config_payload()
    payload['source']['database'] = 'otra_base'
    payload['recovery']['database'] = 'otra_base'
    configure(prepared, payload)
    with pytest.raises(LabError, match='Only the Phase 9.2 fixture database'):
        create_database_job(prepared)


def test_phase92_recovery_request_rejects_unsafe_destination_and_missing_artifact(prepared):
    configure(prepared)
    with pytest.raises(LabError, match='only authorized database recovery destination'):
        create_database_recovery_request(
            prepared,
            artifact_id=str(uuid.uuid4()),
            destination='recovery/../escape',
        )
    with pytest.raises(LabError, match='not registered'):
        create_database_recovery_request(prepared, artifact_id=str(uuid.uuid4()))


def test_phase92_completed_recovery_is_not_re_executed(prepared, monkeypatch):
    patch_database(monkeypatch)
    artifact_id, _backup = run_prepared_backup(prepared)
    request = create_database_recovery_request(prepared, artifact_id=artifact_id)
    execute_database_recovery(prepared, request_id=request['id'], source_stopped=True)
    again = execute_database_recovery(prepared, request_id=request['id'], source_stopped=True)
    assert again['reused'] is True
    assert again['executed'] is False


def test_phase92_tampered_signed_manifest_blocks_recovery(prepared, monkeypatch):
    patch_database(monkeypatch)
    artifact_id, _backup = run_prepared_backup(prepared)
    request = create_database_recovery_request(prepared, artifact_id=artifact_id)
    manifest = prepared.repository / artifact_id / 'secure-manifest.json'
    manifest.write_bytes(manifest.read_bytes() + b' ')
    with pytest.raises(LabError):
        execute_database_recovery(prepared, request_id=request['id'], source_stopped=True)
    with database_engine._session(prepared) as session:
        stored = session.get(RestoreRequest, uuid.UUID(request['id']))
        assert stored.status is RestoreStatus.FAILED
        assert stored.database_recovery.partial_database_retained is False


def test_phase92_clean_failed_recovery_allows_a_new_request(prepared, monkeypatch):
    patch_database(monkeypatch)
    artifact_id, _backup = run_prepared_backup(prepared)
    first = create_database_recovery_request(prepared, artifact_id=artifact_id)
    manifest = prepared.repository / artifact_id / 'secure-manifest.json'
    manifest.write_bytes(manifest.read_bytes() + b' ')
    with pytest.raises(LabError):
        execute_database_recovery(prepared, request_id=first['id'], source_stopped=True)
    second = create_database_recovery_request(prepared, artifact_id=artifact_id)
    assert second['reused'] is False
    assert second['id'] != first['id']
    assert second['status'] == 'REQUESTED'


def test_phase92_has_no_mariadb_service_and_scheduler_maps_database():
    assert not Path('/tmp/phase92-should-not-exist').exists()
    assert AutomationTaskType.BACKUP_DATABASE in LOCAL_LAB_TASKS
    assert LOCAL_LAB_JOB_TYPES[AutomationTaskType.BACKUP_DATABASE] is JobType.DATABASE
