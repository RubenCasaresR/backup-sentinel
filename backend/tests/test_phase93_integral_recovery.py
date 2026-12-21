"""Focused Phase 9.3 integral Recovery Set tests without a MariaDB server."""
import gzip
import json
import shutil
import uuid
from pathlib import Path
from types import SimpleNamespace

import pytest

from backend.app.lab import phase93
from backend.app.lab.database_secure import build_database_package
from backend.app.lab.database_tools import inspect_sql_dump, load_database_config
from backend.app.lab.phase93 import (
    PHASE93_SYSTEM_ID,
    capture_files,
    configure_database,
    prepare_phase93,
    recover_database,
    recover_files,
    verify_integral_consistency,
)
from backend.app.lab.phase93_workspace import (
    Phase93DatabaseWorkspace,
    Phase93FileWorkspace,
)
from backend.app.lab.recovery_set import (
    build_recovery_set,
    copy_recovery_set,
    verify_recovery_set,
)
from backend.app.lab.secure import ensure_keys, publish_final_artifact
from backend.app.lab.workspace import REPO_ROOT, LabError

FIXTURE = REPO_ROOT / 'backend' / 'app' / 'lab' / 'fixtures' / 'phase92_ventas_demo.sql'
EXPECTED = json.loads(
    (REPO_ROOT / 'backend' / 'app' / 'lab' / 'fixtures' / 'phase92_ventas_demo.expected.json').read_text(
        encoding='utf-8'
    )
)
ZERO = '0' * 64


class _FakeSource:
    database = 'ventas_demo'

    def instance_sha256(self):
        return 'b' * 64


class _FakeConfig:
    engine_version = '10.11.14-MariaDB-0ubuntu0.24.04.1'
    source = _FakeSource()


def _synthetic_inventory():
    tables = {
        name: {'rows': rows, 'sha256': ZERO}
        for name, rows in EXPECTED['expected']['tables'].items()
    }
    metadata = {
        'columns': {'count': 0, 'sha256': ZERO},
        'views': {'count': 1, 'sha256': ZERO},
        'triggers': {'count': 1, 'sha256': ZERO},
        'routines': {'count': 2, 'sha256': ZERO},
        'events': {'count': 1, 'sha256': ZERO},
        'foreign_keys': {'count': 4, 'sha256': ZERO},
    }
    return {'tables': tables, 'metadata': metadata, 'foreign_keys_valid': True}


def _build_synthetic_database_artifact(workspace):
    backup_id = str(uuid.uuid4())
    job_id = str(uuid.uuid4())
    run_dir = workspace.staging / f'{backup_id}-synthetic'
    plain = run_dir / 'plain'
    plain.mkdir(mode=0o700, parents=True)
    dump_path = plain / 'database.sql.gz'
    with gzip.GzipFile(str(dump_path), 'wb', compresslevel=6, mtime=0) as stream:
        stream.write(FIXTURE.read_bytes())
    dump_info = inspect_sql_dump(
        dump_path,
        max_compressed=workspace.limits.max_dump_bytes,
        max_uncompressed=workspace.limits.max_dump_uncompressed_bytes,
    )
    package = build_database_package(
        workspace,
        backup_id=backup_id,
        job_id=job_id,
        system_id=PHASE93_SYSTEM_ID,
        config=_FakeConfig(),
        preflight={
            'version': '10.11.14-MariaDB-0ubuntu0.24.04.1',
            'tables': 6,
            'nontransactional_tables': 0,
        },
        inventory=_synthetic_inventory(),
        routines={'PROCEDURE': 1, 'FUNCTION': 1},
        dump_info=dump_info,
        keys=ensure_keys(workspace),
        plain_dir=plain,
    )
    published = publish_final_artifact(
        workspace,
        package.bundle_dir,
        package.manifest_path,
        package.manifest_signature_path,
        backup_id,
    )
    shutil.rmtree(run_dir, ignore_errors=True)
    return backup_id, published


