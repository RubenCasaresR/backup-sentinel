"""Authenticated multi-artifact Recovery Sets for Phase 9.3."""
from __future__ import annotations

import hashlib
import json
import os
import shutil
import stat
import uuid
from pathlib import Path

from cryptography.exceptions import InvalidSignature

from backend.app.lab.database_workspace import DatabaseLabLimits
from backend.app.lab.phase93_workspace import (
    PHASE93_SYSTEM_ID,
    PHASE93_TRUST_FILENAME,
    Phase93SetVerificationWorkspace,
)
from backend.app.lab.secure import (
    DATABASE_SECURE_KIND,
    ENCRYPTION_KEY_ID,
    SECURE_KIND,
    SIGNING_KEY_ID,
    _copy_regular,
    verify_secure_bundle,
)
from backend.app.lab.workspace import LabError, LabLimits
from sentinel_core.durable import atomic_bytes, publish
from sentinel_pull.signatures import sign, verify
from sentinel_remote.common import canonical

RECOVERY_SET_FORMAT = 'backup-sentinel-recovery-set/1'
RECOVERY_SET_SCHEMA = 1
RECOVERY_SET_MANIFEST = 'recovery-set.json'
RECOVERY_SET_SIGNATURE = 'recovery-set.sig'
RECOVERY_SET_ROLES = {'files': 'FILES', 'database': 'DATABASE'}
RECOVERY_SET_BUNDLE_FILES = (
    'payload.age',
    'publication.json',
    'publication.sig',
    'transfer.json',
    'transfer.sig',
    'secure-manifest.json',
    'secure-manifest.sig',
)
SET_KEYS = {
    'schema_version', 'format', 'phase', 'recovery_set_id', 'system_id',
    'capture', 'execution_mode', 'provenance', 'consistency', 'trust_anchor',
    'encryption', 'members', 'verification', 'limitations',
}
MEMBER_KEYS = {
    'role', 'artifact_id', 'job_id', 'backup_type', 'agent_id', 'agent_version',
    'size_bytes', 'sha256', 'manifest_sha256', 'bundle_path', 'created_at',
}


def _read_json(path, code, message):
    path = Path(path)
    if path.is_symlink() or not path.is_file():
        raise LabError(code, message)
    try:
        data = json.loads(path.read_text(encoding='utf-8'))
    except (OSError, ValueError) as error:
        raise LabError(code, message) from error
    if not isinstance(data, dict):
        raise LabError(code, message)
    return data


def _sha256_file(path):
    digest = hashlib.sha256()
    with Path(path).open('rb') as stream:
        for chunk in iter(lambda: stream.read(64 * 1024), b''):
            digest.update(chunk)
    return digest.hexdigest()


def _copy_bundle(source_bundle, destination, *, max_bytes=16 * 1024 * 1024):
    source_bundle = Path(source_bundle)
    destination = Path(destination)
    if source_bundle.is_symlink() or not source_bundle.is_dir():
        raise LabError('recovery_set_source_bundle_invalid', 'A Recovery Set member bundle is missing or unsafe')
    actual = {path.name for path in source_bundle.iterdir()}
    if actual != set(RECOVERY_SET_BUNDLE_FILES):
        raise LabError('recovery_set_source_bundle_invalid', 'A Recovery Set member bundle is incomplete')
    destination.mkdir(mode=0o700, parents=True, exist_ok=False)
    for name in RECOVERY_SET_BUNDLE_FILES:
        source = source_bundle / name
        if source.is_symlink() or not source.is_file():
            raise LabError('recovery_set_source_bundle_invalid', f'A Recovery Set member file is unsafe: {name}')
        _copy_regular(source, destination / name, max_bytes=max_bytes)


def _member_from_artifact(source_workspace, role, bundle, manifest_path, signature_path, expected_system_id):
    backup_type = RECOVERY_SET_ROLES[role]
    artifact_id = str(uuid.UUID(str(Path(bundle).name)))
    verification = verify_secure_bundle(
        source_workspace,
        Path(bundle),
        Path(manifest_path),
        Path(signature_path),
        expected_backup_id=artifact_id,
    )
    manifest = verification.manifest
    expected_kind = SECURE_KIND if role == 'files' else DATABASE_SECURE_KIND
    if manifest['kind'] != expected_kind:
        raise LabError('recovery_set_member_kind_mismatch', 'A Recovery Set member has an unexpected artifact kind')
    if manifest['system_id'] != expected_system_id:
        raise LabError('recovery_set_system_mismatch', 'A Recovery Set member belongs to another system')
    return {
        'role': role,
        'artifact_id': artifact_id,
        'job_id': str(manifest['job_id']),
        'backup_type': backup_type,
        'agent_id': str(manifest['agent_id']),
        'agent_version': str(manifest['agent_version']),
        'size_bytes': manifest['artifact']['size_bytes'],
        'sha256': manifest['artifact']['sha256'],
        'manifest_sha256': _sha256_file(manifest_path),
        'bundle_path': f'{role}/{artifact_id}',
        'created_at': str(manifest['created_at']),
    }


