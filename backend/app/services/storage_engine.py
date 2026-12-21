"""Local storage engine for administrative metadata and small, authorized files.

The engine is deliberately separate from the Phase 2/2.1 ciphertext repository:
it never reads recovery keys, never executes external commands and never deletes
historical backups. Physical operations are limited to configured roots.
"""
from __future__ import annotations

import hashlib
import json
import os
import shutil
import uuid
from pathlib import Path

from sqlalchemy import func, select

from backend.app.core.errors import APIError, conflict, not_found
from backend.app.core.time import as_utc, utcnow
from backend.app.models.entities import (
    Alert,
    BackupArtifact,
    BackupCopy,
    BackupPolicy,
    StorageCapacitySnapshot,
    StorageLocation,
    StorageReconciliationReport,
    System,
)
from backend.app.models.enums import (
    AlertSeverity,
    AlertStatus,
    AuthenticityStatus,
    CapacitySource,
    CatalogStatus,
    CopyStatus,
    EncryptionStatus,
    ExecutionMode,
    JobType,
    ReconciliationStatus,
    RecoveryStatus,
    StorageHealthScenario,
    StorageStatus,
    VerificationStatus,
)
from backend.app.repositories.admin import (
    BackupArtifactRepository,
    BackupCopyRepository,
    StorageLocationRepository,
    count_by,
)
from backend.app.schemas.retention import RetentionCandidate
from backend.app.security.validation import relative_reference
from backend.app.services import audit
from backend.app.services.common import commit, page

WRITABLE_STATUSES = {StorageStatus.AVAILABLE, StorageStatus.ACTIVE, StorageStatus.LOW_SPACE}
BLOCKED_STATUSES = {
    StorageStatus.OFFLINE,
    StorageStatus.UNAVAILABLE,
    StorageStatus.READ_ONLY,
    StorageStatus.FULL,
    StorageStatus.UNVERIFIED,
    StorageStatus.ERROR,
    StorageStatus.DISABLED,
    StorageStatus.DEGRADED,
}


class StorageRootPolicy:
    def __init__(self, settings):
        self.roots = {alias: Path(path) for alias, path in settings.storage_roots}

    def root(self, alias):
        root = self.roots.get(alias)
        if root is None:
            raise APIError(422, 'unauthorized_storage_root', 'The storage root is not authorized', {'allowed': sorted(self.roots)})
        return root

    def resolve(self, alias, reference, create=False):
        root = self.root(alias)
        normalized = relative_reference(reference, 'storage_reference', 255)
        if root.is_symlink():
            raise APIError(422, 'unsafe_storage_root', 'The configured storage root cannot be a symlink')
        if create:
            root.mkdir(mode=0o700, parents=True, exist_ok=True)
        base = root.resolve()
        target = root
        for part in Path(normalized).parts:
            target = target / part
            if target.exists() and target.is_symlink():
                raise APIError(422, 'unsafe_storage_path', 'Symbolic links are not allowed in storage paths')
        resolved = target.resolve(strict=False)
        if resolved != base and base not in resolved.parents:
            raise APIError(422, 'storage_path_escape', 'The storage path escapes the authorized root')
        return target

    def root_path(self, alias):
        return self.root(alias)

    def resolve_location(self, location, reference=None):
        base = location.location_reference
        if reference is not None:
            base = f'{base}/{reference}'
        return self.resolve(location.root_alias, base)


def sha256_file(path):
    digest = hashlib.sha256()
    with Path(path).open('rb') as stream:
        for block in iter(lambda: stream.read(64 * 1024), b''):
            digest.update(block)
    return digest.hexdigest()


def _catalog_bytes(session, location_id):
    artifacts = session.scalar(
        select(func.coalesce(func.sum(BackupArtifact.size_bytes), 0)).where(BackupArtifact.storage_location_id == location_id)
    ) or 0
    copies = session.scalar(
        select(func.coalesce(func.sum(BackupCopy.size_bytes), 0)).where(BackupCopy.storage_location_id == location_id)
    ) or 0
    return int(artifacts) + int(copies)


def _percent(used, total):
    if not total:
        return 100.0 if used else 0.0
    return round(min(100.0, max(0.0, used * 100.0 / total)), 2)


def _safe_path_reference(value):
    return relative_reference(value, 'storage_reference', 255)


def _is_recoverable(artifact):
    return (
        artifact.execution_mode != ExecutionMode.LOCAL_LAB
        and artifact.verification_status == VerificationStatus.VERIFIED
        and artifact.authenticity_status == AuthenticityStatus.VERIFIED
        and artifact.encryption_status == EncryptionStatus.ENCRYPTED
        and artifact.catalog_status not in {CatalogStatus.INVALID, CatalogStatus.MISSING}
    )


class ExternalDiskDetector:
    """Read-only inspection plus deterministic scenarios for external disks."""

    def __init__(self, settings):
        self.policy = StorageRootPolicy(settings)

    def inspect(self, location, scenario: StorageHealthScenario | None = None):
        detected_at = utcnow()
        reason = []
        if scenario is not None:
            connected = scenario not in {StorageHealthScenario.DISCONNECTED, StorageHealthScenario.MOUNTPOINT_WITHOUT_DEVICE}
            mounted = connected
            read_only = scenario == StorageHealthScenario.READ_ONLY
            identity_verified = scenario in {StorageHealthScenario.CONNECTED, StorageHealthScenario.FULL, StorageHealthScenario.READ_ONLY}
            if scenario == StorageHealthScenario.DISCONNECTED:
                reason.append('simulated_disconnected')
            elif scenario == StorageHealthScenario.MOUNTPOINT_WITHOUT_DEVICE:
                reason.append('mountpoint_without_device')
            elif scenario == StorageHealthScenario.WRONG_DEVICE:
                identity_verified = False
                reason.append('device_identity_mismatch')
            elif scenario == StorageHealthScenario.READ_ONLY:
                reason.append('simulated_read_only')
            elif scenario == StorageHealthScenario.FULL:
                reason.append('simulated_full')
            return {
                'connected': connected,
                'mounted': mounted,
                'read_only': read_only,
                'device_identity': location.device_identity,
                'device_identity_verified': identity_verified,
                'simulated': True,
                'scenario': scenario.value,
                'reasons': reason,
                'available_override': 0 if scenario == StorageHealthScenario.FULL else None,
                'checked_at': detected_at,
            }

        try:
            path = self.policy.resolve(location.root_alias, location.location_reference)
        except APIError:
            return {
                'connected': False, 'mounted': False, 'read_only': False,
                'device_identity': None, 'device_identity_verified': False,
                'simulated': location.operation_mode == ExecutionMode.SIMULATED,
                'scenario': None, 'reasons': ['unauthorized_or_unsafe_path'],
                'available_override': None, 'checked_at': detected_at,
            }
        root = self.policy.root_path(location.root_alias)
        exists = path.is_dir()
        mounted = exists and not path.is_symlink()
        read_only = False
        if exists:
            read_only = not os.access(path, os.W_OK)
            if location.storage_type.value in {'EXTERNAL', 'HDD', 'SSD', 'NAS'} and not os.path.ismount(root):
                mounted = False
                reason.append('mountpoint_without_device')
        if not exists:
            reason.append('path_missing')
        if path.is_symlink():
            reason.append('symlink_rejected')
        if read_only:
            reason.append('read_only')
        marker = root / '.sentinel-volume.json'
        actual_identity = None
        identity_verified = False
        if marker.is_file() and not marker.is_symlink():
            try:
                data = json.loads(marker.read_text(encoding='utf-8'))
                if isinstance(data, dict) and isinstance(data.get('volume_id'), str):
                    actual_identity = data['volume_id']
            except (OSError, ValueError, TypeError):
                reason.append('identity_marker_invalid')
        if actual_identity is None and exists:
            try:
                actual_identity = f'dev:{path.stat().st_dev}'
            except OSError:
                pass
        if location.device_identity and actual_identity:
            identity_verified = location.device_identity == actual_identity
            if not identity_verified:
                reason.append('device_identity_mismatch')
        elif location.device_identity:
            reason.append('device_identity_unavailable')
        return {
            'connected': bool(mounted),
            'mounted': bool(mounted),
            'read_only': read_only,
            'device_identity': actual_identity,
            'device_identity_verified': identity_verified,
            'simulated': location.operation_mode == ExecutionMode.SIMULATED,
            'scenario': None,
            'reasons': reason,
            'available_override': None,
            'checked_at': detected_at,
        }


