"""Focused Phase 8.2 encrypted, signed FTPS laboratory tests."""
import json
import os
import shutil
import stat
import subprocess
import uuid

import pytest
from sqlalchemy import func, select

from backend.app.lab.secure import (
    SECURE_MANIFEST_NAME,
    SECURE_SIGNATURE_NAME,
    _keygen_binary,
    _open_workspace_database,
    decrypt_and_verify,
    quarantine_bundle,
    run_secure_lab,
    verify_final_artifact,
    verify_secure_backup,
    verify_secure_bundle,
)
from backend.app.lab.secure_workspace import SecureLabWorkspace
from backend.app.lab.workspace import LabError
from backend.app.models.entities import AuditEvent, BackupArtifact
from backend.app.models.enums import (
    EncryptionStatus,
    ExecutionMode,
    RestoreStatus,
    RestoreVerification,
    VerificationStatus,
)
from backend.app.schemas.restorations import RestoreRequestCreate
from backend.app.security.auth import Principal
from backend.app.services.restorations import RestoreService, artifact_is_recoverable
from backend.app.services.rpo import RPOMonitor
from backend.app.services.storage_engine import _is_recoverable


@pytest.fixture(scope='module')
def secure_lab(tmp_path_factory):
    base = tmp_path_factory.mktemp('phase82-secure-lab')
    workspace = SecureLabWorkspace(base / 'phase82', hold_path=base / 'HOLD')
    result = run_secure_lab(workspace, key='phase82-test-001', authorized=False)
    return workspace, result


def _session(workspace):
    engine, factory = _open_workspace_database(workspace)
    return engine, factory


def test_full_encrypted_signed_ftps_transfer(secure_lab):
    workspace, result = secure_lab
    assert result['status'] == 'COMPLETED'
    assert result['mode'] == 'LOCAL_LAB'
    assert result['encryption'] == 'ENCRYPTED'
    assert result['signature'] == 'VERIFIED'
    assert result['idempotent'] is False
    assert result['artifact']['size_bytes'] > 0
    assert result['artifact']['sha256']
    assert result['verification']['files_compared'] == 5
    assert result['verification']['restore_test'] == 'PASSED'
    assert result['transfer']['protocol'] == 'FTPS'
    assert result['transfer']['tls_version'] in ('TLSv1.2', 'TLSv1.3')
    assert result['transfer']['manifest_signature_verified_before_metadata_trust'] is True
    assert result['quarantine']['count'] == 0

    final = workspace.repository / result['backup_id']
    names = {path.name for path in final.iterdir()}
    assert names == {
        'payload.age', 'transfer.json', 'transfer.sig', 'publication.json',
        'publication.sig', SECURE_MANIFEST_NAME, SECURE_SIGNATURE_NAME,
    }
    assert not list(workspace.repository.rglob('*.tar.gz'))
    assert stat.S_IMODE((final / 'payload.age').stat().st_mode) == 0o600
    assert (workspace.receiver_keys / 'identity.agekey').stat().st_mode & 0o777 == 0o600


def test_catalog_and_rpo_exclude_local_lab(secure_lab):
    workspace, result = secure_lab
    engine, factory = _session(workspace)
    try:
        with factory() as session:
            artifact = session.get(BackupArtifact, uuid.UUID(result['backup_id']))
            assert artifact.encryption_status == EncryptionStatus.ENCRYPTED
            assert artifact.verification_status == VerificationStatus.VERIFIED
            assert artifact.execution_mode == ExecutionMode.LOCAL_LAB
            assert artifact_is_recoverable(artifact) is False
            assert _is_recoverable(artifact) is False
            monitor = RPOMonitor(session, type('Settings', (), {'rpo_hours': 24})())
            report = monitor.report()
            assert report.overall_status.value == 'UNKNOWN'
            assert report.items[0].status.value == 'UNKNOWN'
            payload = RestoreRequestCreate(
                backup_artifact_id=artifact.id,
                authorized_destination='restore/phase82',
            )
            request = RestoreService(session).create(payload, Principal('phase82-test'))
            assert request.status == RestoreStatus.BLOCKED
            assert request.verification_result == RestoreVerification.BLOCKED
            assert request.result == 'artifact_not_verified'
    finally:
        engine.dispose()


def test_idempotent_and_reverification(secure_lab):
    workspace, result = secure_lab
    repeated = run_secure_lab(workspace, key='phase82-test-001', authorized=False)
    assert repeated['status'] == 'COMPLETED'
    assert repeated['idempotent'] is True
    assert repeated['backup_id'] == result['backup_id']
    checked = verify_secure_backup(workspace, backup_id=result['backup_id'])
    assert checked['status'] == 'VERIFIED'
    assert checked['verification']['files_compared'] == 5
    assert checked['verification']['restore_test'] == 'PASSED'


