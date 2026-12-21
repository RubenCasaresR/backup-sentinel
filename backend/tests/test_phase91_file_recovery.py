"""Focused Phase 9.1 physical file-recovery, isolation and safety tests."""
import hashlib
import json
import os
import shutil
import subprocess
import uuid
from pathlib import Path

import pytest
from sqlalchemy import select

from backend.app.lab import recovery_engine
from backend.app.lab.archive import FileRecord
from backend.app.lab.phase91 import main as phase91_main
from backend.app.lab.recovery_engine import (
    _session,
    _verify_tree,
    create_recovery_request,
    execute_recovery,
    inspect_interrupted,
    list_artifacts,
    prepare_recovery_lab,
    read_report,
    reconcile,
    recovery_status,
    verify_recovery,
)
from backend.app.lab.recovery_workspace import Phase91RecoveryWorkspace
from backend.app.lab.secure import _keygen_binary
from backend.app.lab.workspace import REPO_ROOT, LabError, LabLimits
from backend.app.models.entities import AuditEvent, BackupArtifact, RestoreRequest
from backend.app.models.enums import ExecutionMode, RestoreStatus

OFFICIAL_ROOT = REPO_ROOT / '.lab' / 'phase83'
OFFICIAL_ARTIFACT = '3c9f0bc5-76dd-4800-81a1-4e0fbd6e09d4'
OFFICIAL_SHA = '5fb09acd9f49495d85308bb20a3978e232832ea24e92b697b600f423cfe2e003'


def _workspace(limits=None):
    root = REPO_ROOT / '.lab' / f'phase91-pytest-{uuid.uuid4().hex[:10]}'
    return Phase91RecoveryWorkspace(root, limits=limits)


def _prepared(workspace):
    return prepare_recovery_lab(
        workspace,
        source_root=str(OFFICIAL_ROOT),
        artifact_id=OFFICIAL_ARTIFACT,
        expected_sha256=OFFICIAL_SHA,
        authorized=True,
    )


def _request(workspace, destination=None):
    return create_recovery_request(
        workspace,
        artifact_id=OFFICIAL_ARTIFACT,
        destination=destination,
        authorized=True,
    )


def _execute(workspace, request):
    return execute_recovery(workspace, request_id=request['id'], authorized=True)


def _tree_digest(root):
    digest = hashlib.sha256()
    for path in sorted(Path(root).rglob('*')):
        if path.is_symlink() or not path.is_file():
            continue
        digest.update(path.relative_to(root).as_posix().encode())
        digest.update(path.read_bytes())
    return digest.hexdigest()


def _clone_source():
    root = REPO_ROOT / '.lab' / f'phase83-pytest-{uuid.uuid4().hex[:10]}'
    source_bundle = OFFICIAL_ROOT / 'repository' / OFFICIAL_ARTIFACT
    (root / 'keys').mkdir(parents=True, mode=0o700)
    (root / 'repository').mkdir(mode=0o700)
    shutil.copytree(OFFICIAL_ROOT / 'keys' / 'trust', root / 'keys' / 'trust')
    shutil.copytree(OFFICIAL_ROOT / 'keys' / 'receiver', root / 'keys' / 'receiver')
    shutil.copytree(source_bundle, root / 'repository' / OFFICIAL_ARTIFACT)
    return root


@pytest.fixture()
def workspace():
    value = _workspace()
    yield value
    shutil.rmtree(value.root, ignore_errors=True)


@pytest.fixture()
def prepared_workspace(workspace):
    _prepared(workspace)
    return workspace


def test_phase91_workspace_rejects_unsafe_roots(tmp_path):
    with pytest.raises(LabError) as outside:
        Phase91RecoveryWorkspace.from_environment(str(tmp_path / 'phase91-outside'))
    assert outside.value.code == 'unsafe_lab_root'
    with pytest.raises(LabError) as wrong_phase:
        Phase91RecoveryWorkspace.from_environment(str(REPO_ROOT / '.lab' / 'phase82-pytest'))
    assert wrong_phase.value.code == 'unsafe_lab_root'