@pytest.fixture()
def lab(tmp_path):
    root = tmp_path / 'phase93'
    prepared = prepare_phase93(root, authorized=True)
    configure_database(
        root,
        source_port=3318,
        recovery_port=3319,
        password='phase93-not-a-real-secret',
        tools_dir=REPO_ROOT / '.lab' / 'tools' / 'mariadb' / 'bin',
        authorized=True,
    )
    captured = capture_files(root, authorized=True)
    file_workspace = Phase93FileWorkspace(root=root / 'capture' / 'files')
    database_workspace = Phase93DatabaseWorkspace(root=root / 'capture' / 'database')
    database_id, database_bundle = _build_synthetic_database_artifact(database_workspace)
    file_bundle = file_workspace.repository / captured['artifact_id']
    built = build_recovery_set(
        file_workspace,
        root / 'recovery-sets',
        members=[
            {
                'role': 'files',
                'bundle': file_bundle,
                'manifest': file_bundle / 'secure-manifest.json',
                'signature': file_bundle / 'secure-manifest.sig',
            },
            {
                'role': 'database',
                'bundle': database_bundle,
                'manifest': database_bundle / 'secure-manifest.json',
                'signature': database_bundle / 'secure-manifest.sig',
            },
        ],
        capture_id='phase93-integral-pytest',
        capture_label='phase93-integral-001',
        capture_started_at='2026-12-11T00:00:00+00:00',
        capture_completed_at='2026-12-11T00:00:01+00:00',
        authorized=True,
        workspaces={'files': file_workspace, 'database': database_workspace},
    )
    copied = copy_recovery_set(
        Path(built['root']),
        root / 'isolated-copy',
        expected_trust_sha256=built['trust_sha256'],
        authorized=True,
    )
    yield SimpleNamespace(
        root=root,
        prepared=prepared,
        captured=captured,
        built=built,
        copied=copied,
        file_workspace=file_workspace,
        database_workspace=database_workspace,
        file_artifact_id=captured['artifact_id'],
        database_artifact_id=database_id,
        set_id=built['recovery_set_id'],
        set_root=Path(built['root']),
        set_copy_root=Path(copied['root']),
        trust_sha256=built['trust_sha256'],
    )
    shutil.rmtree(root, ignore_errors=True)


def test_prepare_and_capture_create_common_identity_and_reports(lab):
    assert lab.prepared['status'] == 'PREPARED'
    assert lab.prepared['system_id'] == PHASE93_SYSTEM_ID
    assert lab.prepared['maria_instances_started'] == 0
    assert lab.captured['status'] == 'COMPLETED'
    assert lab.captured['role'] == 'files'
    assert lab.captured['system_id'] == PHASE93_SYSTEM_ID
    assert (lab.file_workspace.reports / f"{lab.file_artifact_id}.json").is_file()
    assert (lab.root / 'key-custody' / 'recovery' / 'identity.agekey').is_file()
    assert (lab.root / 'config' / 'recovery-set-trust.json').is_file()


def test_recovery_set_contains_exactly_files_and_database(lab):
    verification = verify_recovery_set(lab.set_copy_root, expected_trust_sha256=lab.trust_sha256)
    assert verification['status'] == 'VERIFIED'
    assert sorted(item['role'] for item in verification['members']) == ['database', 'files']
    assert {item['role'] for item in verification['members']} == {'files', 'database'}
    assert verification['source_origin_private_key_required_for_recovery'] is False
    assert (lab.set_copy_root / 'recovery-set.json').is_file()
    assert (lab.set_copy_root / 'recovery-set.sig').is_file()
    assert (lab.set_copy_root / 'trust' / 'trusted-signing-public.pem').is_file()


def test_recovery_set_rejects_tampering_and_wrong_pin(lab, tmp_path):
    with pytest.raises(LabError) as pin_error:
        verify_recovery_set(lab.set_root, expected_trust_sha256='0' * 64)
    assert pin_error.value.code == 'recovery_set_trust_mismatch'

    tampered = tmp_path / 'tampered-set'
    shutil.copytree(lab.set_root, tampered)
    manifest = tampered / 'recovery-set.json'
    manifest.write_bytes(manifest.read_bytes() + b'\n')
    with pytest.raises(LabError) as tamper_error:
        verify_recovery_set(tampered, expected_trust_sha256=lab.trust_sha256)
    assert tamper_error.value.code == 'recovery_set_invalid'

    missing = tmp_path / 'missing-member'
    shutil.copytree(lab.set_root, missing)
    verification = verify_recovery_set(
        missing,
        expected_trust_sha256=lab.trust_sha256,
        expected_set_id=lab.set_id,
    )
    database_member = next(
        item for item in verification['manifest']['members']
        if item['role'] == 'database'
    )
    shutil.rmtree(missing / database_member['bundle_path'])
    with pytest.raises(LabError) as missing_error:
        verify_recovery_set(
            missing,
            expected_trust_sha256=lab.trust_sha256,
            expected_set_id=lab.set_id,
        )
    assert missing_error.value.code == 'recovery_set_member_missing'


