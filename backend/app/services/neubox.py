"""Read-only NEUBOX pilot repository consumption and catalog integration."""
from __future__ import annotations

import uuid
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path

from nacl.signing import SigningKey
from sqlalchemy import func, select
from sqlalchemy.exc import SQLAlchemyError

from backend.app.core.errors import APIError, conflict
from backend.app.core.time import utcnow
from backend.app.models.entities import (
    AuditEvent,
    BackupArtifact,
    BackupJob,
    BackupSchedule,
    HostingAccount,
    RestoreRequest,
    StorageLocation,
    System,
)
from backend.app.models.enums import (
    AccountStatus,
    AuditOutcome,
    AuthenticityStatus,
    CatalogStatus,
    ConnectionProtocol,
    Criticality,
    EncryptionStatus,
    ExecutionMode,
    JobStatus,
    JobType,
    RecoveryStatus,
    RestoreStatus,
    RestoreVerification,
    StorageStatus,
    StorageType,
    SystemStatus,
    SystemType,
    VerificationStatus,
)
from backend.app.schemas.automation import ScheduleCreate, ScheduleRead
from backend.app.schemas.neubox import (
    NeuboxAccountRead,
    NeuboxArtifactRead,
    NeuboxBackupListRead,
    NeuboxEventRead,
    NeuboxGapRead,
    NeuboxOperationLimits,
    NeuboxOverviewRead,
    NeuboxPackageRead,
    NeuboxRestorePreparationRead,
    NeuboxScheduleCreate,
    NeuboxSyncIssueRead,
    NeuboxSyncRead,
    NeuboxVerifyRead,
)
from backend.app.services import audit
from backend.app.services.scheduler import SchedulerService
from sentinel_neubox.ack import read_ack
from sentinel_neubox.config import WorkerSettings, load_settings
from sentinel_neubox.errors import NeuboxError, WorkerError, error_summary
from sentinel_neubox.repository import read_journal_status
from sentinel_neubox.verify import PackageVerifier

PILOT_ACCOUNT_PREFIX = 'NEUBOX Piloto · '
PILOT_STORAGE_NAME = 'Repositorio NEUBOX piloto'
PILOT_STORAGE_ALIAS = 'neubox-pilot'
PILOT_STORAGE_REFERENCE = 'repository'
PILOT_JOB_NAMESPACE = uuid.UUID('f4c67d4c-2a95-5e97-b0d8-5a1b7f2e9d31')
PILOT_SYSTEM_NAMESPACE = uuid.UUID('a0b1c2d3-e4f5-4a6b-8c7d-9e0f1a2b3c4d')
PILOT_NOTES = [
    'Modo piloto NEUBOX: el repositorio se lee en modo solo lectura; no se descargan paquetes ni se eliminan objetos remotos.',
    'La verificación comprueba firma, manifiesto y cifrado sin descifrar el contenido.',
    'La preparación de restauración registra una solicitud bloqueada para procedimiento manual controlado; no ejecuta restauración ni base de datos.',
    'Las programaciones PILOT solo se ejecutan mediante un tick explícito de automatización.',
]
DATABASE_RESTORE_LIMITATION = 'database_restore_requires_controlled_manual_procedure'
FILES_RESTORE_LIMITATION = 'files_restore_requires_isolated_lab_workspace'
RESTORE_LIMITATIONS = [
    'No se ha descifrado ningún artefacto.',
    'No se ha ejecutado ninguna restauración ni base de datos.',
    'La solicitud queda bloqueada para un procedimiento manual controlado fuera de la plataforma.',
]


@dataclass(frozen=True)
class _NeuboxContext:
    worker: WorkerSettings
    root: Path
    journal: dict
    ack_public_key: bytes


def _limits():
    return NeuboxOperationLimits(
        remote_generation_enabled=False,
        remote_delete_enabled=False,
        remote_cron_enabled=False,
        restore_execution_enabled=False,
        decryption_enabled=False,
        database_execution_enabled=False,
        read_only_repository=True,
    )


def _parse_time(value):
    if not isinstance(value, str):
        return None
    try:
        return datetime.strptime(value, '%Y-%m-%dT%H:%M:%SZ').replace(tzinfo=UTC)
    except ValueError:
        return None


def _manifest_time(manifest, field):
    value = _parse_time(manifest.get(field))
    if value is None:
        raise WorkerError('manifest_invalid', f'The manifest {field} timestamp is invalid')
    return value


def _safe_error(error, root):
    if isinstance(error, APIError):
        return error.code, error.message[:500]
    if isinstance(error, NeuboxError):
        summary = error_summary(error)
        code = str(summary.get('code') or 'neubox_error')[:80]
        message = str(summary.get('message') or 'La operación NEUBOX ha fallado')[:500]
    else:
        code = 'neubox_operation_failed'
        message = 'La operación NEUBOX ha fallado de forma controlada'
    if isinstance(root, Path):
        message = message.replace(str(root), '[repositorio]')
    return code, message


def _system_type_for(backup_type):
    if backup_type is JobType.DATABASE:
        return SystemType.DATABASE
    if backup_type is JobType.FILES:
        return SystemType.APPLICATION
    return SystemType.MIXED