def test_signature_tamper_is_quarantined_without_registration(secure_lab, tmp_path):
    workspace, result = secure_lab
    source = workspace.repository / result['backup_id']
    tampered = tmp_path / 'tampered-manifest'
    shutil.copytree(source, tampered)
    (tampered / SECURE_MANIFEST_NAME).write_bytes(
        (tampered / SECURE_MANIFEST_NAME).read_bytes() + b' '
    )
    with pytest.raises(LabError) as error:
        verify_secure_bundle(
            workspace,
            tampered,
            tampered / SECURE_MANIFEST_NAME,
            tampered / SECURE_SIGNATURE_NAME,
            expected_backup_id=result['backup_id'],
        )
    assert error.value.code == 'manifest_signature_invalid'
    quarantined = quarantine_bundle(
        workspace,
        tampered,
        object_id_value=result['backup_id'],
        reason='manifest_signature_invalid',
        message='tampered manifest signature in focused test',
    )
    assert quarantined['registered'] is False
    assert quarantined['counted_valid'] is False
    assert quarantined['reason'] == 'manifest_signature_invalid'
    reason = json.loads((workspace.root / quarantined['path'] / 'reason.json').read_text())
    assert reason['files']
    engine, factory = _session(workspace)
    try:
        with factory() as session:
            assert session.scalar(select(func.count()).select_from(BackupArtifact)) == 1
    finally:
        engine.dispose()


def test_ciphertext_tamper_and_wrong_identity_are_rejected(secure_lab, tmp_path):
    workspace, result = secure_lab
    source = workspace.repository / result['backup_id']
    tampered = tmp_path / 'tampered-ciphertext'
    shutil.copytree(source, tampered)
    payload = tampered / 'payload.age'
    data = bytearray(payload.read_bytes())
    data[-1] ^= 1
    payload.write_bytes(bytes(data))
    with pytest.raises(LabError) as error:
        verify_secure_bundle(
            workspace,
            tampered,
            tampered / SECURE_MANIFEST_NAME,
            tampered / SECURE_SIGNATURE_NAME,
            expected_backup_id=result['backup_id'],
        )
    assert error.value.code == 'ciphertext_checksum_mismatch'

    identity = tmp_path / 'wrong.agekey'
    subprocess.run(
        [_keygen_binary(), '-o', str(identity)],
        check=True,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        timeout=30,
    )
    os.chmod(identity, 0o600)
    checked = verify_final_artifact(workspace, result['backup_id'])
    with pytest.raises(LabError) as decrypt_error:
        decrypt_and_verify(
            workspace,
            source,
            checked.manifest,
            target_dir=tmp_path / 'wrong-decrypt',
            identity_path=identity,
        )
    assert decrypt_error.value.code == 'decryption_failed'
    assert not (tmp_path / 'wrong-decrypt').exists()


def test_automatic_remote_quarantine_on_preflight_failure(tmp_path, monkeypatch):
    workspace = SecureLabWorkspace(tmp_path / 'phase82', hold_path=tmp_path / 'HOLD')

    def fail_preflight(*args, **kwargs):
        raise LabError('manifest_signature_invalid', 'forced preflight failure')

    monkeypatch.setattr('backend.app.lab.secure.preflight', fail_preflight)
    with pytest.raises(LabError) as error:
        run_secure_lab(workspace, key='phase82-preflight-failure', authorized=False)
    assert error.value.code == 'manifest_signature_invalid'
    assert error.value.details['quarantine']['registered'] is False
    entries = [path for path in workspace.quarantine.iterdir() if path.is_dir()]
    assert len(entries) == 1
    reason = json.loads((entries[0] / 'reason.json').read_text())
    assert reason['reason'] == 'manifest_signature_invalid'
    engine, factory = _session(workspace)
    try:
        with factory() as session:
            assert session.scalar(select(func.count()).select_from(BackupArtifact)) == 0
    finally:
        engine.dispose()


def test_hold_requires_explicit_authorization(tmp_path):
    workspace = SecureLabWorkspace(tmp_path / 'phase82', hold_path=tmp_path / 'HOLD')
    workspace.hold_path.write_text('active\n', encoding='utf-8')
    with pytest.raises(LabError) as error:
        run_secure_lab(workspace, key='phase82-hold-001', authorized=False)
    assert error.value.code == 'hold_active'
    assert not workspace.database_path.exists()


def test_audit_has_no_private_key_material(secure_lab):
    workspace, _ = secure_lab
    engine, factory = _session(workspace)
    try:
        with factory() as session:
            events = list(session.scalars(select(AuditEvent)))
            assert len(events) >= 5
            actions = {event.action for event in events}
            assert 'lab.secure.requested' in actions
            assert 'lab.secure.encrypted' in actions
            assert 'lab.secure.signature.verified' in actions
            assert 'lab.secure.decrypted' in actions
            assert 'lab.secure.completed' in actions
            encoded = json.dumps([event.details for event in events]).lower()
            assert 'private key' not in encoded
            assert 'password' not in encoded
    finally:
        engine.dispose()