class CapacityMonitor:
    def __init__(self, session, settings, detector=None):
        self.session = session
        self.settings = settings
        self.policy = StorageRootPolicy(settings)
        self.detector = detector or ExternalDiskDetector(settings)

    def backup_bytes(self, location_id):
        return _catalog_bytes(self.session, location_id)

    def evaluate(self, location, detection=None, persist=False, record=False):
        detection = detection or self.detector.inspect(location)
        backup_bytes = self.backup_bytes(location.id)
        reasons = list(detection.get('reasons') or [])
        simulated = bool(detection.get('simulated'))
        total = location.total_bytes
        available = location.available_bytes
        source = CapacitySource.SIMULATED if simulated else CapacitySource.MEASURED
        capacity_verified = False
        measured_used = None

        if simulated:
            total = detection.get('total_override') or total or location.configured_capacity_bytes
            available = detection.get('available_override')
            if available is None:
                available = location.available_bytes
            if total is not None and available is None:
                available = max(total - backup_bytes - location.reserved_bytes, 0)
            if total is None and available is not None:
                total = available + backup_bytes + location.reserved_bytes
            source = CapacitySource.SIMULATED
        else:
            try:
                path = self.policy.resolve(location.root_alias, location.location_reference)
                usage = shutil.disk_usage(path)
                total, available, measured_used = usage.total, usage.free, usage.used
                capacity_verified = True
            except (OSError, APIError) as error:
                reasons.append('capacity_unavailable')
                total = available = None
                if isinstance(error, APIError):
                    reasons.append('storage_path_invalid')

        if total is not None and total < 0:
            total = None
        if available is not None:
            available = max(0, min(int(available), int(total) if total is not None else int(available)))
        if available is not None and total is not None:
            used = int(total) - int(available)
        elif measured_used is not None:
            used = int(measured_used)
        else:
            used = backup_bytes + location.reserved_bytes
        used = max(0, used)
        usage_percent = _percent(used, total)
        minimum_free = max(int(location.minimum_free_bytes), int(self.settings.storage_minimum_free_bytes))
        free_after_reserve = (available - location.reserved_bytes) if available is not None else None

        if not detection.get('connected'):
            status = StorageStatus.OFFLINE
            level = 'blocked'
            reasons.append('disconnected')
            writes_allowed = False
        elif location.status == StorageStatus.DISABLED:
            status = StorageStatus.DISABLED
            level = 'blocked'
            writes_allowed = False
        elif detection.get('read_only'):
            status = StorageStatus.READ_ONLY
            level = 'blocked'
            reasons.append('read_only')
            writes_allowed = False
        elif total is None or available is None:
            status = StorageStatus.UNVERIFIED
            level = 'blocked'
            reasons.append('capacity_unverified')
            writes_allowed = False
        elif (location.device_identity and not detection.get('device_identity_verified')) or detection.get('scenario') == 'wrong_device':
            status = StorageStatus.UNVERIFIED
            level = 'blocked'
            reasons.append('device_identity_unverified')
            writes_allowed = False
        elif usage_percent >= location.block_percent:
            status = StorageStatus.FULL
            level = 'blocked'
            reasons.append('block_threshold_reached')
            writes_allowed = False
        elif free_after_reserve is not None and free_after_reserve <= minimum_free:
            status = StorageStatus.LOW_SPACE
            level = 'blocked'
            reasons.append('minimum_free_space_reached')
            writes_allowed = False
        elif usage_percent >= location.critical_percent:
            status = StorageStatus.LOW_SPACE
            level = 'critical'
            reasons.append('critical_threshold_reached')
            writes_allowed = True
        elif usage_percent >= location.warning_percent:
            status = StorageStatus.LOW_SPACE
            level = 'warning'
            reasons.append('warning_threshold_reached')
            writes_allowed = True
        else:
            status = StorageStatus.AVAILABLE
            level = 'ok'
            writes_allowed = True

        if location.read_only:
            status = StorageStatus.READ_ONLY
            level = 'blocked'
            writes_allowed = False
            reasons.append('administratively_read_only')

        result = {
            'storage_location_id': location.id,
            'total_bytes': int(total) if total is not None else None,
            'available_bytes': int(available) if available is not None else None,
            'used_bytes': int(used),
            'backup_bytes': int(backup_bytes),
            'reserved_bytes': int(location.reserved_bytes),
            'minimum_free_bytes': minimum_free,
            'usage_percent': usage_percent,
            'warning_percent': location.warning_percent,
            'critical_percent': location.critical_percent,
            'block_percent': location.block_percent,
            'level': level,
            'status': status,
            'writes_allowed': writes_allowed,
            'capacity_verified': capacity_verified,
            'source': source,
            'simulated': simulated,
            'observed_at': utcnow(),
            'note': 'Simulated capacity values; no external disk was accessed.' if simulated else 'Capacity measured read-only from an authorized local path.',
            'connected': bool(detection.get('connected')),
            'mounted': bool(detection.get('mounted')),
            'read_only': bool(detection.get('read_only')) or location.read_only,
            'device_identity': detection.get('device_identity'),
            'device_identity_verified': bool(detection.get('device_identity_verified')),
            'scenario': detection.get('scenario'),
            'reasons': sorted(set(reasons)),
            'checked_at': detection.get('checked_at') or utcnow(),
        }
        if persist:
            location.total_bytes = result['total_bytes']
            location.available_bytes = result['available_bytes']
            location.used_bytes = result['used_bytes']
            location.backup_bytes = result['backup_bytes']
            location.capacity_verified = result['capacity_verified']
            if location.status != StorageStatus.DISABLED:
                location.status = result['status']
            location.last_checked_at = result['observed_at']
            location.last_capacity_at = result['observed_at']
            location.last_error = ';'.join(result['reasons'])[:500] if result['reasons'] else None
            if record:
                snapshot = StorageCapacitySnapshot(
                    storage_location_id=location.id,
                    observed_at=result['observed_at'],
                    total_bytes=result['total_bytes'],
                    available_bytes=result['available_bytes'],
                    used_bytes=result['used_bytes'],
                    backup_bytes=result['backup_bytes'],
                    reserved_bytes=result['reserved_bytes'],
                    source=result['source'],
                    simulated=result['simulated'],
                )
                self.session.add(snapshot)
        return result