def _validate_member(member):
    if not isinstance(member, dict) or set(member) != MEMBER_KEYS:
        raise LabError('recovery_set_invalid', 'A Recovery Set member has invalid fields')
    role = member['role']
    if role not in RECOVERY_SET_ROLES or member['backup_type'] != RECOVERY_SET_ROLES[role]:
        raise LabError('recovery_set_invalid', 'A Recovery Set member role is invalid')
    try:
        artifact_uuid = uuid.UUID(member['artifact_id'])
    except (TypeError, ValueError) as error:
        raise LabError('recovery_set_invalid', 'A Recovery Set member identifier is invalid') from error
    if str(artifact_uuid) != member['artifact_id']:
        raise LabError('recovery_set_invalid', 'A Recovery Set member identifier is not canonical')
    if member['bundle_path'] != f'{role}/{member["artifact_id"]}':
        raise LabError('recovery_set_invalid', 'A Recovery Set member path is invalid')
    if not isinstance(member['size_bytes'], int) or isinstance(member['size_bytes'], bool) or member['size_bytes'] <= 0:
        raise LabError('recovery_set_invalid', 'A Recovery Set member size is invalid')
    for field in ('sha256', 'manifest_sha256'):
        value = member[field]
        if not isinstance(value, str) or len(value) != 64 or any(char not in '0123456789abcdef' for char in value):
            raise LabError('recovery_set_invalid', 'A Recovery Set member checksum is invalid')
    if not isinstance(member['agent_id'], str) or not 1 <= len(member['agent_id']) <= 80:
        raise LabError('recovery_set_invalid', 'A Recovery Set member agent identity is invalid')
    if not isinstance(member['agent_version'], str) or not 1 <= len(member['agent_version']) <= 20:
        raise LabError('recovery_set_invalid', 'A Recovery Set member agent version is invalid')
    if not isinstance(member['job_id'], str):
        raise LabError('recovery_set_invalid', 'A Recovery Set member job identifier is invalid')
    try:
        if str(uuid.UUID(member['job_id'])) != member['job_id']:
            raise ValueError
    except (TypeError, ValueError) as error:
        raise LabError('recovery_set_invalid', 'A Recovery Set member job identifier is not canonical') from error
    if not isinstance(member['created_at'], str) or not 1 <= len(member['created_at']) <= 64:
        raise LabError('recovery_set_invalid', 'A Recovery Set member timestamp is invalid')
    return member