class NeuboxIntegrationService:
    def __init__(self, session, settings):
        self.session = session
        self.settings = settings

    def _configured(self):
        return bool(self.settings is not None and getattr(self.settings, 'neubox_worker_config', None))

    def _load_worker(self):
        if not self._configured():
            raise APIError(503, 'neubox_not_configured', 'La integración NEUBOX piloto no está configurada')
        try:
            return load_settings(Path(self.settings.neubox_worker_config))
        except (NeuboxError, OSError, ValueError, TypeError) as error:
            raise APIError(
                503,
                'neubox_config_unavailable',
                'La configuración NEUBOX no está disponible o no es válida',
            ) from error

    def _repository_root(self, worker):
        root = worker.repository.root
        override = getattr(self.settings, 'neubox_repository_root', None)
        if override:
            try:
                candidate = Path(override).expanduser()
                if candidate.is_symlink() or not candidate.is_dir():
                    raise OSError('unsafe repository override')
                if candidate.resolve() != root.resolve():
                    raise APIError(
                        409,
                        'neubox_repository_mismatch',
                        'El repositorio NEUBOX no coincide con la configuración del worker',
                    )
                root = candidate
            except APIError:
                raise
            except OSError as error:
                raise APIError(
                    409,
                    'neubox_repository_mismatch',
                    'El repositorio NEUBOX no coincide con la configuración del worker',
                ) from error
        elif root.is_symlink():
            raise APIError(409, 'neubox_repository_mismatch', 'El repositorio NEUBOX no es seguro')
        return root

    @staticmethod
    def _status_for(journal):
        if journal.get('volume_error'):
            return 'ERROR', 'neubox_repository_mismatch'
        if journal.get('journal_error'):
            return 'ERROR', 'neubox_journal_unavailable'
        if not journal.get('initialized'):
            return 'NOT_INITIALIZED', 'neubox_repository_not_initialized'
        if journal.get('gaps'):
            return 'DEGRADED', None
        return 'OK', None

    def _context(self, *, require_ready=True):
        worker = self._load_worker()
        root = self._repository_root(worker)
        journal = read_journal_status(root, worker.repository.volume_id)
        if require_ready:
            status, error_code = self._status_for(journal)
            if status == 'ERROR' and error_code == 'neubox_repository_mismatch':
                raise APIError(409, error_code, 'El repositorio NEUBOX no coincide con la configuración del worker')
            if status == 'ERROR':
                raise APIError(503, error_code, 'El journal NEUBOX no está disponible')
            if status == 'NOT_INITIALIZED':
                raise APIError(409, error_code, 'El repositorio NEUBOX no contiene un journal inicializado')
        try:
            ack_public_key = SigningKey(bytes(worker.ack_private_key)).verify_key.encode()
        except (TypeError, ValueError) as error:
            raise APIError(503, 'neubox_config_unavailable', 'La configuración NEUBOX no es válida') from error
        return _NeuboxContext(worker=worker, root=root, journal=journal, ack_public_key=ack_public_key)

    @staticmethod
    def _account_for_job(ctx, job):
        account = next((item for item in ctx.worker.accounts if item.id == job.get('account_id')), None)
        if account is None:
            raise WorkerError('account_not_configured', 'La cuenta NEUBOX del paquete no está configurada')
        identity = (job.get('site_id'), job.get('source_id'), job.get('agent_id'))
        if account.identity != identity:
            raise WorkerError('account_identity_mismatch', 'La identidad del journal no coincide con la cuenta configurada')
        return account

    @staticmethod
    def _find_job(ctx, backup_id):
        canonical = str(backup_id)
        for job in ctx.journal.get('jobs', []):
            if job.get('backup_id') == canonical:
                return job
        raise APIError(404, 'neubox_package_not_found', 'El paquete NEUBOX no existe en el journal')

    @staticmethod
    def _verify_job(ctx, job):
        if job.get('state') != 'VERIFIED':
            raise WorkerError('journal_not_verified', 'El journal del paquete no está verificado')
        account = NeuboxIntegrationService._account_for_job(ctx, job)
        backup_id = job.get('backup_id')
        try:
            uuid.UUID(str(backup_id))
        except (TypeError, ValueError) as error:
            raise WorkerError('journal_invalid', 'El identificador del paquete en el journal no es válido') from error
        try:
            verifier = PackageVerifier(trusted_keys=account.signing_keys)
            summary, manifest, manifest_bytes, signature_bytes = verifier._verify_package(
                ctx.root / 'packages' / backup_id,
                expected_job_id=backup_id,
                expected_type=job.get('backup_type'),
                expected_sequence=job.get('sequence_number'),
                expected_identity=account.identity,
                now=None,
            )
            ack = read_ack(ctx.root / 'acks', account.id, backup_id, ctx.ack_public_key)
        except NeuboxError:
            raise
        except Exception as error:
            raise WorkerError('package_verification_failed', 'El paquete NEUBOX no ha superado la verificación') from error
        if ack is None:
            raise WorkerError('ack_invalid', 'El acuse de recibo almacenado no existe o no es válido')
        if (
            ack.get('site_id') != account.site_id
            or ack.get('source_id') != account.source_id
            or ack.get('agent_id') != account.agent_id
            or ack.get('backup_id') != backup_id
            or ack.get('sequence_number') != manifest.get('sequence_number')
            or ack.get('manifest_sha256') != summary.get('manifest_sha256')
            or (job.get('verified_at') is not None and ack.get('verified_at') != job.get('verified_at'))
        ):
            raise WorkerError('ack_mismatch', 'El acuse de recibo no coincide con el paquete verificado')
        content_bytes = sum(int(item['ciphertext_size_bytes']) for item in summary.get('artifacts', []))
        if (
            summary.get('manifest_sha256') != job.get('manifest_sha256')
            or summary.get('signature_sha256') != job.get('signature_sha256')
            or summary.get('manifest_size') != job.get('manifest_size')
            or summary.get('signature_size') != job.get('signature_size')
            or content_bytes != job.get('content_bytes')
            or summary.get('manifest_size', 0) + summary.get('signature_size', 0) + content_bytes != job.get('package_bytes')
            or summary.get('sequence_number') != job.get('sequence_number')
            or manifest.get('backup_id') != backup_id
            or manifest.get('backup_type') != job.get('backup_type')
            or manifest.get('site_id') != account.site_id
            or manifest.get('source_id') != account.source_id
            or manifest.get('agent_id') != account.agent_id
        ):
            raise WorkerError('journal_mismatch', 'Los metadatos del journal no coinciden con el manifiesto verificado')
        journal_artifacts = {item.get('name'): item for item in job.get('artifacts', [])}
        summary_artifacts = {item.get('name'): item for item in summary.get('artifacts', [])}
        if set(journal_artifacts) != set(summary_artifacts) or not journal_artifacts:
            raise WorkerError('journal_mismatch', 'El conjunto de artefactos del journal no coincide con el manifiesto')
        for name, entry in summary_artifacts.items():
            row = journal_artifacts[name]
            if (
                row.get('ciphertext_size_bytes') != entry.get('ciphertext_size_bytes')
                or row.get('ciphertext_sha256') != entry.get('ciphertext_sha256')
                or row.get('plaintext_size_bytes') != entry.get('plaintext_size_bytes')
                or row.get('state') != 'VERIFIED'
            ):
                raise WorkerError('journal_mismatch', 'Los artefactos del journal no coinciden con el manifiesto')
        return {
            'backup_id': backup_id,
            'account': account,
            'account_id': account.id,
            'summary': summary,
            'manifest': manifest,
            'manifest_bytes': manifest_bytes,
            'signature_bytes': signature_bytes,
            'manifest_sha256': summary['manifest_sha256'],
            'signature_sha256': summary['signature_sha256'],
            'manifest_size': len(manifest_bytes),
            'signature_size': len(signature_bytes),
            'package_bytes': len(manifest_bytes) + len(signature_bytes) + content_bytes,
            'ack': ack,
            'receipt_id': ack['receipt_id'],
        }

    @staticmethod
    def _latest_restore(session, artifact_id):
        return session.scalar(
            select(RestoreRequest)
            .where(
                RestoreRequest.backup_artifact_id == artifact_id,
                RestoreRequest.execution_mode == ExecutionMode.PILOT,
            )
            .order_by(RestoreRequest.requested_at.desc(), RestoreRequest.id.desc())
            .limit(1)
        )

    @staticmethod
    def _package_from_job(job, *, artifact=None, restore=None, receipt_id=None):
        backup_type = JobType(job.get('backup_type'))
        artifacts = [
            NeuboxArtifactRead(
                name=str(item.get('name', '')),
                ciphertext_size_bytes=int(item.get('ciphertext_size_bytes', 0)),
                ciphertext_sha256=str(item.get('ciphertext_sha256', '')),
                plaintext_size_bytes=int(item.get('plaintext_size_bytes', 0)),
                received_bytes=int(item.get('received_bytes', 0)),
                state=str(item.get('state', '')),
            )
            for item in job.get('artifacts', [])
        ]
        registered = bool(
            artifact is not None
            and artifact.execution_mode is ExecutionMode.PILOT
            and not artifact.is_demo
        )
        ready = bool(
            registered
            and job.get('state') == 'VERIFIED'
            and artifact.encryption_status is EncryptionStatus.ENCRYPTED
            and artifact.authenticity_status is AuthenticityStatus.VERIFIED
            and artifact.verification_status is VerificationStatus.VERIFIED
            and artifact.catalog_status not in {CatalogStatus.INVALID, CatalogStatus.MISSING}
        )
        return NeuboxPackageRead(
            backup_id=str(job.get('backup_id', '')),
            account_id=str(job.get('account_id', '')),
            site_id=str(job.get('site_id', '')),
            source_id=str(job.get('source_id', '')),
            agent_id=str(job.get('agent_id', '')),
            sequence_number=int(job.get('sequence_number', 0)),
            backup_type=backup_type,
            state=str(job.get('state', '')),
            manifest_sha256=str(job.get('manifest_sha256', '')),
            signature_sha256=str(job.get('signature_sha256', '')),
            manifest_size_bytes=int(job.get('manifest_size', 0)),
            package_bytes=int(job.get('package_bytes', 0)),
            content_bytes=int(job.get('content_bytes', 0)),
            received_at=_parse_time(job.get('received_at')),
            verified_at=_parse_time(job.get('verified_at')),
            artifacts=artifacts,
            package_reference=job.get('package_reference'),
            ack_reference=job.get('ack_reference'),
            error_code=job.get('error_code'),
            receipt_id=receipt_id,
            registered=registered,
            artifact_id=artifact.id if registered else None,
            verification_status=artifact.verification_status if registered else None,
            catalog_status=artifact.catalog_status if registered else None,
            recovery_status=artifact.recovery_status if registered else None,
            job_status=None,
            execution_mode=artifact.execution_mode if registered else None,
            restore_request_id=restore.id if registered and restore is not None else None,
            restore_status=restore.status if registered and restore is not None else None,
            restore_failure_code=restore.failure_code if registered and restore is not None else None,
            ready_for_restore_preparation=ready,
        )

    def _events(self, limit=20):
        rows = self.session.scalars(
            select(AuditEvent)
            .where(AuditEvent.action.like('neubox.%'))
            .order_by(AuditEvent.occurred_at.desc(), AuditEvent.id.desc())
            .limit(max(1, min(limit, 100)))
        ).all()
        return [
            NeuboxEventRead(
                id=row.id,
                actor=row.actor,
                action=row.action,
                entity_type=row.entity_type,
                entity_id=row.entity_id,
                outcome=row.outcome,
                details=row.details if isinstance(row.details, dict) else {},
                created_at=row.occurred_at,
            )
            for row in rows
        ]

    def _pilot_schedules(self):
        return list(
            self.session.scalars(
                select(BackupSchedule)
                .where(BackupSchedule.execution_mode == ExecutionMode.PILOT)
                .order_by(BackupSchedule.created_at.desc(), BackupSchedule.id)
            ).all()
        )

    def events(self, limit=50):
        return self._events(limit)

    def list_packages(self):
        if not self._configured():
            return NeuboxBackupListRead(
                configured=False,
                status='NOT_CONFIGURED',
                execution_mode=ExecutionMode.PILOT,
                simulated=False,
                items=[],
                total=0,
                gaps=[],
                limits=_limits(),
                notes=PILOT_NOTES,
                error_code='neubox_not_configured',
            )
        try:
            ctx = self._context(require_ready=False)
        except APIError as error:
            return NeuboxBackupListRead(
                configured=True,
                status='ERROR',
                execution_mode=ExecutionMode.PILOT,
                simulated=False,
                items=[],
                total=0,
                gaps=[],
                limits=_limits(),
                notes=PILOT_NOTES,
                error_code=error.code,
            )
        status, error_code = self._status_for(ctx.journal)
        items = []
        if ctx.journal.get('initialized'):
            for job in ctx.journal.get('jobs', []):
                try:
                    artifact_uuid = uuid.UUID(str(job.get('backup_id')))
                except (TypeError, ValueError):
                    artifact_uuid = None
                artifact = self.session.get(BackupArtifact, artifact_uuid) if artifact_uuid is not None else None
                if artifact is not None and not (
                    artifact.execution_mode is ExecutionMode.PILOT and not artifact.is_demo
                ):
                    artifact = None
                restore = self._latest_restore(self.session, artifact.id) if artifact is not None else None
                try:
                    items.append(self._package_from_job(job, artifact=artifact, restore=restore))
                except (TypeError, ValueError):
                    continue
        return NeuboxBackupListRead(
            configured=True,
            status=status,
            execution_mode=ExecutionMode.PILOT,
            simulated=False,
            items=items,
            total=len(items),
            gaps=[NeuboxGapRead(**gap) for gap in ctx.journal.get('gaps', [])],
            limits=_limits(),
            notes=PILOT_NOTES,
            error_code=error_code,
        )

    def overview(self):
        events = self._events(20)
        schedules = self._pilot_schedules()
        base_counts = {
            'registered_artifact_count': int(
                self.session.scalar(
                    select(func.count())
                    .select_from(BackupArtifact)
                    .where(
                        BackupArtifact.execution_mode == ExecutionMode.PILOT,
                        BackupArtifact.is_demo.is_(False),
                    )
                )
                or 0
            ),
            'sandbox_artifact_bytes': int(
                self.session.scalar(
                    select(func.coalesce(func.sum(BackupArtifact.size_bytes), 0)).where(
                        BackupArtifact.execution_mode == ExecutionMode.PILOT,
                        BackupArtifact.is_demo.is_(False),
                    )
                )
                or 0
            ),
            'restore_request_count': int(
                self.session.scalar(
                    select(func.count())
                    .select_from(RestoreRequest)
                    .join(BackupArtifact, RestoreRequest.backup_artifact_id == BackupArtifact.id)
                    .where(
                        BackupArtifact.execution_mode == ExecutionMode.PILOT,
                        RestoreRequest.execution_mode == ExecutionMode.PILOT,
                    )
                )
                or 0
            ),
            'blocked_restore_request_count': int(
                self.session.scalar(
                    select(func.count())
                    .select_from(RestoreRequest)
                    .join(BackupArtifact, RestoreRequest.backup_artifact_id == BackupArtifact.id)
                    .where(
                        BackupArtifact.execution_mode == ExecutionMode.PILOT,
                        RestoreRequest.execution_mode == ExecutionMode.PILOT,
                        RestoreRequest.status == RestoreStatus.BLOCKED,
                    )
                )
                or 0
            ),
            'last_sync_at': self.session.scalar(
                select(func.max(AuditEvent.occurred_at)).where(AuditEvent.action == 'neubox.sync')
            ),
        }
        schedule_reads = [ScheduleRead.model_validate(schedule) for schedule in schedules]
        if not self._configured():
            return NeuboxOverviewRead(
                configured=False,
                status='NOT_CONFIGURED',
                execution_mode=ExecutionMode.PILOT,
                simulated=False,
                runtime_mode='NEUBOX_PILOT',
                repository_initialized=False,
                volume_bound=False,
                volume_id=None,
                journal_available=False,
                gaps=[],
                accounts=[],
                package_count=0,
                verified_package_count=0,
                pending_package_count=0,
                failed_package_count=0,
                registered_artifact_count=base_counts['registered_artifact_count'],
                repository_package_bytes=0,
                sandbox_artifact_bytes=base_counts['sandbox_artifact_bytes'],
                last_verified_at=None,
                last_sync_at=base_counts['last_sync_at'],
                restore_request_count=base_counts['restore_request_count'],
                blocked_restore_request_count=base_counts['blocked_restore_request_count'],
                schedules=schedule_reads,
                recent_events=events,
                limits=_limits(),
                notes=PILOT_NOTES,
                error_code='neubox_not_configured',
            )
        try:
            ctx = self._context(require_ready=False)
        except APIError as error:
            return NeuboxOverviewRead(
                configured=True,
                status='ERROR',
                execution_mode=ExecutionMode.PILOT,
                simulated=False,
                runtime_mode='NEUBOX_PILOT',
                repository_initialized=False,
                volume_bound=False,
                volume_id=None,
                journal_available=False,
                gaps=[],
                accounts=[],
                package_count=0,
                verified_package_count=0,
                pending_package_count=0,
                failed_package_count=0,
                registered_artifact_count=base_counts['registered_artifact_count'],
                repository_package_bytes=0,
                sandbox_artifact_bytes=base_counts['sandbox_artifact_bytes'],
                last_verified_at=None,
                last_sync_at=base_counts['last_sync_at'],
                restore_request_count=base_counts['restore_request_count'],
                blocked_restore_request_count=base_counts['blocked_restore_request_count'],
                schedules=schedule_reads,
                recent_events=events,
                limits=_limits(),
                notes=PILOT_NOTES,
                error_code=error.code,
            )
        status, error_code = self._status_for(ctx.journal)
        jobs = ctx.journal.get('jobs', [])
        verified_jobs = [job for job in jobs if job.get('state') == 'VERIFIED']
        verified_times = [_parse_time(job.get('verified_at')) for job in verified_jobs]
        last_verified_at = max((value for value in verified_times if value is not None), default=None)
        accounts = [
            NeuboxAccountRead(
                id=account.id,
                site_id=account.site_id,
                source_id=account.source_id,
                agent_id=account.agent_id,
                signing_key_ids=sorted(account.signing_keys),
            )
            for account in ctx.worker.accounts
        ]
        pending = sum(1 for job in jobs if job.get('state') == 'RECEIVING')
        failed = sum(1 for job in jobs if job.get('state') == 'FAILED')
        return NeuboxOverviewRead(
            configured=True,
            status=status,
            execution_mode=ExecutionMode.PILOT,
            simulated=False,
            runtime_mode='NEUBOX_PILOT',
            repository_initialized=bool(ctx.journal.get('initialized')),
            volume_bound=bool(ctx.journal.get('volume_bound')),
            volume_id=ctx.journal.get('volume_id') if ctx.journal.get('volume_bound') else None,
            journal_available=bool(ctx.journal.get('initialized') and not ctx.journal.get('journal_error')),
            gaps=[NeuboxGapRead(**gap) for gap in ctx.journal.get('gaps', [])],
            accounts=accounts,
            package_count=len(jobs),
            verified_package_count=len(verified_jobs),
            pending_package_count=pending,
            failed_package_count=failed,
            registered_artifact_count=base_counts['registered_artifact_count'],
            repository_package_bytes=int(ctx.journal.get('package_bytes') or 0),
            sandbox_artifact_bytes=base_counts['sandbox_artifact_bytes'],
            last_verified_at=last_verified_at,
            last_sync_at=base_counts['last_sync_at'],
            restore_request_count=base_counts['restore_request_count'],
            blocked_restore_request_count=base_counts['blocked_restore_request_count'],
            schedules=schedule_reads,
            recent_events=events,
            limits=_limits(),
            notes=PILOT_NOTES,
            error_code=error_code,
        )

    def _refresh_storage(self, location, journal, worker):
        self.session.flush()
        capacity = int(worker.repository.max_bytes)
        reserve = int(worker.repository.reserve_bytes)
        package_bytes = int(journal.get('package_bytes') or 0)
        artifact_bytes = int(
            self.session.scalar(
                select(func.coalesce(func.sum(BackupArtifact.size_bytes), 0)).where(
                    BackupArtifact.storage_location_id == location.id
                )
            )
            or 0
        )
        location.storage_type = StorageType.LOCAL
        location.root_alias = PILOT_STORAGE_ALIAS
        location.location_reference = PILOT_STORAGE_REFERENCE
        location.configured_capacity_bytes = capacity
        location.total_bytes = capacity
        location.used_bytes = min(package_bytes, capacity)
        location.available_bytes = max(capacity - package_bytes, 0)
        location.backup_bytes = artifact_bytes
        location.reserved_bytes = min(reserve, capacity)
        location.minimum_free_bytes = min(reserve, capacity)
        location.capacity_verified = True
        location.status = StorageStatus.AVAILABLE if package_bytes <= capacity else StorageStatus.FULL
        location.is_primary = False
        location.read_only = True
        location.operation_mode = ExecutionMode.PILOT
        location.last_checked_at = utcnow()
        location.last_capacity_at = utcnow()
        location.last_error = None
        location.is_demo = False

    def _account_records(self, account_settings, now, worker):
        name = f'{PILOT_ACCOUNT_PREFIX}{account_settings.id}'
        account = self.session.scalar(select(HostingAccount).where(HostingAccount.name == name))
        if account is None:
            account = HostingAccount(
                name=name,
                provider='NEUBOX',
                host='consumer.neubox-pilot.invalid',
                connection_protocol=ConnectionProtocol.FTPS,
                credentials_reference='secret-ref://neubox-pilot/metadata-only',
                status=AccountStatus.ACTIVE,
                last_checked_at=now,
                is_demo=False,
            )
            self.session.add(account)
            self.session.flush()
        elif account.provider != 'NEUBOX' or account.is_demo:
            raise WorkerError('artifact_registration_conflict', 'La cuenta piloto registrada entra en conflicto')
        else:
            account.status = AccountStatus.ACTIVE
            account.last_checked_at = now
        system_name = f'{account_settings.site_id} · {account_settings.source_id}'
        system = self.session.scalar(
            select(System).where(
                System.hosting_account_id == account.id,
                System.name == system_name,
            )
        )
        domain = (
            uuid.uuid5(
                PILOT_SYSTEM_NAMESPACE,
                f'{account_settings.id}:{account_settings.site_id}:{account_settings.source_id}',
            ).hex[:24]
            + '.neubox-pilot.invalid'
        )
        if system is None:
            system = System(
                hosting_account_id=account.id,
                name=system_name,
                domain=domain,
                system_type=SystemType.APPLICATION,
                description='Sistema piloto NEUBOX gestionado desde un repositorio verificado.',
                authorized_directories=[],
                database_references=[],
                criticality=Criticality.MEDIUM,
                status=SystemStatus.ACTIVE,
                is_demo=False,
            )
            self.session.add(system)
            self.session.flush()
        elif system.is_demo or system.domain != domain:
            raise WorkerError('artifact_registration_conflict', 'El sistema piloto registrado entra en conflicto')
        location = self.session.scalar(select(StorageLocation).where(StorageLocation.name == PILOT_STORAGE_NAME))
        if location is None:
            location = StorageLocation(
                name=PILOT_STORAGE_NAME,
                storage_type=StorageType.LOCAL,
                root_alias=PILOT_STORAGE_ALIAS,
                location_reference=PILOT_STORAGE_REFERENCE,
                configured_capacity_bytes=int(worker.repository.max_bytes),
                total_bytes=int(worker.repository.max_bytes),
                available_bytes=int(worker.repository.max_bytes),
                used_bytes=0,
                backup_bytes=0,
                reserved_bytes=0,
                minimum_free_bytes=0,
                warning_percent=75,
                critical_percent=90,
                block_percent=95,
                capacity_verified=False,
                status=StorageStatus.UNVERIFIED,
                is_primary=False,
                read_only=True,
                operation_mode=ExecutionMode.PILOT,
                is_demo=False,
            )
            self.session.add(location)
            self.session.flush()
        elif (
            location.is_demo
            or location.operation_mode is not ExecutionMode.PILOT
            or location.root_alias != PILOT_STORAGE_ALIAS
            or location.location_reference != PILOT_STORAGE_REFERENCE
        ):
            raise WorkerError('artifact_registration_conflict', 'El almacenamiento piloto registrado entra en conflicto')
        return account, system, location

    def _register_verified(self, ctx, job, verified, principal, request_id):
        manifest = verified['manifest']
        account_settings = verified['account']
        backup_id = verified['backup_id']
        now = utcnow()
        requested_at = _manifest_time(manifest, 'created_at_utc')
        finished_at = _manifest_time(manifest, 'completed_at_utc')
        try:
            artifact_uuid = uuid.UUID(backup_id)
        except ValueError as error:
            raise WorkerError('journal_invalid', 'El identificador del paquete no es un UUID válido') from error
        backup_type = JobType(manifest['backup_type'])
        account, system, location = self._account_records(account_settings, now, ctx.worker)
        system.system_type = _system_type_for(backup_type)
        system.description = 'Sistema piloto NEUBOX gestionado desde un repositorio verificado.'
        values = {
            'id': artifact_uuid,
            'system_id': system.id,
            'hosting_account_id': account.id,
            'storage_location_id': location.id,
            'backup_type': backup_type,
            'agent_identity': f"{manifest['source_id']}/{manifest['agent_id']}",
            'size_bytes': verified['manifest_size'],
            'sha256': verified['manifest_sha256'],
            'storage_reference': f'packages/{backup_id}/manifest.json',
            'manifest_version': str(manifest['schema_version']),
            'key_id': manifest['encryption']['encryption_key_id'],
            'execution_mode': ExecutionMode.PILOT,
            'is_demo': False,
        }
        artifact = self.session.get(BackupArtifact, artifact_uuid)
        artifact_created = False
        if artifact is None:
            artifact = BackupArtifact(
                **values,
                encryption_status=EncryptionStatus.ENCRYPTED,
                authenticity_status=AuthenticityStatus.VERIFIED,
                verification_status=VerificationStatus.VERIFIED,
                catalog_status=CatalogStatus.VERIFIED,
                recovery_status=RecoveryStatus.NOT_REQUESTED,
                manifest_valid=True,
                physical_expected=False,
                last_verified_at=finished_at,
            )
            self.session.add(artifact)
            self.session.flush()
            artifact_created = True
        else:
            core_fields = (
                'system_id',
                'hosting_account_id',
                'storage_location_id',
                'backup_type',
                'agent_identity',
                'size_bytes',
                'sha256',
                'storage_reference',
                'manifest_version',
                'key_id',
                'execution_mode',
                'is_demo',
            )
            if any(getattr(artifact, field) != values[field] for field in core_fields):
                raise WorkerError('artifact_registration_conflict', 'El artefacto registrado entra en conflicto con el paquete verificado')
            artifact.encryption_status = EncryptionStatus.ENCRYPTED
            artifact.authenticity_status = AuthenticityStatus.VERIFIED
            artifact.verification_status = VerificationStatus.VERIFIED
            artifact.catalog_status = CatalogStatus.VERIFIED
            artifact.manifest_valid = True
            artifact.last_verified_at = finished_at
            self.session.flush()
        job_id = uuid.uuid5(PILOT_JOB_NAMESPACE, backup_id)
        backup_job = self.session.get(BackupJob, job_id)
        job_created = False
        if backup_job is None:
            backup_job = BackupJob(
                id=job_id,
                system_id=system.id,
                policy_id=None,
                backup_artifact_id=artifact.id,
                job_type=backup_type,
                requested_at=requested_at,
                status=JobStatus.COMPLETED,
                priority=50,
                attempts=1,
                started_at=requested_at,
                finished_at=finished_at,
                result='neubox_pilot_package_verified',
                execution_mode=ExecutionMode.PILOT,
                is_demo=False,
            )
            self.session.add(backup_job)
            job_created = True
        elif (
            backup_job.system_id != system.id
            or backup_job.backup_artifact_id != artifact.id
            or backup_job.job_type is not backup_type
            or backup_job.execution_mode is not ExecutionMode.PILOT
            or backup_job.status is not JobStatus.COMPLETED
            or backup_job.is_demo
        ):
            raise WorkerError('artifact_registration_conflict', 'El trabajo registrado entra en conflicto con el paquete verificado')
        self._refresh_storage(location, ctx.journal, ctx.worker)
        self.session.flush()
        if artifact_created or job_created:
            audit.record(
                self.session,
                principal,
                'neubox.package_registered',
                'backup_artifact',
                artifact.id,
                request_id=(request_id or f'neubox:{backup_id}')[:64],
                details={
                    'backup_id': backup_id,
                    'backup_type': backup_type.value,
                    'agent_id': manifest['agent_id'],
                    'manifest_sha256': verified['manifest_sha256'],
                    'manifest_size_bytes': verified['manifest_size'],
                    'package_reference': f'packages/{backup_id}',
                    'receipt_id': verified['receipt_id'],
                    'signing_key_id': verified['summary']['signing_key_id'],
                    'encryption_key_id': verified['summary']['encryption_key_id'],
                    'execution_mode': ExecutionMode.PILOT.value,
                    'simulated': False,
                    'database_executed': False,
                    'decryption_executed': False,
                    'cleanup_authorized': False,
                    'registered': artifact_created,
                    'job_created': job_created,
                },
            )
        return artifact, artifact_created, job_created, backup_job

    def sync(self, principal, request_id=None):
        ctx = self._context(require_ready=True)
        now = utcnow()
        total_jobs = len(ctx.journal.get('jobs', []))
        packages = []
        issues = []
        registered = 0
        reused = 0
        failed = 0
        skipped = 0
        for job in ctx.journal.get('jobs', []):
            backup_id = str(job.get('backup_id', ''))
            if job.get('state') != 'VERIFIED':
                skipped += 1
                issues.append(NeuboxSyncIssueRead(backup_id=backup_id, error_code='journal_not_verified'))
                continue
            try:
                verified = self._verify_job(ctx, job)
                artifact, artifact_created, _job_created, _backup_job = self._register_verified(
                    ctx, job, verified, principal, request_id
                )
                self.session.commit()
                artifact = self.session.get(BackupArtifact, artifact.id)
                restore = self._latest_restore(self.session, artifact.id) if artifact is not None else None
                packages.append(
                    self._package_from_job(
                        job,
                        artifact=artifact,
                        restore=restore,
                        receipt_id=verified['receipt_id'],
                    )
                )
                if artifact_created:
                    registered += 1
                else:
                    reused += 1
            except (NeuboxError, APIError, OSError, ValueError, TypeError, KeyError, SQLAlchemyError) as error:
                self.session.rollback()
                code, _message = _safe_error(error, ctx.root)
                failed += 1
                issues.append(NeuboxSyncIssueRead(backup_id=backup_id, error_code=code))
                audit.record(
                    self.session,
                    principal,
                    'neubox.sync',
                    'neubox_repository',
                    ctx.worker.repository.volume_id,
                    request_id=request_id,
                    outcome=AuditOutcome.FAILURE,
                    details={
                        'backup_id': backup_id,
                        'execution_mode': ExecutionMode.PILOT.value,
                        'simulated': False,
                        'error_code': code,
                        'remote_operations_enabled': False,
                        'registered': False,
                        'reused': False,
                    },
                )
                self.session.commit()
        if total_jobs == 0 or failed == 0:
            status = 'OK'
        elif registered + reused > 0:
            status = 'PARTIAL'
        else:
            status = 'FAILED'
        audit.record(
            self.session,
            principal,
            'neubox.sync',
            'neubox_repository',
            ctx.worker.repository.volume_id,
            request_id=request_id,
            outcome=AuditOutcome.FAILURE if failed else AuditOutcome.SUCCESS,
            details={
                'execution_mode': ExecutionMode.PILOT.value,
                'simulated': False,
                'total_jobs': total_jobs,
                'registered_count': registered,
                'reused_count': reused,
                'failed_count': failed,
                'skipped_count': skipped,
                'registered_artifact_count': registered,
                'remote_operations_enabled': False,
                'database_executed': False,
                'decryption_executed': False,
            },
        )
        self.session.commit()
        return NeuboxSyncRead(
            status=status,
            execution_mode=ExecutionMode.PILOT,
            simulated=False,
            remote_operations_enabled=False,
            generated_at=now,
            total_jobs=total_jobs,
            registered_count=registered,
            reused_count=reused,
            failed_count=failed,
            skipped_count=skipped,
            packages=packages,
            issues=issues,
            gaps=[NeuboxGapRead(**gap) for gap in ctx.journal.get('gaps', [])],
            limits=_limits(),
        )

    def verify_backup(self, backup_id, principal, request_id=None):
        ctx = self._context(require_ready=True)
        backup_key = str(backup_id)
        job = self._find_job(ctx, backup_key)
        artifact_uuid = uuid.UUID(backup_key)
        artifact = self.session.get(BackupArtifact, artifact_uuid)
        artifact = artifact if artifact is not None and artifact.execution_mode is ExecutionMode.PILOT and not artifact.is_demo else None
        try:
            verified = self._verify_job(ctx, job)
        except (NeuboxError, APIError, OSError, ValueError, TypeError, KeyError) as error:
            code, _message = _safe_error(error, ctx.root)
            artifact_updated = False
            if artifact is not None:
                artifact.verification_status = VerificationStatus.FAILED
                artifact.authenticity_status = AuthenticityStatus.FAILED
                artifact.catalog_status = CatalogStatus.INVALID
                artifact.manifest_valid = False
                artifact_updated = True
            audit.record(
                self.session,
                principal,
                'neubox.verify',
                'backup_artifact',
                artifact.id if artifact is not None else backup_key,
                request_id=request_id,
                outcome=AuditOutcome.FAILURE,
                details={
                    'backup_id': backup_key,
                    'execution_mode': ExecutionMode.PILOT.value,
                    'simulated': False,
                    'error_code': code,
                    'decryption_executed': False,
                    'database_executed': False,
                    'restore_executed': False,
                },
            )
            self.session.commit()
            return NeuboxVerifyRead(
                backup_id=backup_key,
                status='FAILED',
                verified=False,
                execution_mode=ExecutionMode.PILOT,
                simulated=False,
                error_code=code,
                artifact_id=artifact.id if artifact is not None else None,
                artifact_updated=artifact_updated,
            )
        verified_at = utcnow()
        artifact_updated = False
        if artifact is not None:
            artifact.encryption_status = EncryptionStatus.ENCRYPTED
            artifact.authenticity_status = AuthenticityStatus.VERIFIED
            artifact.verification_status = VerificationStatus.VERIFIED
            artifact.catalog_status = CatalogStatus.VERIFIED
            artifact.manifest_valid = True
            artifact.last_verified_at = verified_at
            artifact_updated = True
        audit.record(
            self.session,
            principal,
            'neubox.verify',
            'backup_artifact',
            artifact.id if artifact is not None else backup_key,
            request_id=request_id,
            outcome=AuditOutcome.SUCCESS,
            details={
                'backup_id': backup_key,
                'execution_mode': ExecutionMode.PILOT.value,
                'simulated': False,
                'manifest_sha256': verified['manifest_sha256'],
                'signature_sha256': verified['signature_sha256'],
                'receipt_id': verified['receipt_id'],
                'decryption_executed': False,
                'database_executed': False,
                'restore_executed': False,
            },
        )
        self.session.commit()
        artifacts = [
            NeuboxArtifactRead(
                name=str(item['name']),
                ciphertext_size_bytes=int(item['ciphertext_size_bytes']),
                ciphertext_sha256=str(item['ciphertext_sha256']),
                plaintext_size_bytes=int(item['plaintext_size_bytes']),
                received_bytes=int(item['ciphertext_size_bytes']),
                state='VERIFIED',
            )
            for item in verified['summary']['artifacts']
        ]
        return NeuboxVerifyRead(
            backup_id=backup_key,
            status='VERIFIED',
            verified=True,
            execution_mode=ExecutionMode.PILOT,
            simulated=False,
            artifact_id=artifact.id if artifact is not None else None,
            artifact_updated=artifact_updated,
            receipt_id=verified['receipt_id'],
            manifest_sha256=verified['manifest_sha256'],
            signature_sha256=verified['signature_sha256'],
            manifest_size_bytes=verified['manifest_size'],
            package_bytes=verified['package_bytes'],
            artifacts=artifacts,
            verified_at=verified_at,
        )

    def verify_all(self, principal, request_id=None):
        ctx = self._context(require_ready=True)
        verified_count = 0
        failed_count = 0
        issues = []
        for job in ctx.journal.get('jobs', []):
            if job.get('state') != 'VERIFIED':
                continue
            backup_id = str(job.get('backup_id', ''))
            result = self.verify_backup(backup_id, principal, request_id)
            if result.verified:
                verified_count += 1
            else:
                failed_count += 1
                issues.append({'backup_id': backup_id, 'error_code': result.error_code})
        return {
            'status': 'OK' if failed_count == 0 else 'PARTIAL',
            'verified_count': verified_count,
            'failed_count': failed_count,
            'issues': issues,
        }

    def prepare_restore(self, backup_id, principal, request_id=None):
        ctx = self._context(require_ready=True)
        backup_key = str(backup_id)
        job = self._find_job(ctx, backup_key)
        artifact_uuid = uuid.UUID(backup_key)
        artifact = self.session.get(BackupArtifact, artifact_uuid)
        if artifact is None or artifact.execution_mode is not ExecutionMode.PILOT or artifact.is_demo:
            raise conflict(
                'neubox_artifact_not_registered',
                'El paquete debe sincronizarse en el catálogo antes de preparar una restauración',
            )
        if (
            artifact.encryption_status is not EncryptionStatus.ENCRYPTED
            or artifact.authenticity_status is not AuthenticityStatus.VERIFIED
            or artifact.verification_status is not VerificationStatus.VERIFIED
            or artifact.catalog_status in {CatalogStatus.INVALID, CatalogStatus.MISSING}
        ):
            raise conflict(
                'neubox_artifact_not_verified',
                'El artefacto piloto no está verificado para preparar una restauración',
            )
        try:
            self._verify_job(ctx, job)
        except Exception as error:
            code, _message = _safe_error(error, ctx.root)
            audit.record(
                self.session,
                principal,
                'neubox.restore.prepare',
                'backup_artifact',
                artifact.id,
                request_id=request_id,
                outcome=AuditOutcome.FAILURE,
                details={
                    'backup_id': backup_key,
                    'execution_mode': ExecutionMode.PILOT.value,
                    'error_code': code,
                    'restore_executed': False,
                    'database_executed': False,
                    'decryption_executed': False,
                },
            )
            self.session.commit()
            raise APIError(
                409,
                'neubox_package_verification_failed',
                'El paquete NEUBOX no ha superado la verificación de solo lectura',
                {'reason': code},
            ) from error
        existing = self._latest_restore(self.session, artifact.id)
        if existing is not None:
            artifact.recovery_status = RecoveryStatus.BLOCKED
            self.session.commit()
            self.session.refresh(existing)
            return self._restore_preparation_read(artifact, existing, created=False, reused=True)
        failure_code = (
            DATABASE_RESTORE_LIMITATION
            if artifact.backup_type is JobType.DATABASE
            else FILES_RESTORE_LIMITATION
        )
        result = (
            'Preparación de restauración NEUBOX PILOT: el artefacto de base de datos requiere un procedimiento manual controlado fuera de la plataforma; no se ha descifrado ni ejecutado ninguna base de datos.'
            if artifact.backup_type is JobType.DATABASE
            else 'Preparación de restauración NEUBOX PILOT: los archivos requieren un espacio de laboratorio aislado; no se ha descifrado ni extraído ningún archivo.'
        )
        request = RestoreRequest(
            backup_artifact_id=artifact.id,
            authorized_destination=f'restore/neubox-pilot/{backup_key}',
            status=RestoreStatus.BLOCKED,
            verification_result=RestoreVerification.BLOCKED,
            result=result,
            failure_code=failure_code,
            files_restored=0,
            bytes_restored=0,
            provenance=ExecutionMode.PILOT.value,
            execution_mode=ExecutionMode.PILOT,
            is_demo=False,
        )
        self.session.add(request)
        self.session.flush()
        artifact.recovery_status = RecoveryStatus.BLOCKED
        audit.record(
            self.session,
            principal,
            'neubox.restore.prepare',
            'restore_request',
            request.id,
            request_id=request_id,
            details={
                'backup_id': backup_key,
                'artifact_id': str(artifact.id),
                'backup_type': artifact.backup_type.value,
                'status': request.status.value,
                'verification_result': request.verification_result.value,
                'failure_code': failure_code,
                'execution_mode': ExecutionMode.PILOT.value,
                'provenance': request.provenance,
                'restore_executed': False,
                'database_executed': False,
                'decryption_executed': False,
            },
        )
        self.session.commit()
        self.session.refresh(request)
        self.session.refresh(artifact)
        return self._restore_preparation_read(artifact, request, created=True, reused=False)

    @staticmethod
    def _restore_preparation_read(artifact, request, *, created, reused):
        return NeuboxRestorePreparationRead(
            backup_id=str(artifact.id),
            restore_request_id=request.id,
            artifact_id=artifact.id,
            backup_type=artifact.backup_type,
            status=request.status,
            verification_result=request.verification_result,
            execution_mode=request.execution_mode,
            provenance=request.provenance,
            failure_code=request.failure_code,
            result=request.result,
            authorized_destination=request.authorized_destination,
            created=created,
            reused=reused,
            restore_execution_enabled=False,
            database_execution_enabled=False,
            decryption_enabled=False,
            limitations=RESTORE_LIMITATIONS,
        )

    def _pilot_system(self, system_id=None):
        if system_id is not None:
            system = self.session.get(System, system_id)
            if system is None:
                raise APIError(404, 'not_found', 'system not found')
            account = self.session.get(HostingAccount, system.hosting_account_id)
            if (
                account is None
                or account.provider != 'NEUBOX'
                or not account.name.startswith(PILOT_ACCOUNT_PREFIX)
                or system.is_demo
            ):
                raise conflict('neubox_system_required', 'La programación debe apuntar a un sistema piloto NEUBOX')
            return system
        systems = list(
            self.session.scalars(
                select(System)
                .join(HostingAccount, System.hosting_account_id == HostingAccount.id)
                .where(
                    HostingAccount.provider == 'NEUBOX',
                    HostingAccount.name.like(f'{PILOT_ACCOUNT_PREFIX}%'),
                    System.is_demo.is_(False),
                )
                .order_by(System.created_at.asc(), System.id)
            ).all()
        )
        if not systems:
            raise conflict(
                'neubox_artifact_not_registered',
                'Sincroniza al menos un paquete NEUBOX antes de programar una ventana local',
            )
        if len(systems) > 1:
            raise conflict(
                'neubox_system_required',
                'Hay varios sistemas piloto NEUBOX; indica system_id para programar la ventana',
            )
        return systems[0]

    def create_schedule(self, payload: NeuboxScheduleCreate, principal, request_id=None):
        system = self._pilot_system(payload.system_id)
        schedule_payload = ScheduleCreate.model_validate(
            {
                **payload.model_dump(exclude={'system_id'}),
                'system_id': system.id,
            }
        )
        schedule = SchedulerService(self.session, self.settings).create(
            schedule_payload,
            principal,
            request_id,
            execution_mode=ExecutionMode.PILOT,
            pilot_authorized=True,
        )
        audit.record(
            self.session,
            principal,
            'neubox.schedule.created',
            'backup_schedule',
            schedule.id,
            request_id=request_id,
            details={
                'schedule_id': str(schedule.id),
                'system_id': str(schedule.system_id),
                'task_type': schedule.task_type.value,
                'execution_mode': schedule.execution_mode.value,
                'enabled': schedule.enabled,
                'remote_cron_enabled': False,
                'simulated': False,
            },
        )
        self.session.commit()
        self.session.refresh(schedule)
        return schedule