class StorageAlertService:
    def __init__(self, session):
        self.session = session

    def list(self, params, status=None, severity=None, storage_location_id=None):
        statement = select(Alert).where(Alert.category == 'storage')
        if status is not None:
            statement = statement.where(Alert.status == status)
        if severity is not None:
            statement = statement.where(Alert.severity == severity)
        if storage_location_id is not None:
            statement = statement.where(Alert.storage_location_id == storage_location_id)
        statement = statement.order_by(Alert.created_at.desc(), Alert.id)
        total = self.session.scalar(select(func.count()).select_from(statement.subquery())) or 0
        items = list(self.session.scalars(statement.offset((params.page - 1) * params.page_size).limit(params.page_size)).all())
        return page(items, total, params)

    def sync(self, location, capacity, is_demo=False):
        bad = (
            capacity['status'] in {StorageStatus.OFFLINE, StorageStatus.READ_ONLY, StorageStatus.FULL, StorageStatus.ERROR}
            or (capacity['status'] == StorageStatus.LOW_SPACE and capacity['level'] in {'warning', 'critical', 'blocked'})
        )
        if not bad:
            return None
        severity = AlertSeverity.CRITICAL if capacity['level'] == 'blocked' else AlertSeverity.HIGH
        existing = self.session.scalar(
            select(Alert).where(
                Alert.category == 'storage',
                Alert.storage_location_id == location.id,
                Alert.status == AlertStatus.OPEN,
                Alert.title == f'Storage {capacity["status"].value}: {location.name}',
            )
        )
        if existing is not None:
            return existing
        alert = Alert(
            storage_location_id=location.id,
            severity=severity,
            status=AlertStatus.OPEN,
            category='storage',
            title=f'Storage {capacity["status"].value}: {location.name}',
            message='; '.join(capacity['reasons']) or 'Storage is not available for writes.',
            is_demo=is_demo or location.is_demo,
        )
        self.session.add(alert)
        self.session.flush()
        return alert