def _validate_set(data, *, expected_set_id=None):
    if not isinstance(data, dict) or set(data) != SET_KEYS:
        raise LabError('recovery_set_invalid', 'The Recovery Set manifest fields are invalid')
    if data['schema_version'] != RECOVERY_SET_SCHEMA or data['format'] != RECOVERY_SET_FORMAT or data['phase'] != '9.3':
        raise LabError('recovery_set_invalid', 'The Recovery Set format is unsupported')
    try:
        set_uuid = uuid.UUID(data['recovery_set_id'])
    except (TypeError, ValueError) as error:
        raise LabError('recovery_set_invalid', 'The Recovery Set identifier is invalid') from error
    if str(set_uuid) != data['recovery_set_id']:
        raise LabError('recovery_set_invalid', 'The Recovery Set identifier is not canonical')
    if expected_set_id is not None and data['recovery_set_id'] != str(uuid.UUID(str(expected_set_id))):
        raise LabError('recovery_set_identity_mismatch', 'The Recovery Set identifier does not match the requested set')
    try:
        system_uuid = uuid.UUID(data['system_id'])
    except (TypeError, ValueError) as error:
        raise LabError('recovery_set_invalid', 'The Recovery Set system identifier is invalid') from error
    if str(system_uuid) != data['system_id']:
        raise LabError('recovery_set_invalid', 'The Recovery Set system identifier is not canonical')
    if data['system_id'] != PHASE93_SYSTEM_ID:
        raise LabError('recovery_set_system_mismatch', 'The Recovery Set belongs to another system')
    if data['execution_mode'] != 'LOCAL_LAB' or data['provenance'] != 'LOCAL_LAB':
        raise LabError('recovery_set_invalid', 'The Recovery Set is not LOCAL_LAB evidence')
    capture = data['capture']
    if not isinstance(capture, dict) or set(capture) != {'id', 'label', 'started_at', 'completed_at', 'method', 'cross_engine_transaction'}:
        raise LabError('recovery_set_invalid', 'The Recovery Set capture metadata is invalid')
    if (
        not isinstance(capture['id'], str) or not capture['id'] or len(capture['id']) > 80
        or not isinstance(capture['label'], str) or not capture['label'] or len(capture['label']) > 80
        or not isinstance(capture['started_at'], str) or not 1 <= len(capture['started_at']) <= 64
        or not isinstance(capture['completed_at'], str) or not 1 <= len(capture['completed_at']) <= 64
        or capture['method'] != 'QUIESCED_LOGICAL_CAPTURE'
        or capture['cross_engine_transaction'] is not False
    ):
        raise LabError('recovery_set_invalid', 'The Recovery Set capture contract is invalid')
    consistency = data['consistency']
    if not isinstance(consistency, dict) or set(consistency) != {'method', 'cross_engine_transaction', 'description'}:
        raise LabError('recovery_set_invalid', 'The Recovery Set consistency metadata is invalid')
    if consistency['method'] != 'QUIESCED_LOGICAL_CAPTURE' or consistency['cross_engine_transaction'] is not False:
        raise LabError('recovery_set_invalid', 'The Recovery Set consistency claim is invalid')
    if not isinstance(consistency['description'], str) or len(consistency['description']) > 500:
        raise LabError('recovery_set_invalid', 'The Recovery Set consistency description is invalid')
    trust = data['trust_anchor']
    if not isinstance(trust, dict) or set(trust) != {'algorithm', 'key_id', 'public_key_sha256'}:
        raise LabError('recovery_set_invalid', 'The Recovery Set trust anchor is invalid')
    if trust['algorithm'] != 'Ed25519' or trust['key_id'] != SIGNING_KEY_ID:
        raise LabError('recovery_set_invalid', 'The Recovery Set trust anchor algorithm is invalid')
    if (
        not isinstance(trust['public_key_sha256'], str)
        or len(trust['public_key_sha256']) != 64
        or any(char not in '0123456789abcdef' for char in trust['public_key_sha256'])
    ):
        raise LabError('recovery_set_invalid', 'The Recovery Set trust anchor checksum is invalid')
    encryption = data['encryption']
    if not isinstance(encryption, dict) or set(encryption) != {'algorithm', 'key_id', 'recipient_sha256'}:
        raise LabError('recovery_set_invalid', 'The Recovery Set encryption metadata is invalid')
    if encryption['algorithm'] != 'age-x25519' or encryption['key_id'] != ENCRYPTION_KEY_ID:
        raise LabError('recovery_set_invalid', 'The Recovery Set encryption metadata is unsupported')
    if not isinstance(encryption['recipient_sha256'], str) or len(encryption['recipient_sha256']) != 64:
        raise LabError('recovery_set_invalid', 'The Recovery Set recipient checksum is invalid')
    members = data['members']
    if not isinstance(members, list) or len(members) != 2:
        raise LabError('recovery_set_invalid', 'The Recovery Set must contain exactly two artifacts')
    roles = []
    for member in members:
        checked = _validate_member(member)
        roles.append(checked['role'])
    if sorted(roles) != sorted(RECOVERY_SET_ROLES):
        raise LabError('recovery_set_invalid', 'The Recovery Set member roles are invalid')
    verification = data['verification']
    if not isinstance(verification, dict) or set(verification) != {'status', 'artifacts_verified', 'source_origin_private_key_required_for_recovery'}:
        raise LabError('recovery_set_invalid', 'The Recovery Set verification metadata is invalid')
    if verification['status'] != 'VERIFIED' or verification['artifacts_verified'] is not True:
        raise LabError('recovery_set_unverified', 'The Recovery Set was not verified before signing')
    if verification['source_origin_private_key_required_for_recovery'] is not False:
        raise LabError('recovery_set_invalid', 'The Recovery Set cannot require the origin private key')
    limitations = data['limitations']
    if not isinstance(limitations, list) or not limitations or not all(isinstance(item, str) and len(item) <= 500 for item in limitations):
        raise LabError('recovery_set_invalid', 'The Recovery Set limitations are invalid')
    return data