def test_prepare_copies_evidence_and_trust_without_origin_private_key(prepared_workspace):
    workspace = prepared_workspace
    assert (workspace.repository / OFFICIAL_ARTIFACT / 'payload.age').is_file()
    assert (workspace.trust / 'trusted-signing-public.pem').is_file()
    assert (workspace.receiver_keys / 'identity.agekey').is_file()
    assert not (workspace.keys / 'origin' / 'signing-private.pem').exists()
    assert not (workspace.keys / 'worker' / 'ack-private.pem').exists()
    assert not (workspace.root / 'tls').exists()
    result = list_artifacts(workspace)
    assert result['count'] == 1
    assert result['artifacts'][0]['id'] == OFFICIAL_ARTIFACT
    assert result['artifacts'][0]['eligible_for_local_recovery'] is True
    assert result['artifacts'][0]['sha256'] == OFFICIAL_SHA


def test_prepare_is_idempotent_and_does_not_need_source_after_copy(workspace):
    source = _clone_source()
    try:
        first = prepare_recovery_lab(
            workspace, source_root=str(source), artifact_id=OFFICIAL_ARTIFACT,
            expected_sha256=OFFICIAL_SHA, authorized=True,
        )
        assert first['copied'] is True
        shutil.rmtree(source)
        second = prepare_recovery_lab(
            workspace, source_root=str(source), artifact_id=OFFICIAL_ARTIFACT,
            expected_sha256=OFFICIAL_SHA, authorized=True,
        )
        assert second['copied'] is False
        assert second['artifact']['id'] == first['artifact']['id']
    finally:
        shutil.rmtree(source, ignore_errors=True)


def test_prepare_rejects_tampered_source_payload(workspace):
    source = _clone_source()
    try:
        payload = source / 'repository' / OFFICIAL_ARTIFACT / 'payload.age'
        data = bytearray(payload.read_bytes())
        data[20] ^= 1
        payload.write_bytes(data)
        with pytest.raises(LabError) as error:
            prepare_recovery_lab(workspace, source_root=str(source), artifact_id=OFFICIAL_ARTIFACT, authorized=True)
        assert error.value.code in {'ciphertext_checksum_mismatch', 'manifest_signature_invalid'}
        assert not (workspace.repository / OFFICIAL_ARTIFACT).exists()
    finally:
        shutil.rmtree(source, ignore_errors=True)


def test_prepare_rejects_independent_checksum_mismatch(workspace):
    with pytest.raises(LabError) as error:
        prepare_recovery_lab(
            workspace, source_root=str(OFFICIAL_ROOT), artifact_id=OFFICIAL_ARTIFACT,
            expected_sha256='0' * 64, authorized=True,
        )
    assert error.value.code == 'artifact_expected_checksum_mismatch'


def test_request_and_execute_require_hold_authorization(workspace):
    hold = workspace.root.parent / f'{workspace.root.name}-HOLD'
    hold.write_text('hold', encoding='utf-8')
    guarded = Phase91RecoveryWorkspace(workspace.root, hold_path=hold)
    try:
        _prepared(guarded)
        with pytest.raises(LabError) as request_error:
            create_recovery_request(guarded, artifact_id=OFFICIAL_ARTIFACT, authorized=False)
        assert request_error.value.code == 'hold_active'
        with pytest.raises(LabError) as execute_error:
            execute_recovery(guarded, request_id=str(uuid.uuid4()), authorized=False)
        assert execute_error.value.code == 'hold_active'
    finally:
        hold.unlink(missing_ok=True)


@pytest.mark.parametrize('destination', ['/absolute', 'restore/../escape', 'restore/a/b', 'other/path'])
def test_request_rejects_unsafe_destinations(prepared_workspace, destination):
    with pytest.raises(LabError) as error:
        _request(prepared_workspace, destination=destination)
    assert error.value.code in {'invalid_recovery_destination', 'destination_already_requested'}


def test_request_defaults_to_a_new_child_of_restore(prepared_workspace):
    result = _request(prepared_workspace)
    assert result['destination'].startswith('restore/')
    assert result['destination'].count('/') == 1
    assert result['status'] == 'REQUESTED'
    assert result['provenance'] == ExecutionMode.LOCAL_LAB.value