class StorageService:
    def __init__(self, session, settings):
        self.session = session
        self.settings = settings
        self.repository = StorageLocationRepository(session)
        self.monitor = CapacityMonitor(session, settings)
        self.alerts = StorageAlertService(session)

    def list(self, params, storage_type=None, status=None, is_primary=None, root_alias=None):
        items, total = self.repository.list(params, storage_type, status, is_primary, root_alias)
        return page(items, total, params)

    def get(self, location_id):
        location = self.repository.get(location_id)
        if location is None:
            raise not_found('storage location')
        return location

    def _duplicate(self, name, alias, reference):
        return self.session.scalar(
            select(StorageLocation.id).where(
                (StorageLocation.name == name)
                | ((StorageLocation.root_alias == alias) & (StorageLocation.location_reference == reference))
            )
        )

    def create(self, payload, principal, request_id=None):
        if payload.operation_mode != ExecutionMode.SIMULATED:
            raise APIError(403, 'real_operations_disabled', 'Real storage operations are disabled in Phase 4')
        if self._duplicate(payload.name, payload.root_alias, payload.location_reference) is not None:
            raise conflict('duplicate_storage_location', 'A storage location with that name or path already exists')
        policy = StorageRootPolicy(self.settings)
        path = policy.resolve(payload.root_alias, payload.location_reference, create=payload.storage_type.value in {'LOCAL', 'WINDOWS_DIRECTORY'})
        if payload.storage_type.value in {'LOCAL', 'WINDOWS_DIRECTORY'}:
            try:
                path.mkdir(mode=0o700, parents=True, exist_ok=True)
            except OSError as error:
                raise APIError(422, 'storage_path_unavailable', 'The storage path cannot be created') from error
        if payload.is_primary:
            for other in self.session.scalars(select(StorageLocation).where(StorageLocation.is_primary.is_(True))).all():
                other.is_primary = False
        location = StorageLocation(
            name=payload.name,
            storage_type=payload.storage_type,
            root_alias=payload.root_alias,
            location_reference=payload.location_reference,
            configured_capacity_bytes=payload.configured_capacity_bytes,
            total_bytes=payload.total_bytes,
            available_bytes=payload.available_bytes,
            reserved_bytes=payload.reserved_bytes,
            minimum_free_bytes=max(payload.minimum_free_bytes, self.settings.storage_minimum_free_bytes),
            warning_percent=payload.warning_percent,
            critical_percent=payload.critical_percent,
            block_percent=payload.block_percent,
            is_primary=payload.is_primary,
            read_only=payload.read_only,
            device_identity=payload.device_identity,
            device_identity_verified=payload.device_identity_verified,
            operation_mode=ExecutionMode.SIMULATED,
            status=StorageStatus.UNVERIFIED,
            capacity_verified=False,
            is_demo=False,
        )
        self.session.add(location)
        self.session.flush()
        capacity = self.monitor.evaluate(location, persist=True, record=True)
        self.alerts.sync(location, capacity)
        audit.record(
            self.session, principal, 'storage.create', 'storage_location', location.id,
            request_id=request_id,
            details={'name': location.name, 'root_alias': location.root_alias, 'reference': location.location_reference, 'simulated': True},
        )
        commit(self.session)
        self.session.refresh(location)
        return location

    def update(self, location_id, payload, principal, request_id=None):
        location = self.get(location_id)
        values = payload.model_dump(exclude_unset=True)
        if values.get('name') is not None:
            duplicate = self.session.scalar(
                select(StorageLocation.id).where(StorageLocation.name == values['name'], StorageLocation.id != location.id)
            )
            if duplicate is not None:
                raise conflict('duplicate_storage_location', 'A storage location with that name already exists')
            location.name = values['name']
        for key in (
            'configured_capacity_bytes', 'total_bytes', 'available_bytes', 'reserved_bytes', 'minimum_free_bytes',
            'warning_percent', 'critical_percent', 'block_percent', 'is_primary', 'read_only',
            'device_identity', 'device_identity_verified',
        ):
            if key in values and values[key] is not None:
                setattr(location, key, values[key])
        if location.warning_percent >= location.critical_percent or location.critical_percent >= location.block_percent:
            raise APIError(422, 'invalid_storage_thresholds', 'Storage thresholds must be ordered warning < critical < block')
        if values.get('is_primary'):
            for other in self.session.scalars(select(StorageLocation).where(StorageLocation.is_primary.is_(True), StorageLocation.id != location.id)).all():
                other.is_primary = False
        self.session.flush()
        capacity = self.monitor.evaluate(location, persist=True, record=True)
        self.alerts.sync(location, capacity)
        audit.record(
            self.session, principal, 'storage.update', 'storage_location', location.id,
            request_id=request_id,
            details={'name': location.name, 'status': location.status.value},
        )
        commit(self.session)
        self.session.refresh(location)
        return location

    def capacity(self, location_id):
        location = self.get(location_id)
        result = self.monitor.evaluate(location, persist=True, record=True)
        self.alerts.sync(location, result)
        commit(self.session)
        return result

    def health(self, location_id, scenario=None):
        location = self.get(location_id)
        detection = self.monitor.detector.inspect(location, scenario) if scenario else None
        result = self.monitor.evaluate(location, detection=detection, persist=scenario is None, record=scenario is None)
        if scenario is None:
            self.alerts.sync(location, result)
            commit(self.session)
        result['name'] = location.name
        result['reasons'] = sorted(set(result.get('reasons') or []))
        result['notes'] = [result['note']]
        return result

    def summary(self):
        locations = list(self.session.scalars(select(StorageLocation)).all())
        summaries = []
        total = available = used = backup = reserved = 0
        available_locations = 0
        for location in locations:
            capacity = self.monitor.evaluate(location, persist=False, record=False)
            if capacity['writes_allowed']:
                available_locations += 1
            total += capacity['total_bytes'] or 0
            available += capacity['available_bytes'] or 0
            used += capacity['used_bytes'] or 0
            backup += capacity['backup_bytes'] or 0
            reserved += capacity['reserved_bytes'] or 0
            summaries.append({
                'id': location.id,
                'name': location.name,
                'status': capacity['status'],
                'total_bytes': capacity['total_bytes'],
                'available_bytes': capacity['available_bytes'],
                'used_bytes': capacity['used_bytes'],
                'backup_bytes': capacity['backup_bytes'],
                'usage_percent': capacity['usage_percent'],
                'capacity_verified': capacity['capacity_verified'],
                'is_primary': location.is_primary,
                'simulated': capacity['simulated'],
            })
        retention = RetentionEngine(self.session, self.settings).preview(None, None, None)
        return {
            'generated_at': utcnow(),
            'mode': 'SIMULATED',
            'simulated': True,
            'locations_total': len(locations),
            'locations_available': available_locations,
            'capacity_total_bytes': total,
            'available_bytes': available,
            'used_bytes': used,
            'backup_bytes': backup,
            'reserved_bytes': reserved,
            'usage_percent': _percent(used, total),
            'capacity_verified': bool(locations) and all(item['capacity_verified'] for item in summaries),
            'backups_total': count_by(self.session, BackupArtifact),
            'copies_total': count_by(self.session, BackupCopy),
            'verified_copies': count_by(self.session, BackupCopy, BackupCopy.status == CopyStatus.VERIFIED),
            'pending_verification': count_by(self.session, BackupArtifact, BackupArtifact.verification_status == VerificationStatus.PENDING),
            'corrupt_backups': count_by(self.session, BackupArtifact, BackupArtifact.verification_status == VerificationStatus.FAILED),
            'disconnected_locations': count_by(
                self.session, StorageLocation,
                StorageLocation.status.in_([StorageStatus.OFFLINE, StorageStatus.UNAVAILABLE, StorageStatus.ERROR]),
            ),
            'open_alerts': count_by(self.session, Alert, Alert.category == 'storage', Alert.status == AlertStatus.OPEN),
            'retention_candidates': len(retention['candidates']),
            'reclaimable_bytes': retention['reclaimable_bytes'],
            'locations': summaries,
            'notes': [
                'Storage metrics are administrative and simulated unless explicitly measured on an authorized path.',
                'No real external disk, NEUBOX host or production filesystem was accessed.',
                'Retention preview is non-destructive; no file was deleted.',
            ],
        }

    def usage_by_system(self):
        systems = list(self.session.scalars(select(System).order_by(System.name)).all())
        artifacts = list(self.session.scalars(select(BackupArtifact)).all())
        copies = list(self.session.scalars(select(BackupCopy)).all())
        items = []
        for system in systems:
            own = [artifact for artifact in artifacts if artifact.system_id == system.id]
            own_ids = {artifact.id for artifact in own}
            own_copies = [copy for copy in copies if copy.artifact_id in own_ids]
            primary_bytes = sum(artifact.size_bytes for artifact in own)
            copy_bytes = sum(copy.size_bytes for copy in own_copies)
            last = max((as_utc(artifact.created_at) for artifact in own), default=None)
            items.append({
                'system_id': system.id,
                'system_name': system.name,
                'backups_count': len(own),
                'verified_backups': sum(1 for artifact in own if _is_recoverable(artifact)),
                'primary_bytes': primary_bytes,
                'copy_bytes': copy_bytes,
                'total_bytes': primary_bytes + copy_bytes,
                'last_backup_at': last,
                'simulated': all(artifact.execution_mode == ExecutionMode.SIMULATED for artifact in own) if own else True,
            })
        return {
            'generated_at': utcnow(),
            'mode': 'SIMULATED',
            'simulated': True,
            'items': items,
            'total_bytes': sum(item['total_bytes'] for item in items),
        }


