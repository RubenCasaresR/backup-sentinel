"""Focused Phase 8.1 local laboratory tests with tiny local fixtures only."""
import os
from contextlib import contextmanager

import pytest
from sqlalchemy import func, select

from backend.app.db.session import create_engine_for, create_session_factory
from backend.app.lab.worker import (
    prepare_workspace,
    run_local_lab_backup,
    verify_backup,
)
from backend.app.lab.workspace import LabError, LabLimits, LabWorkspace
from backend.app.models.entities import (
    AuditEvent,
    BackupArtifact,
    BackupJob,
    JobQueueItem,
)
from backend.app.models.enums import (
    EncryptionStatus,
    ExecutionMode,
    QueueJobStatus,
    VerificationStatus,
)


def _workspace(tmp_path, **overrides):
    return LabWorkspace(
        tmp_path / 'phase81',
        hold_path=tmp_path / 'HOLD',
        **overrides,
    )


@contextmanager
def _session(workspace):
    engine = create_engine_for(workspace.database_url)
    try:
        with create_session_factory(engine)() as session:
            yield session
    finally:
        engine.dispose()


def test_local_lab_completes_a_verifiable_physical_backup(tmp_path):
    workspace = _workspace(tmp_path)
    prepared = prepare_workspace(workspace)
    assert prepared['status'] == 'PREPARED'
    assert prepared['fixture_files'] == 5
    assert prepared['fixture_bytes'] > 0

    result = run_local_lab_backup(workspace, key='phase81-test-001', authorized=False)
    assert result['status'] == 'COMPLETED'
    assert result['mode'] == 'LOCAL_LAB'
    assert result['encryption'] == 'NOT_ENCRYPTED'
    assert result['idempotent'] is False
    assert result['job_id'] and result['queue_item_id']
    assert result['verification']['passed'] is True
    assert result['verification']['files_compared'] == 5
    assert result['verification']['restore_test'] == 'PASSED'

    archive_path = workspace.root / result['archive']['path']
    manifest_path = workspace.root / result['manifest']
    assert archive_path.is_file()
    assert os.stat(archive_path).st_mode & 0o777 == 0o600
    assert archive_path.stat().st_size == result['archive']['size_bytes']
    assert workspace.sha256_file(archive_path) == result['archive']['sha256']
    assert manifest_path.is_file()

    verified = verify_backup(workspace, backup_id=result['backup_id'])
    assert verified['status'] == 'VERIFIED'
    assert verified['archive']['sha256'] == result['archive']['sha256']

    repeated = run_local_lab_backup(workspace, key='phase81-test-001', authorized=False)
    assert repeated['idempotent'] is True
    assert repeated['backup_id'] == result['backup_id']

    with _session(workspace) as session:
        item = session.scalar(select(JobQueueItem))
        job = session.scalar(select(BackupJob))
        artifact = session.scalar(select(BackupArtifact))
        assert item.status == QueueJobStatus.COMPLETED
        assert item.is_simulated is False
        assert item.real_operations_blocked is True
        assert item.payload['execution_mode'] == 'LOCAL_LAB'
        assert job.status.value == 'COMPLETED'
        assert job.execution_mode == ExecutionMode.LOCAL_LAB
        assert artifact.execution_mode == ExecutionMode.LOCAL_LAB
        assert artifact.encryption_status == EncryptionStatus.NOT_ENCRYPTED
        assert artifact.verification_status == VerificationStatus.VERIFIED
        assert session.scalar(select(func.count()).select_from(AuditEvent)) >= 5


def test_local_lab_requires_authorization_when_hold_is_active(tmp_path):
    workspace = _workspace(tmp_path)
    workspace.hold_path.write_text('active\n', encoding='utf-8')
    with pytest.raises(LabError) as error:
        run_local_lab_backup(workspace, key='phase81-hold-001', authorized=False)
    assert error.value.code == 'hold_active'
    assert not workspace.database_path.exists()


def test_local_lab_rejects_symbolic_links(tmp_path):
    workspace = _workspace(tmp_path)
    prepare_workspace(workspace)
    (workspace.source / 'enlace.txt').symlink_to(workspace.source / 'documentos' / 'nota.txt')
    with pytest.raises(LabError) as error:
        run_local_lab_backup(workspace, key='phase81-link-001', authorized=False)
    assert error.value.code == 'source_symlink_rejected'


def test_local_lab_enforces_file_and_size_limits(tmp_path):
    workspace = _workspace(tmp_path)
    prepare_workspace(workspace)
    for index in range(100):
        (workspace.source / f'extra-{index:03d}.txt').write_text('x', encoding='utf-8')
    with pytest.raises(LabError) as error:
        run_local_lab_backup(workspace, key='phase81-files-001', authorized=False)
    assert error.value.code == 'source_file_limit'

    small = _workspace(tmp_path / 'small')
    prepare_workspace(small)
    small.limits = LabLimits(max_source_bytes=10)
    with pytest.raises(LabError) as size_error:
        small.scan_source()
    assert size_error.value.code == 'source_size_limit'


def test_local_lab_detects_published_archive_tampering(tmp_path):
    workspace = _workspace(tmp_path)
    prepare_workspace(workspace)
    result = run_local_lab_backup(workspace, key='phase81-tamper-001', authorized=False)
    archive_path = workspace.root / result['archive']['path']
    archive_path.write_bytes(archive_path.read_bytes() + b'tampered')
    with pytest.raises(LabError) as error:
        verify_backup(workspace, backup_id=result['backup_id'])
    assert error.value.code == 'archive_checksum_mismatch'