def test_completed_request_is_not_re_executed(prepared_workspace):
    request = _request(prepared_workspace)
    completed = _execute(prepared_workspace, request)
    assert completed['status'] == 'COMPLETED'
    report = prepared_workspace.reports / f"{request['id']}.json"
    before = (report.stat().st_mtime_ns, hashlib.sha256(report.read_bytes()).hexdigest())
    second = _execute(prepared_workspace, request)
    after = (report.stat().st_mtime_ns, hashlib.sha256(report.read_bytes()).hexdigest())
    assert second['status'] == 'COMPLETED'
    assert second['reused'] is True
    assert second['executed'] is False
    assert before == after


def test_new_recovery_requires_a_new_request_and_destination(prepared_workspace):
    request = _request(prepared_workspace, destination='restore/unique-one')
    assert _execute(prepared_workspace, request)['status'] == 'COMPLETED'
    with pytest.raises(LabError) as same:
        _request(prepared_workspace, destination='restore/unique-one')
    assert same.value.code == 'destination_exists'
    second = _request(prepared_workspace, destination='restore/unique-two')
    assert second['status'] == 'REQUESTED'
    assert second['id'] != request['id']


def test_happy_path_publishes_verified_files_and_persistent_evidence(prepared_workspace):
    request = _request(prepared_workspace, destination='restore/happy')
    result = _execute(prepared_workspace, request)
    assert result['status'] == 'COMPLETED'
    assert result['files_restored'] == 5
    assert result['bytes_restored'] == 443
    final = prepared_workspace.restored / 'restore' / 'happy'
    assert sorted(path.relative_to(final).as_posix() for path in final.rglob('*') if path.is_file()) == [
        'config/parametros.json', 'datos/inventario.csv', 'documentos/nota.txt',
        'web/assets/estilo.css', 'web/index.html',
    ]
    report = read_report(prepared_workspace, request_id=request['id'])
    assert report['status'] == 'COMPLETED'
    assert report['verification']['files_restored'] == 5
    assert report['source']['job_id'] == '72a10bcd-c6dc-4dee-b888-f8e3136df422'
    with _session(prepared_workspace) as session:
        artifact = session.get(BackupArtifact, uuid.UUID(OFFICIAL_ARTIFACT))
        record = session.get(RestoreRequest, uuid.UUID(request['id']))
        assert artifact.catalog_status.value == 'RESTORED'
        assert artifact.recovery_status.value == 'COMPLETED'
        assert record.status is RestoreStatus.COMPLETED
        assert record.verification_result.value == 'VERIFIED'
        actions = set(session.scalars(select(AuditEvent.action)).all())
        assert {'recovery.requested', 'recovery.started', 'recovery.completed'}.issubset(actions)


def test_original_evidence_is_unchanged_by_copy_and_recovery():
    before = _tree_digest(OFFICIAL_ROOT)
    workspace = _workspace()
    try:
        _prepared(workspace)
        request = _request(workspace, destination='restore/original-safe')
        assert _execute(workspace, request)['status'] == 'COMPLETED'
    finally:
        shutil.rmtree(workspace.root, ignore_errors=True)
    assert _tree_digest(OFFICIAL_ROOT) == before


def test_source_workspace_can_be_unavailable_during_execution(workspace):
    source = _clone_source()
    try:
        prepare_recovery_lab(workspace, source_root=str(source), artifact_id=OFFICIAL_ARTIFACT, authorized=True)
        request = _request(workspace, destination='restore/no-source')
        shutil.rmtree(source)
        result = _execute(workspace, request)
        assert result['status'] == 'COMPLETED'
    finally:
        shutil.rmtree(source, ignore_errors=True)