def verify_recovery_set(root, *, expected_trust_sha256=None, verify_members=True, expected_set_id=None):
    root = Path(root)
    if root.is_symlink() or not root.is_dir():
        raise LabError('recovery_set_missing', 'The Recovery Set directory is missing or unsafe')
    manifest_path = root / RECOVERY_SET_MANIFEST
    signature_path = root / RECOVERY_SET_SIGNATURE
    if signature_path.is_symlink() or not signature_path.is_file() or signature_path.stat().st_size != 64:
        raise LabError('recovery_set_signature_invalid', 'The Recovery Set signature is missing or invalid')
    trust_path = root / 'trust' / PHASE93_TRUST_FILENAME
    if trust_path.is_symlink() or not trust_path.is_file():
        raise LabError('recovery_set_trust_missing', 'The Recovery Set trust anchor is missing or unsafe')
    trust_sha256 = _sha256_file(trust_path)
    if expected_trust_sha256 is not None and trust_sha256 != expected_trust_sha256:
        raise LabError('recovery_set_trust_mismatch', 'The Recovery Set trust anchor does not match the pinned authority')
    raw = manifest_path.read_bytes() if manifest_path.is_file() and not manifest_path.is_symlink() else None
    if raw is None:
        raise LabError('recovery_set_manifest_missing', 'The Recovery Set manifest is missing or unsafe')
    try:
        data = json.loads(raw.decode('utf-8'))
    except (UnicodeDecodeError, ValueError) as error:
        raise LabError('recovery_set_invalid', 'The Recovery Set manifest is not valid JSON') from error
    if not isinstance(data, dict):
        raise LabError('recovery_set_invalid', 'The Recovery Set manifest is not an object')
    if raw != canonical(data):
        raise LabError('recovery_set_invalid', 'The Recovery Set manifest is not canonical')
    try:
        verify(raw, signature_path.read_bytes(), trust_path)
    except (InvalidSignature, ValueError) as error:
        raise LabError('recovery_set_signature_invalid', 'The Recovery Set signature is invalid') from error
    data = _validate_set(data, expected_set_id=expected_set_id or root.name)
    if data['trust_anchor']['public_key_sha256'] != trust_sha256:
        raise LabError('recovery_set_trust_mismatch', 'The signed trust anchor checksum differs from the copied key')
    if verify_members:
        verified = []
        for member in data['members']:
            bundle = root / member['bundle_path']
            if bundle.is_symlink() or not bundle.is_dir():
                raise LabError('recovery_set_member_missing', 'A Recovery Set member is missing or unsafe')
            limits = DatabaseLabLimits() if member['role'] == 'database' else LabLimits()
            workspace = Phase93SetVerificationWorkspace(root, limits=limits)
            result = verify_secure_bundle(
                workspace,
                bundle,
                bundle / 'secure-manifest.json',
                bundle / 'secure-manifest.sig',
                expected_backup_id=member['artifact_id'],
            )
            manifest = result.manifest
            expected_kind = SECURE_KIND if member['role'] == 'files' else DATABASE_SECURE_KIND
            if (
                manifest['kind'] != expected_kind
                or manifest['system_id'] != data['system_id']
                or manifest['artifact']['sha256'] != member['sha256']
                or manifest['artifact']['size_bytes'] != member['size_bytes']
                or manifest['job_id'] != member['job_id']
                or manifest['agent_version'] != member['agent_version']
            ):
                raise LabError('recovery_set_member_mismatch', 'A Recovery Set member differs from its signed membership')
            if _sha256_file(bundle / 'secure-manifest.json') != member['manifest_sha256']:
                raise LabError('recovery_set_member_mismatch', 'A Recovery Set member manifest checksum does not match')
            verified.append({
                'role': member['role'],
                'artifact_id': member['artifact_id'],
                'size_bytes': manifest['artifact']['size_bytes'],
                'sha256': manifest['artifact']['sha256'],
                'manifest_sha256': member['manifest_sha256'],
            })
        data = {**data, 'verified_members': verified}
    return {
        'status': 'VERIFIED',
        'phase': '9.3',
        'recovery_set_id': data['recovery_set_id'],
        'system_id': data['system_id'],
        'capture': data['capture'],
        'trust_sha256': trust_sha256,
        'members': data['verified_members'] if verify_members else data['members'],
        'manifest': data,
        'source_origin_private_key_required_for_recovery': False,
    }