class BackupCatalogService:
    def __init__(self, session, settings=None):
        self.session = session
        self.settings = settings
        self.repository = BackupArtifactRepository(session)

    def list(self, params, **filters):
        items, total = self.repository.list(params, **filters)
        return page(items, total, params)

    def get(self, artifact_id):
        artifact = self.repository.get(artifact_id)
        if artifact is None:
            raise not_found('backup artifact')
        return artifact

    def copies(self, artifact_id, params):
        self.get(artifact_id)
        repository = BackupCopyRepository(self.session)
        items, total = repository.list(params, artifact_id=artifact_id)
        return page(items, total, params)

    def register_from_file(self, system_id, location_id, reference, principal, request_id=None, **metadata):
        if self.settings is None:
            raise ValueError('settings are required to register a physical file')
        system = self.session.get(System, system_id)
        if system is None:
            raise not_found('system')
        location = self.session.get(StorageLocation, location_id)
        if location is None:
            raise not_found('storage location')
        policy = StorageRootPolicy(self.settings)
        path = policy.resolve_location(location, reference)
        if path.is_symlink() or not path.is_file():
            raise conflict('invalid_backup_reference', 'The catalog reference must be a regular file inside an authorized root')
        size = path.stat().st_size
        digest = sha256_file(path)
        if self.session.scalar(
            select(BackupArtifact.id).where(
                BackupArtifact.storage_location_id == location.id,
                BackupArtifact.storage_reference == reference,
            )
        ) is not None:
            raise conflict('duplicate_backup_reference', 'A catalog entry already uses that location and reference')
        artifact = BackupArtifact(
            system_id=system.id,
            hosting_account_id=system.hosting_account_id,
            retention_policy_id=metadata.get('retention_policy_id'),
            storage_location_id=location.id,
            backup_type=metadata.get('backup_type', JobType.FULL),
            agent_identity=metadata.get('agent_identity'),
            size_bytes=size,
            sha256=digest,
            encryption_status=metadata.get('encryption_status', EncryptionStatus.PENDING),
            authenticity_status=metadata.get('authenticity_status', AuthenticityStatus.PENDING),
            verification_status=metadata.get('verification_status', VerificationStatus.PENDING),
            catalog_status=metadata.get('catalog_status', CatalogStatus.RECEIVED),
            recovery_status=RecoveryStatus.NOT_REQUESTED,
            storage_reference=reference,
            manifest_version=metadata.get('manifest_version', '1'),
            key_id=metadata.get('key_id', 'unverified-development-key'),
            manifest_valid=metadata.get('manifest_valid', True),
            physical_expected=True,
            is_pinned=metadata.get('is_pinned', False),
            pin_reason=metadata.get('pin_reason'),
            execution_mode=ExecutionMode.SIMULATED,
            is_demo=False,
        )
        self.session.add(artifact)
        self.session.flush()
        audit.record(
            self.session, principal, 'backup.register', 'backup_artifact', artifact.id,
            request_id=request_id,
            details={'system_id': str(system.id), 'storage_location_id': str(location.id), 'sha256': digest, 'size_bytes': size, 'provenance': 'simulated'},
        )
        commit(self.session)
        self.session.refresh(artifact)
        return artifact


class RetentionEngine:
    def __init__(self, session, settings):
        self.session = session
        self.settings = settings

    def _configs(self, system_id, policy_id):
        statement = select(BackupPolicy).where(BackupPolicy.system_id == system_id, BackupPolicy.enabled.is_(True))
        if policy_id is not None:
            statement = statement.where(BackupPolicy.id == policy_id)
        return list(self.session.scalars(statement.order_by(BackupPolicy.created_at)).all())

    def _finish(self, result, principal, request_id):
        if principal is not None:
            policy_ids = result.get('policy_ids', [])
            entity_id = (
                str(result['system_id']) if result.get('system_id') else
                f'policy:{policy_ids[0]}' if policy_ids else 'all'
            )
            audit.record(
                self.session, principal, 'retention.preview', 'retention_plan', entity_id,
                request_id=request_id,
                details={
                    'dry_run': True,
                    'deletion_performed': False,
                    'system_id': str(result.get('system_id')) if result.get('system_id') else None,
                    'policy_ids': [str(item) for item in result.get('policy_ids', [])],
                    'candidates': len(result.get('candidates', [])),
                    'reclaimable_bytes': result.get('reclaimable_bytes', 0),
                },
            )
            commit(self.session)
        return result

    def preview(self, system_id, policy_id, principal=None, request_id=None, dry_run=True):
        if not dry_run:
            raise APIError(403, 'retention_execution_disabled', 'Retention execution is disabled in Phase 4; only dry-run previews are allowed')
        if system_id is not None:
            system = self.session.get(System, system_id)
            if system is None:
                raise not_found('system')
        policies = []
        if policy_id is not None:
            policy = self.session.get(BackupPolicy, policy_id)
            if policy is None:
                raise not_found('backup policy')
            if system_id is not None and policy.system_id != system_id:
                raise conflict('policy_system_mismatch', 'The policy does not belong to the selected system')
            policies = [policy]
        elif system_id is not None:
            policies = self._configs(system_id, None)
        else:
            policies = list(self.session.scalars(select(BackupPolicy).where(BackupPolicy.enabled.is_(True))).all())
        if not policies:
            return self._finish({
                'generated_at': utcnow(), 'dry_run': True, 'execution_enabled': False,
                'deletion_performed': False, 'system_id': system_id, 'policy_ids': [],
                'total_artifacts': 0, 'candidates': [], 'retained': [],
                'reclaimable_bytes': 0,
                'warnings': ['No enabled retention policy was found.'],
                'notes': ['Retention is a preview only; no file was deleted.'],
            }, principal, request_id)
        policy_ids = [policy.id for policy in policies]
        system_ids = {policy.system_id for policy in policies}
        artifacts = list(self.session.scalars(select(BackupArtifact).where(BackupArtifact.system_id.in_(system_ids))).all())
        now = utcnow()
        by_system = {}
        for artifact in artifacts:
            by_system.setdefault(artifact.system_id, []).append(artifact)
        candidates = []
        retained = []
        protected_ids = set()
        warnings = []
        for current_system_id, items in by_system.items():
            items = sorted(items, key=lambda item: as_utc(item.created_at), reverse=True)
            recoverable = [item for item in items if _is_recoverable(item)]
            latest = recoverable[0] if recoverable else None
            latest_id = latest.id if latest else None
            only_recoverable = len(recoverable) == 1
            system_policies = [policy for policy in policies if policy.system_id == current_system_id]
            minimum_copies = max((policy.minimum_copies for policy in system_policies), default=1)
            minimum_ids = {item.id for item in recoverable[:minimum_copies]}
            for artifact in items:
                reasons = []
                protected = False
                if artifact.is_pinned and any(policy.protect_pinned for policy in system_policies):
                    protected = True
                    reasons.append('pinned')
                if artifact.id == latest_id:
                    protected = True
                    reasons.append('last_valid_backup')
                if artifact.id in minimum_ids:
                    protected = True
                    reasons.append('minimum_copies')
                if only_recoverable and _is_recoverable(artifact):
                    protected = True
                    reasons.append('only_recoverable_copy')
                if not _is_recoverable(artifact):
                    protected = True
                    reasons.append('not_recoverable_requires_review')
                age = max(0, (now - as_utc(artifact.created_at)).days)
                in_daily = False
                in_weekly = False
                in_monthly = False
                for policy in system_policies:
                    if age <= policy.retention_days:
                        in_daily = True
                    if age <= policy.weekly_retention_weeks * 7:
                        in_weekly = True
                    if age <= policy.monthly_retention_months * 30:
                        in_monthly = True
                if in_daily:
                    protected = True
                    reasons.append('inside_daily_window')
                else:
                    if in_weekly:
                        week = (as_utc(artifact.created_at).isocalendar()[0], as_utc(artifact.created_at).isocalendar()[1])
                        newest = max(
                            (item for item in items if (as_utc(item.created_at).isocalendar()[0], as_utc(item.created_at).isocalendar()[1]) == week),
                            key=lambda item: as_utc(item.created_at),
                        )
                        if newest.id == artifact.id:
                            protected = True
                            reasons.append('weekly_representative')
                        else:
                            reasons.append('weekly_duplicate')
                    elif in_monthly:
                        month = (as_utc(artifact.created_at).year, as_utc(artifact.created_at).month)
                        newest = max(
                            (item for item in items if (as_utc(item.created_at).year, as_utc(item.created_at).month) == month),
                            key=lambda item: as_utc(item.created_at),
                        )
                        if newest.id == artifact.id:
                            protected = True
                            reasons.append('monthly_representative')
                        else:
                            reasons.append('monthly_duplicate')
                    else:
                        reasons.append('outside_retention_windows')
                if protected:
                    retained.append(RetentionCandidate(
                        artifact_id=artifact.id, system_id=artifact.system_id,
                        policy_id=artifact.retention_policy_id, created_at=as_utc(artifact.created_at),
                        age_days=age, size_bytes=artifact.size_bytes, reason=';'.join(reasons),
                        protected=True, protected_reasons=sorted(set(reasons)), reclaimable=False,
                    ))
                    protected_ids.add(artifact.id)
                else:
                    candidates.append(RetentionCandidate(
                        artifact_id=artifact.id, system_id=artifact.system_id,
                        policy_id=artifact.retention_policy_id, created_at=as_utc(artifact.created_at),
                        age_days=age, size_bytes=artifact.size_bytes, reason=';'.join(reasons) or 'outside_retention_windows',
                        protected=False, protected_reasons=[], reclaimable=True,
                    ))
        warnings.append('Retention execution is disabled in Phase 4; this is a dry-run plan only.')
        if any(artifact.execution_mode == ExecutionMode.SIMULATED for artifact in artifacts):
            warnings.append('The plan may include simulated catalog entries; they are not real protection.')
        return self._finish({
            'generated_at': now, 'dry_run': True, 'execution_enabled': False,
            'deletion_performed': False, 'system_id': system_id, 'policy_ids': policy_ids,
            'total_artifacts': len(artifacts), 'candidates': candidates, 'retained': retained,
            'reclaimable_bytes': sum(item.size_bytes for item in candidates),
            'warnings': warnings,
            'notes': ['No backup, artifact, file or historical evidence was deleted.'],
        }, principal, request_id)