def test_tampered_copied_payload_fails_without_publishing(prepared_workspace):
    request = _request(prepared_workspace, destination='restore/tampered-copy')
    payload = prepared_workspace.repository / OFFICIAL_ARTIFACT / 'payload.age'
    data = bytearray(payload.read_bytes())
    data[30] ^= 1
    payload.write_bytes(data)
    result = _execute(prepared_workspace, request)
    assert result['status'] == 'FAILED'
    assert result['failure_code'] in {'ciphertext_checksum_mismatch', 'ciphertext_size_mismatch'}
    assert not (prepared_workspace.restored / 'restore' / 'tampered-copy').exists()
    assert (prepared_workspace.reports / f"{request['id']}.json").is_file()


def test_wrong_age_identity_fails_without_publishing(prepared_workspace):
    request = _request(prepared_workspace, destination='restore/wrong-identity')
    wrong = prepared_workspace.staging / 'wrong.agekey'
    subprocess.run([_keygen_binary(), '-o', str(wrong)], check=True, capture_output=True)
    identity = prepared_workspace.receiver_keys / 'identity.agekey'
    os.chmod(identity, 0o600)
    identity.write_bytes(wrong.read_bytes())
    os.chmod(identity, 0o600)
    result = _execute(prepared_workspace, request)
    assert result['status'] == 'FAILED'
    assert result['failure_code'] in {'decryption_failed', 'decryption_size_limit'}
    assert not (prepared_workspace.restored / 'restore' / 'wrong-identity').exists()


def test_unknown_signing_key_fails_without_publishing(prepared_workspace):
    request = _request(prepared_workspace, destination='restore/unknown-signer')
    other_public = OFFICIAL_ROOT / 'keys' / 'worker' / 'ack-public.pem'
    trust = prepared_workspace.trust / 'trusted-signing-public.pem'
    trust.write_bytes(other_public.read_bytes())
    result = _execute(prepared_workspace, request)
    assert result['status'] == 'FAILED'
    assert result['failure_code'] in {'manifest_signature_invalid', 'transfer_signature_invalid'}
    assert not (prepared_workspace.restored / 'restore' / 'unknown-signer').exists()


def test_recovery_tree_rejects_symlinks(workspace):
    root = workspace.restored / 'restore' / 'symlink-unit'
    root.mkdir(parents=True)
    target = root / 'a'
    target.write_text('safe', encoding='utf-8')
    os.chmod(target, 0o600)
    os.symlink('a', root / 'link')
    with pytest.raises(LabError) as error:
        _verify_tree(workspace, root, (FileRecord('a', 4, hashlib.sha256(b'safe').hexdigest(), 0o600, 0),), ())
    assert error.value.code == 'recovery_symlink_rejected'


@pytest.mark.parametrize('mode', [0o666, 0o4755])
def test_recovery_tree_rejects_unsafe_permissions(workspace, mode):
    root = workspace.restored / 'restore' / 'mode-unit'
    root.mkdir(parents=True)
    target = root / 'a'
    target.write_text('safe', encoding='utf-8')
    os.chmod(target, 0o600)
    os.chmod(target, mode)
    with pytest.raises(LabError) as error:
        _verify_tree(workspace, root, (FileRecord('a', 4, hashlib.sha256(b'safe').hexdigest(), mode, 0),), ())
    assert error.value.code == 'recovery_permission_rejected'


def test_recovery_tree_rejects_unexpected_entries(workspace):
    root = workspace.restored / 'restore' / 'scope-unit'
    root.mkdir(parents=True)
    (root / 'a').write_text('safe', encoding='utf-8')
    (root / 'extra').write_text('unexpected', encoding='utf-8')
    os.chmod(root / 'a', 0o600)
    os.chmod(root / 'extra', 0o600)
    with pytest.raises(LabError) as error:
        _verify_tree(workspace, root, (FileRecord('a', 4, hashlib.sha256(b'safe').hexdigest(), 0o600, 0),), ())
    assert error.value.code == 'recovery_scope_mismatch'