def build_recovery_set(
    workspace,
    destination_root,
    *,
    members,
    capture_id,
    capture_label,
    capture_started_at,
    capture_completed_at,
    authorized=False,
    workspaces=None,
):
    workspace.ensure_layout()
    workspace.ensure_authorized(authorized)
    if not isinstance(members, list) or len(members) != 2:
        raise LabError('recovery_set_invalid', 'A Recovery Set requires exactly two member artifacts')
    if workspaces is not None and (not isinstance(workspaces, dict) or not set(workspaces).issubset(set(RECOVERY_SET_ROLES))):
        raise LabError('recovery_set_invalid', 'The Recovery Set verification workspaces are invalid')
    set_id = str(uuid.uuid4())
    destination_root = Path(destination_root)
    destination_root.mkdir(mode=0o700, parents=True, exist_ok=True)
    destination = destination_root / set_id
    if destination.exists() or destination.is_symlink():
        raise LabError('recovery_set_exists', 'The generated Recovery Set destination already exists')
    stage = destination_root / f'.incoming-{set_id}'
    stage.mkdir(mode=0o700, parents=False, exist_ok=False)
    try:
        role_members = {}
        for member in members:
            if not isinstance(member, dict) or set(member) != {'role', 'bundle', 'manifest', 'signature'}:
                raise LabError('recovery_set_invalid', 'A Recovery Set source member descriptor is invalid')
            role = member['role']
            if role in role_members or role not in RECOVERY_SET_ROLES:
                raise LabError('recovery_set_invalid', 'A Recovery Set source role is invalid or duplicated')
            member_workspace = (workspaces or {}).get(role, workspace)
            validated = _member_from_artifact(
                member_workspace,
                role,
                member['bundle'],
                member['manifest'],
                member['signature'],
                PHASE93_SYSTEM_ID,
            )
            _copy_bundle(Path(member['bundle']), stage / role / validated['artifact_id'])
            role_members[role] = validated
        ordered = [role_members[role] for role in sorted(role_members)]
        trust_source = workspace.trust / PHASE93_TRUST_FILENAME
        if trust_source.is_symlink() or not trust_source.is_file():
            raise LabError('recovery_set_trust_missing', 'The workspace trust anchor is missing or unsafe')
        trust_destination = stage / 'trust' / PHASE93_TRUST_FILENAME
        trust_destination.parent.mkdir(mode=0o700, parents=False)
        _copy_regular(trust_source, trust_destination, max_bytes=16 * 1024)
        recipient_path = workspace.receiver_keys / 'recipient.txt'
        recipient_sha256 = _sha256_file(recipient_path) if recipient_path.is_file() and not recipient_path.is_symlink() else '0' * 64
        trust_sha256 = _sha256_file(trust_destination)
        manifest = {
            'schema_version': RECOVERY_SET_SCHEMA,
            'format': RECOVERY_SET_FORMAT,
            'phase': '9.3',
            'recovery_set_id': set_id,
            'system_id': PHASE93_SYSTEM_ID,
            'capture': {
                'id': str(capture_id),
                'label': str(capture_label),
                'started_at': str(capture_started_at),
                'completed_at': str(capture_completed_at),
                'method': 'QUIESCED_LOGICAL_CAPTURE',
                'cross_engine_transaction': False,
            },
            'execution_mode': 'LOCAL_LAB',
            'provenance': 'LOCAL_LAB',
            'consistency': {
                'method': 'QUIESCED_LOGICAL_CAPTURE',
                'cross_engine_transaction': False,
                'description': 'Captura de laboratorio con escrituras detenidas; no constituye una transaccion distribuida ni consistencia transaccional entre motores.',
            },
            'trust_anchor': {
                'algorithm': 'Ed25519',
                'key_id': SIGNING_KEY_ID,
                'public_key_sha256': trust_sha256,
            },
            'encryption': {
                'algorithm': 'age-x25519',
                'key_id': ENCRYPTION_KEY_ID,
                'recipient_sha256': recipient_sha256,
            },
            'members': ordered,
            'verification': {
                'status': 'VERIFIED',
                'artifacts_verified': True,
                'source_origin_private_key_required_for_recovery': False,
            },
            'limitations': [
                'Evidencia LOCAL_LAB de un sistema ficticio; no demuestra recuperacion empresarial ni proteccion de produccion.',
                'La captura fue detenida logicamente; no se declara transaccion ni consistencia transaccional entre filesystem y MariaDB.',
                'La copia en otro directorio del mismo disco no constituye independencia fisica ni proteccion ante perdida del dispositivo.',
                'La recuperacion usa la identidad age de custodia separada; la clave privada de firma del origen no es necesaria.',
            ],
        }
        raw = canonical(manifest)
        signature = sign(raw, workspace.origin_keys / 'signing-private.pem')
        atomic_bytes(stage / RECOVERY_SET_MANIFEST, raw)
        atomic_bytes(stage / RECOVERY_SET_SIGNATURE, signature)
        os.chmod(stage / RECOVERY_SET_MANIFEST, 0o600)
        os.chmod(stage / RECOVERY_SET_SIGNATURE, 0o600)
        verify_recovery_set(stage, expected_trust_sha256=trust_sha256, expected_set_id=set_id)
        publish(stage, destination)
    except Exception:
        shutil.rmtree(stage, ignore_errors=True)
        raise
    result = verify_recovery_set(destination, expected_trust_sha256=trust_sha256)
    return {
        'status': 'VERIFIED',
        'phase': '9.3',
        'root': str(destination),
        'recovery_set_id': set_id,
        'system_id': PHASE93_SYSTEM_ID,
        'trust_sha256': trust_sha256,
        'members': result['members'],
        'capture': result['capture'],
    }