def test_file_recovery_does_not_need_capture_or_origin(lab):
    shutil.rmtree(lab.root / 'capture' / 'files')
    recovered = recover_files(
        lab.root,
        set_id=lab.set_id,
        destination='restore/pytest-file-recovery',
        authorized=True,
        expected_trust_sha256=lab.trust_sha256,
    )
    assert recovered['status'] == 'COMPLETED'
    assert recovered['verification'] == 'VERIFIED'
    assert recovered['source_origin_private_key_used'] is False
    restored = Path(recovered['destination_path'])
    assert (restored / 'config' / 'aplicacion.json').is_file()
    assert (restored / 'datos' / 'productos.csv').is_file()
    assert (restored / 'documentos' / 'pedido-1.txt').is_file()
    assert (restored / 'inventario' / 'movimientos.csv').is_file()
    assert (restored / 'web' / 'index.html').is_file()


def test_database_recovery_setup_uses_custody_and_expected_fixture(lab, monkeypatch):
    calls = {}

    def fake_execute(workspace, *, request_id, source_stopped=False, authorized=False):
        calls['workspace'] = workspace
        calls['request_id'] = request_id
        calls['source_stopped'] = source_stopped
        return {'id': str(request_id), 'status': 'COMPLETED', 'verification': 'VERIFIED', 'executed': True}

    monkeypatch.setattr(phase93, 'execute_database_recovery', fake_execute)
    recovered = recover_database(
        lab.root,
        set_id=lab.set_id,
        authorized=True,
        expected_trust_sha256=lab.trust_sha256,
    )
    assert recovered['status'] == 'COMPLETED'
    assert recovered['source_database_contacted'] is False
    assert calls['source_stopped'] is True
    recovery_workspace = Phase93DatabaseWorkspace(root=lab.root / 'recovery' / 'database')
    assert recovery_workspace.expected_inventory_path.is_file()
    assert recovery_workspace.database_config.is_file()
    assert (recovery_workspace.database_origin / 'client.cnf').is_file()
    assert (recovery_workspace.database_recovery / 'client.cnf').is_file()
    recovery_config = load_database_config(
        recovery_workspace,
        require_options=True,
        require_tools=True,
    )
    assert recovery_config.recovery.options_file == recovery_workspace.database_recovery / 'client.cnf'
    recovery_options = (recovery_workspace.database_recovery / 'client.cnf').read_text(encoding='utf-8')
    assert 'host=localhost\n' in recovery_options
    assert 'protocol=socket\n' in recovery_options
    assert f'socket={recovery_workspace.database_recovery / "mariadb.sock"}' in recovery_options
    assert 'capture/database' not in recovery_options
    assert (recovery_workspace.repository / lab.database_artifact_id).is_dir()
    assert (recovery_workspace.trust / 'trusted-signing-public.pem').is_file()
    assert (recovery_workspace.receiver_keys / 'identity.agekey').is_file()
    assert not (recovery_workspace.origin_keys / 'signing-private.pem').exists()


def test_consistency_checks_compare_files_and_database(lab, monkeypatch):
    recovered = recover_files(
        lab.root,
        set_id=lab.set_id,
        destination='restore/pytest-consistency',
        authorized=True,
        expected_trust_sha256=lab.trust_sha256,
    )
    values = iter([
        '1|TEC-001|Teclado compacto|25.50\n2|RAT-001|Ratón inalámbrico|15.00\n3|MON-001|Monitor LED|120.00',
        '66.00',
        '4|23',
    ])
    monkeypatch.setattr(phase93, '_query_database', lambda workspace, sql: next(values))
    result = verify_integral_consistency(
        lab.root,
        set_id=lab.set_id,
        file_destination=recovered['destination_path'],
        database_workspace=lab.database_workspace,
        expected_trust_sha256=lab.trust_sha256,
    )
    assert result['status'] == 'PASS'
    assert [item['name'] for item in result['checks']] == [
        'application_system_identity',
        'files_products_match_database',
        'order_document_matches_database',
        'inventory_files_match_database',
    ]
    assert all(item['passed'] for item in result['checks'])
    assert result['cross_engine_transaction_claimed'] is False


def test_consistency_detects_database_drift(lab, monkeypatch):
    recovered = recover_files(
        lab.root,
        set_id=lab.set_id,
        destination='restore/pytest-consistency-drift',
        authorized=True,
        expected_trust_sha256=lab.trust_sha256,
    )
    values = iter([
        '1|TEC-001|Teclado compacto|25.50\n2|RAT-001|Ratón inalámbrico|15.00\n3|MON-001|Monitor LED|120.00',
        '99.99',
        '4|23',
    ])
    monkeypatch.setattr(phase93, '_query_database', lambda workspace, sql: next(values))
    result = verify_integral_consistency(
        lab.root,
        set_id=lab.set_id,
        file_destination=recovered['destination_path'],
        database_workspace=lab.database_workspace,
        expected_trust_sha256=lab.trust_sha256,
    )
    assert result['status'] == 'FAILED'
    failed = {item['name'] for item in result['checks'] if not item['passed']}
    assert failed == {'order_document_matches_database'}