def test_recovery_tree_enforces_file_count(workspace):
    limited = Phase91RecoveryWorkspace(workspace.root, limits=LabLimits(max_files=1))
    root = limited.restored / 'restore' / 'count-unit'
    root.mkdir(parents=True)
    (root / 'a').write_text('safe', encoding='utf-8')
    (root / 'b').write_text('safe', encoding='utf-8')
    os.chmod(root / 'a', 0o600)
    os.chmod(root / 'b', 0o600)
    digest = hashlib.sha256(b'safe').hexdigest()
    with pytest.raises(LabError) as error:
        _verify_tree(
            limited,
            root,
            (FileRecord('a', 4, digest, 0o600, 0), FileRecord('b', 4, digest, 0o600, 0)),
            (),
        )
    assert error.value.code in {'recovery_count_limit', 'recovery_scope_mismatch'}


def test_existing_destination_is_not_overwritten(prepared_workspace):
    request = _request(prepared_workspace, destination='restore/no-overwrite')
    final = prepared_workspace.restored / 'restore' / 'no-overwrite'
    final.mkdir(parents=True)
    marker = final / 'marker.txt'
    marker.write_text('original', encoding='utf-8')
    with pytest.raises(LabError) as error:
        _execute(prepared_workspace, request)
    assert error.value.code == 'destination_exists'
    assert marker.read_text(encoding='utf-8') == 'original'


def test_publish_failure_is_reported_without_partial_success(prepared_workspace, monkeypatch):
    request = _request(prepared_workspace, destination='restore/publish-failure')

    def fail_publish(source, destination):
        raise OSError(28, 'No space left on device')

    monkeypatch.setattr(prepared_workspace, 'publish_directory', fail_publish)
    result = _execute(prepared_workspace, request)
    assert result['status'] == 'FAILED'
    assert result['failure_code'] in {'OSError', 'publish_failed'}
    assert not (prepared_workspace.restored / 'restore' / 'publish-failure').exists()
    report = read_report(prepared_workspace, request_id=request['id'])
    assert report['failure']['destination_published'] is False


def test_post_publish_verification_failure_is_not_success(prepared_workspace, monkeypatch):
    request = _request(prepared_workspace, destination='restore/post-publish-failure')
    original = recovery_engine._verify_tree
    calls = {'count': 0}

    def flaky(*args, **kwargs):
        calls['count'] += 1
        if calls['count'] == 2:
            raise LabError('recovery_checksum_mismatch', 'Injected post-publication verification failure')
        return original(*args, **kwargs)

    monkeypatch.setattr(recovery_engine, '_verify_tree', flaky)
    result = _execute(prepared_workspace, request)
    assert result['status'] == 'FAILED'
    assert calls['count'] == 2
    assert (prepared_workspace.restored / 'restore' / 'post-publish-failure').is_dir()
    report = read_report(prepared_workspace, request_id=request['id'])
    assert report['status'] == 'FAILED'
    assert report['failure']['destination_published'] is True


def test_truncated_ciphertext_fails_before_publication(prepared_workspace):
    request = _request(prepared_workspace, destination='restore/truncated')
    payload = prepared_workspace.repository / OFFICIAL_ARTIFACT / 'payload.age'
    payload.write_bytes(payload.read_bytes()[:-1])
    result = _execute(prepared_workspace, request)
    assert result['status'] == 'FAILED'
    assert result['failure_code'] in {'ciphertext_size_mismatch', 'ciphertext_checksum_mismatch'}
    assert not (prepared_workspace.restored / 'restore' / 'truncated').exists()


def test_recovery_tree_timeout_is_explicit(workspace):
    import time

    root = workspace.restored / 'restore' / 'timeout-unit'
    root.mkdir(parents=True)
    (root / 'a').write_text('safe', encoding='utf-8')
    os.chmod(root / 'a', 0o600)
    with pytest.raises(LabError) as error:
        _verify_tree(
            workspace, root,
            (FileRecord('a', 4, hashlib.sha256(b'safe').hexdigest(), 0o600, 0),),
            (), started=time.monotonic() - workspace.limits.timeout_seconds - 1,
        )
    assert error.value.code == 'lab_timeout'


def test_reconcile_detects_pending_report_without_mutating(prepared_workspace):
    request = _request(prepared_workspace, destination='restore/reconcile-pending')
    report_path = prepared_workspace.reports / f"{request['id']}.json"
    report = {'request_id': request['id'], 'status': 'VERIFIED_PENDING_DATABASE', 'destination': request['destination']}
    report_path.write_text(json.dumps(report), encoding='utf-8')
    before = report_path.read_bytes()
    result = reconcile(prepared_workspace)
    assert result['status'] == 'ATTENTION'
    assert result['reports_pending'] == 1
    assert result['mutated'] is False
    assert report_path.read_bytes() == before