class StorageReconciliationService:
    def __init__(self, session, settings):
        self.session = session
        self.settings = settings

    def _artifact_path(self, policy, location, reference):
        return policy.resolve_location(location, reference)

    def preview(self, payload, principal, request_id=None):
        locations = []
        if payload.storage_location_id is not None:
            location = self.session.get(StorageLocation, payload.storage_location_id)
            if location is None:
                raise not_found('storage location')
            locations = [location]
        else:
            locations = list(self.session.scalars(select(StorageLocation).order_by(StorageLocation.name)).all())
        policy = StorageRootPolicy(self.settings)
        monitor = CapacityMonitor(self.session, self.settings)
        issues = []
        summary = {
            'locations_checked': 0, 'artifacts_checked': 0, 'copies_checked': 0,
            'orphan_files': 0, 'issues': 0, 'by_type': {},
        }
        known = set()
        seen_hashes = {}
        scan_limit = min(payload.max_files, self.settings.storage_max_scan_files)
        for location in locations:
            capability = monitor.evaluate(location, persist=False, record=False)
            if capability['status'] in {StorageStatus.OFFLINE, StorageStatus.UNAVAILABLE, StorageStatus.ERROR}:
                issues.append({
                    'type': 'location_disconnected', 'severity': 'high', 'storage_location_id': location.id,
                    'artifact_id': None, 'reference': None,
                    'message': 'Storage location is not connected; physical reconciliation was limited.',
                    'expected': 'connected', 'actual': capability['status'].value, 'simulated': capability['simulated'],
                })
            artifacts = list(self.session.scalars(
                select(BackupArtifact).where(BackupArtifact.storage_location_id == location.id)
            ).all())
            copies = list(self.session.scalars(
                select(BackupCopy).where(BackupCopy.storage_location_id == location.id)
            ).all())
            summary['locations_checked'] += 1
            summary['artifacts_checked'] += len(artifacts)
            summary['copies_checked'] += len(copies)
            for artifact in artifacts:
                previous_artifact_id = seen_hashes.get(artifact.sha256)
                if previous_artifact_id is not None and previous_artifact_id != artifact.id:
                    issues.append({
                        'type': 'duplicate_artifact', 'severity': 'medium', 'storage_location_id': location.id,
                        'artifact_id': artifact.id, 'reference': artifact.storage_reference,
                        'message': 'Another catalog entry has the same content hash.',
                        'expected': str(previous_artifact_id), 'actual': artifact.sha256, 'simulated': True,
                    })
                else:
                    seen_hashes[artifact.sha256] = artifact.id
                if not artifact.physical_expected:
                    continue
                try:
                    path = self._artifact_path(policy, location, artifact.storage_reference)
                except APIError as error:
                    issues.append({
                        'type': 'invalid_path', 'severity': 'high', 'storage_location_id': location.id,
                        'artifact_id': artifact.id, 'reference': artifact.storage_reference,
                        'message': error.message, 'expected': 'authorized relative path', 'actual': artifact.storage_reference,
                        'simulated': artifact.execution_mode == ExecutionMode.SIMULATED,
                    })
                    continue
                known.add(str(path))
                if path.is_symlink():
                    issues.append({
                        'type': 'unsafe_symlink', 'severity': 'high', 'storage_location_id': location.id,
                        'artifact_id': artifact.id, 'reference': artifact.storage_reference,
                        'message': 'A catalog entry points to a symbolic link.',
                        'expected': 'regular file', 'actual': 'symlink', 'simulated': True,
                    })
                    continue
                if not path.exists():
                    issues.append({
                        'type': 'missing_file', 'severity': 'high', 'storage_location_id': location.id,
                        'artifact_id': artifact.id, 'reference': artifact.storage_reference,
                        'message': 'The catalog entry has no physical file.',
                        'expected': 'present', 'actual': 'missing', 'simulated': artifact.execution_mode == ExecutionMode.SIMULATED,
                    })
                    if artifact.catalog_status != CatalogStatus.MISSING:
                        artifact.catalog_status = CatalogStatus.MISSING
                    continue
                if not path.is_file():
                    issues.append({
                        'type': 'invalid_file_type', 'severity': 'high', 'storage_location_id': location.id,
                        'artifact_id': artifact.id, 'reference': artifact.storage_reference,
                        'message': 'The catalog reference is not a regular file.',
                        'expected': 'regular file', 'actual': 'not a regular file', 'simulated': True,
                    })
                    continue
                try:
                    actual_size = path.stat().st_size
                    if actual_size != artifact.size_bytes:
                        issues.append({
                            'type': 'size_mismatch', 'severity': 'high', 'storage_location_id': location.id,
                            'artifact_id': artifact.id, 'reference': artifact.storage_reference,
                            'message': 'Physical file size differs from the catalog.',
                            'expected': str(artifact.size_bytes), 'actual': str(actual_size), 'simulated': True,
                        })
                    actual_sha = sha256_file(path)
                    if actual_sha != artifact.sha256:
                        issues.append({
                            'type': 'checksum_mismatch', 'severity': 'high', 'storage_location_id': location.id,
                            'artifact_id': artifact.id, 'reference': artifact.storage_reference,
                            'message': 'Physical file SHA-256 differs from the catalog.',
                            'expected': artifact.sha256, 'actual': actual_sha, 'simulated': True,
                        })
                except OSError:
                    issues.append({
                        'type': 'unreadable_file', 'severity': 'high', 'storage_location_id': location.id,
                        'artifact_id': artifact.id, 'reference': artifact.storage_reference,
                        'message': 'The physical file could not be read.',
                        'expected': 'readable', 'actual': 'unreadable', 'simulated': True,
                    })
                if artifact.storage_reference.endswith(('.part', '.incomplete')):
                    issues.append({
                        'type': 'incomplete_artifact', 'severity': 'high', 'storage_location_id': location.id,
                        'artifact_id': artifact.id, 'reference': artifact.storage_reference,
                        'message': 'The catalog entry references an incomplete artifact.',
                        'expected': 'complete file', 'actual': 'partial suffix', 'simulated': True,
                    })
                manifest = Path(str(path) + '.manifest.json')
                if manifest.exists():
                    try:
                        data = json.loads(manifest.read_text(encoding='utf-8'))
                        if not isinstance(data, dict) or not data:
                            raise ValueError
                    except (OSError, ValueError, TypeError):
                        issues.append({
                            'type': 'invalid_manifest', 'severity': 'medium', 'storage_location_id': location.id,
                            'artifact_id': artifact.id, 'reference': artifact.storage_reference,
                            'message': 'The manifest sidecar is not a valid non-empty JSON object.',
                            'expected': 'object', 'actual': 'invalid', 'simulated': True,
                        })
                if not artifact.manifest_valid:
                    issues.append({
                        'type': 'invalid_manifest', 'severity': 'medium', 'storage_location_id': location.id,
                        'artifact_id': artifact.id, 'reference': artifact.storage_reference,
                        'message': 'The catalog marks the manifest as invalid.',
                        'expected': 'valid', 'actual': 'invalid', 'simulated': True,
                    })
                if artifact.verification_status == VerificationStatus.VERIFIED and not _is_recoverable(artifact):
                    issues.append({
                        'type': 'inconsistent_status', 'severity': 'medium', 'storage_location_id': location.id,
                        'artifact_id': artifact.id, 'reference': artifact.storage_reference,
                        'message': 'The catalog reports contradictory encryption/authenticity/verification states.',
                        'expected': 'consistent', 'actual': 'contradictory', 'simulated': True,
                    })
            for copy in copies:
                try:
                    path = self._artifact_path(policy, location, copy.storage_reference)
                except APIError:
                    continue
                known.add(str(path))
                if not path.exists() or not path.is_file():
                    if copy.status == CopyStatus.VERIFIED:
                        issues.append({
                            'type': 'copy_missing', 'severity': 'high', 'storage_location_id': location.id,
                            'artifact_id': copy.artifact_id, 'reference': copy.storage_reference,
                            'message': 'A verified secondary copy is missing.',
                            'expected': 'present', 'actual': 'missing', 'simulated': copy.is_demo,
                        })
                    continue
                try:
                    if path.stat().st_size != copy.size_bytes or sha256_file(path) != copy.sha256:
                        issues.append({
                            'type': 'copy_mismatch', 'severity': 'high', 'storage_location_id': location.id,
                            'artifact_id': copy.artifact_id, 'reference': copy.storage_reference,
                            'message': 'A secondary copy differs in size or hash.',
                            'expected': copy.sha256, 'actual': sha256_file(path), 'simulated': copy.is_demo,
                        })
                except OSError:
                    issues.append({
                        'type': 'copy_unreadable', 'severity': 'high', 'storage_location_id': location.id,
                        'artifact_id': copy.artifact_id, 'reference': copy.storage_reference,
                        'message': 'A secondary copy could not be read.',
                        'expected': 'readable', 'actual': 'unreadable', 'simulated': copy.is_demo,
                    })
            if payload.include_orphans:
                try:
                    root = policy.resolve_location(location)
                    if root.is_dir() and not root.is_symlink():
                        scanned = 0
                        for child in root.rglob('*'):
                            if scanned >= scan_limit:
                                issues.append({
                                    'type': 'scan_limit_reached', 'severity': 'medium', 'storage_location_id': location.id,
                                    'artifact_id': None, 'reference': None,
                                    'message': 'The orphan scan reached max_files; results are partial.',
                                    'expected': 'complete scan', 'actual': str(scan_limit), 'simulated': True,
                                })
                                break
                            if child.is_symlink():
                                continue
                            if child.is_file() and not child.name.startswith('.'):
                                scanned += 1
                                if str(child) not in known:
                                    summary['orphan_files'] += 1
                                    issues.append({
                                        'type': 'orphan_file', 'severity': 'medium', 'storage_location_id': location.id,
                                        'artifact_id': None, 'reference': str(child.relative_to(root)),
                                        'message': 'A file exists outside the administrative catalog; it was not adopted.',
                                        'expected': 'cataloged', 'actual': 'orphan', 'simulated': True,
                                    })
                except OSError:
                    issues.append({
                        'type': 'scan_unavailable', 'severity': 'high', 'storage_location_id': location.id,
                        'artifact_id': None, 'reference': None,
                        'message': 'The authorized storage path could not be scanned.',
                        'expected': 'readable', 'actual': 'unavailable', 'simulated': True,
                    })
        for issue in issues:
            for key in ('storage_location_id', 'artifact_id'):
                if issue.get(key) is not None:
                    issue[key] = str(issue[key])
        by_type = {}
        for issue in issues:
            by_type[issue['type']] = by_type.get(issue['type'], 0) + 1
        summary['issues'] = len(issues)
        summary['by_type'] = by_type
        report_status = ReconciliationStatus.COMPLETED if not issues else ReconciliationStatus.PARTIAL
        report = StorageReconciliationReport(
            storage_location_id=payload.storage_location_id,
            status=report_status,
            summary=summary,
            issues=issues,
            is_demo=False,
        )
        self.session.add(report)
        self.session.flush()
        audit.record(
            self.session, principal, 'storage.reconciliation', 'storage_reconciliation_report', report.id,
            request_id=request_id,
            details={'issues': len(issues), 'locations': len(locations), 'read_only': True},
        )
        commit(self.session)
        self.session.refresh(report)
        return report