def copy_recovery_set(source_root, destination_root, *, expected_trust_sha256, authorized=False):
    if authorized is not True:
        raise LabError('authorization_required', 'Copying a Recovery Set requires explicit authorization')
    if (
        not isinstance(expected_trust_sha256, str)
        or len(expected_trust_sha256) != 64
        or any(char not in '0123456789abcdef' for char in expected_trust_sha256)
    ):
        raise LabError('recovery_set_trust_required', 'Copying a Recovery Set requires a pinned trust-anchor checksum')
    verification = verify_recovery_set(source_root, expected_trust_sha256=expected_trust_sha256)
    source_root = Path(source_root)
    destination_root = Path(destination_root)
    destination_root.mkdir(mode=0o700, parents=True, exist_ok=True)
    destination = destination_root / source_root.name
    if destination.exists() or destination.is_symlink():
        raise LabError('recovery_set_copy_exists', 'The Recovery Set copy destination already exists')
    stage = destination_root / f'.incoming-{source_root.name}'
    stage.mkdir(mode=0o700, parents=False, exist_ok=False)
    try:
        total = 0
        for directory, dirnames, filenames in os.walk(source_root, topdown=True, followlinks=False):
            current = Path(directory)
            relative = current.relative_to(source_root)
            target_dir = stage / relative
            if relative != Path('.'):
                target_dir.mkdir(mode=0o700, parents=False, exist_ok=False)
            for name in sorted(dirnames):
                child = current / name
                info = child.lstat()
                if stat.S_ISLNK(info.st_mode) or not stat.S_ISDIR(info.st_mode):
                    raise LabError('recovery_set_copy_unsafe', 'The Recovery Set copy contains an unsafe directory')
            for name in sorted(filenames):
                source = current / name
                info = source.lstat()
                if stat.S_ISLNK(info.st_mode) or not stat.S_ISREG(info.st_mode):
                    raise LabError('recovery_set_copy_unsafe', 'The Recovery Set copy contains an unsafe file')
                total += info.st_size
                if total > 64 * 1024 * 1024:
                    raise LabError('recovery_set_copy_limit', 'The Recovery Set copy exceeds the laboratory limit')
                _copy_regular(source, target_dir / name, max_bytes=64 * 1024 * 1024, current_total=total - info.st_size)
        verify_recovery_set(
            stage,
            expected_trust_sha256=expected_trust_sha256,
            expected_set_id=source_root.name,
        )
        publish(stage, destination)
    except Exception:
        shutil.rmtree(stage, ignore_errors=True)
        raise
    copied = verify_recovery_set(destination, expected_trust_sha256=expected_trust_sha256)
    return {
        'status': 'VERIFIED',
        'phase': '9.3',
        'source_set_id': verification['recovery_set_id'],
        'recovery_set_id': copied['recovery_set_id'],
        'root': str(destination),
        'trust_sha256': copied['trust_sha256'],
        'members': copied['members'],
        'limitation': 'Copia en otro directorio del mismo dispositivo; no es proteccion fisica independiente.',
    }