def test_reports_and_sqlite_do_not_contain_private_key_material(prepared_workspace):
    request = _request(prepared_workspace, destination='restore/no-secret')
    assert _execute(prepared_workspace, request)['status'] == 'COMPLETED'
    for path in [prepared_workspace.database_path, *prepared_workspace.reports.glob('*.json'), *prepared_workspace.checkpoints.glob('*.json')]:
        data = path.read_bytes()
        assert b'AGE-SECRET-KEY' not in data
        assert b'BEGIN PRIVATE KEY' not in data


def test_real_mode_is_blocked(prepared_workspace):
    request = _request(prepared_workspace, destination='restore/real-block')
    with _session(prepared_workspace) as session:
        record = session.get(RestoreRequest, uuid.UUID(request['id']))
        record.execution_mode = ExecutionMode.REAL
        session.commit()
    with pytest.raises(LabError) as error:
        _execute(prepared_workspace, request)
    assert error.value.code == 'real_operations_disabled'


def test_stale_running_request_requires_inspection(prepared_workspace):
    request = _request(prepared_workspace, destination='restore/stale-running')
    with _session(prepared_workspace) as session:
        record = session.get(RestoreRequest, uuid.UUID(request['id']))
        record.status = RestoreStatus.RUNNING
        session.commit()
    with pytest.raises(LabError) as error:
        _execute(prepared_workspace, request)
    assert error.value.code == 'recovery_interrupted'
    inspected = inspect_interrupted(prepared_workspace)
    assert inspected['interrupted'][0]['id'] == request['id']
    assert inspected['read_only'] is True


def test_cli_report_of_failed_request_returns_success(prepared_workspace, capsys):
    payload = (
        prepared_workspace.repository
        / OFFICIAL_ARTIFACT
        / 'payload.age'
    )
    data = bytearray(payload.read_bytes())
    data[64] ^= 1
    payload.write_bytes(data)
    request = _request(prepared_workspace, destination='restore/cli-failed')
    root = str(prepared_workspace.root)
    assert phase91_main(['--root', root, 'execute', '--request-id', request['id'], '--authorized']) == 1
    assert json.loads(capsys.readouterr().out)['status'] == 'FAILED'
    assert phase91_main(['--root', root, 'report', '--request-id', request['id']]) == 0
    assert json.loads(capsys.readouterr().out)['status'] == 'FAILED'


def test_cli_status_artifacts_verify_and_report(prepared_workspace, capsys):
    root = str(prepared_workspace.root)
    assert phase91_main(['--root', root, 'status']) == 0
    status = json.loads(capsys.readouterr().out)
    assert status['phase'] == '9.1'
    assert status['artifacts'] == 1
    assert phase91_main(['--root', root, 'artifacts']) == 0
    artifacts = json.loads(capsys.readouterr().out)
    assert artifacts['count'] == 1
    request = _request(prepared_workspace, destination='restore/cli')
    assert phase91_main(['--root', root, 'execute', '--request-id', request['id'], '--authorized']) == 0
    executed = json.loads(capsys.readouterr().out)
    assert executed['status'] == 'COMPLETED'
    assert phase91_main(['--root', root, 'verify', '--request-id', request['id']]) == 0
    assert json.loads(capsys.readouterr().out)['status'] == 'PASS'
    assert phase91_main(['--root', root, 'report', '--request-id', request['id']]) == 0
    assert json.loads(capsys.readouterr().out)['status'] == 'COMPLETED'
    assert phase91_main(['--root', root, 'reconcile']) == 0
    assert json.loads(capsys.readouterr().out)['status'] == 'RECONCILED'
    assert recovery_status(prepared_workspace)['requests'] == 1
    assert verify_recovery(prepared_workspace, request_id=request['id'])['status'] == 'PASS'