class ReplicationService:
    def __init__(self, session, settings):
        self.session = session
        self.settings = settings
        self.policy = StorageRootPolicy(settings)
        self.monitor = CapacityMonitor(session, settings)

    def _copy_reference(self, artifact):
        filename = Path(artifact.storage_reference).name
        if not filename or filename in {'.', '..'}:
            raise conflict('invalid_replication_source', 'The source reference has no safe filename')
        return f'replicas/{artifact.id}/{filename}'

    def _source_path(self, artifact):
        location = self.session.get(StorageLocation, artifact.storage_location_id)
        if location is None:
            raise not_found('source storage location')
        path = self.policy.resolve_location(location, artifact.storage_reference)
        if path.is_symlink() or not path.is_file():
            raise conflict('source_missing', 'The primary artifact file is missing or unsafe')
        if path.stat().st_size != artifact.size_bytes or sha256_file(path) != artifact.sha256:
            raise conflict('source_integrity_failed', 'The primary artifact does not match its catalog hash and size')
        return location, path

    def replicate(self, artifact_id, target_location_id, principal, request_id=None, simulate_failure=False, verify=True):
        artifact = self.session.get(BackupArtifact, artifact_id)
        if artifact is None:
            raise not_found('backup artifact')
        target = self.session.get(StorageLocation, target_location_id)
        if target is None:
            raise not_found('storage location')
        if target.id == artifact.storage_location_id:
            raise conflict('same_storage_location', 'A secondary copy must use a different storage location')
        source_location, source_path = self._source_path(artifact)
        capacity = self.monitor.evaluate(target, persist=False, record=False)
        if not capacity['writes_allowed']:
            raise APIError(409, 'storage_write_blocked', 'The target storage location does not allow writes', {'status': capacity['status'].value})
        reference = self._copy_reference(artifact)
        copy = self.session.scalar(
            select(BackupCopy).where(BackupCopy.artifact_id == artifact.id, BackupCopy.storage_location_id == target.id)
        )
        target_path = self.policy.resolve_location(target, reference)
        if copy is not None and copy.status == CopyStatus.VERIFIED:
            if target_path.is_file() and not target_path.is_symlink() and target_path.stat().st_size == artifact.size_bytes and sha256_file(target_path) == artifact.sha256:
                return copy, False
            copy.status = CopyStatus.MISSING
            copy.last_error = 'verified_target_missing_or_changed'
            commit(self.session)
            raise conflict('copy_integrity_failed', 'The existing verified copy no longer matches the catalog')
        if target_path.exists() and (copy is None or copy.status != CopyStatus.FAILED):
            raise conflict('target_exists', 'The replication target already exists and will not be overwritten')
        if copy is None:
            copy = BackupCopy(
                artifact_id=artifact.id,
                storage_location_id=target.id,
                size_bytes=artifact.size_bytes,
                sha256=artifact.sha256,
                storage_reference=reference,
                status=CopyStatus.PENDING,
                attempts=0,
                is_demo=artifact.is_demo,
            )
            self.session.add(copy)
            self.session.flush()
        copy.attempts += 1
        copy.status = CopyStatus.COPYING
        copy.last_error = None
        self.session.flush()
        temp = target_path.parent / f'.copy-{uuid.uuid4().hex}'
        try:
            target_path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
            if target_path.parent.is_symlink():
                raise OSError('target parent is a symlink')
            if simulate_failure:
                raise OSError('simulated_copy_failure')
            with source_path.open('rb') as source, temp.open('xb') as destination:
                while True:
                    block = source.read(64 * 1024)
                    if not block:
                        break
                    destination.write(block)
                destination.flush()
                os.fsync(destination.fileno())
            if temp.stat().st_size != artifact.size_bytes or sha256_file(temp) != artifact.sha256:
                raise OSError('copy_integrity_failed')
            os.link(temp, target_path)
            temp.unlink(missing_ok=True)
            directory_flags = os.O_RDONLY | getattr(os, 'O_DIRECTORY', 0) | getattr(os, 'O_NOFOLLOW', 0)
            fd = os.open(target_path.parent, directory_flags)
            try:
                os.fsync(fd)
            finally:
                os.close(fd)
            copy.status = CopyStatus.VERIFIED
            copy.verified_at = utcnow()
            copy.size_bytes = artifact.size_bytes
            copy.sha256 = artifact.sha256
            copy.last_error = None
            if verify and (target_path.stat().st_size != artifact.size_bytes or sha256_file(target_path) != artifact.sha256):
                copy.status = CopyStatus.FAILED
                copy.last_error = 'verification_failed'
            audit.record(
                self.session, principal, 'backup.replicate', 'backup_copy', copy.id,
                request_id=request_id,
                details={'artifact_id': str(artifact.id), 'source_location_id': str(source_location.id), 'target_location_id': str(target.id), 'status': copy.status.value},
            )
            commit(self.session)
            self.session.refresh(copy)
            if copy.status != CopyStatus.VERIFIED:
                raise conflict('copy_verification_failed', 'The secondary copy failed verification')
            return copy, True
        except (OSError, ValueError) as error:
            temp.unlink(missing_ok=True)
            copy.status = CopyStatus.FAILED
            copy.last_error = str(error)[:500]
            self.session.flush()
            audit.record(
                self.session, principal, 'backup.replicate', 'backup_copy', copy.id,
                request_id=request_id, outcome=audit.AuditOutcome.FAILURE,
                details={'artifact_id': str(artifact.id), 'target_location_id': str(target.id), 'error': copy.last_error},
            )
            commit(self.session)
            if isinstance(error, APIError):
                raise
            raise conflict('replication_failed', 'The secondary copy was not published') from error

    def verify(self, copy_id):
        copy = self.session.get(BackupCopy, copy_id)
        if copy is None:
            raise not_found('backup copy')
        location = self.session.get(StorageLocation, copy.storage_location_id)
        path = self.policy.resolve_location(location, copy.storage_reference)
        if not path.is_file() or path.is_symlink():
            copy.status = CopyStatus.MISSING
            copy.last_error = 'copy_missing'
            commit(self.session)
            return copy
        if path.stat().st_size != copy.size_bytes or sha256_file(path) != copy.sha256:
            copy.status = CopyStatus.FAILED
            copy.last_error = 'copy_mismatch'
        else:
            copy.status = CopyStatus.VERIFIED
            copy.verified_at = utcnow()
            copy.last_error = None
        commit(self.session)
        self.session.refresh(copy)
        return copy
