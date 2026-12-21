"""Idempotent, isolated demo dataset for local frontend development.

All values are fictional. No binary backups, credentials or NEUBOX data are
created; only metadata rows and deterministic hashes.
"""
import hashlib
import uuid
from datetime import timedelta

from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError

from backend.app.core.schedule_math import next_for_schedule
from backend.app.core.time import utcnow
from backend.app.models.entities import (
    Agent,
    Alert,
    AuditEvent,
    BackupArtifact,
    BackupJob,
    BackupPolicy,
    BackupSchedule,
    DemoSeed,
    HostingAccount,
    JobQueueItem,
    Notification,
    RestoreRequest,
    ScheduleOccurrence,
    StorageLocation,
    System,
)
from backend.app.models.enums import (
    AccountStatus,
    AgentStatus,
    AlertSeverity,
    AlertStatus,
    AuditOutcome,
    AuthenticityStatus,
    AutomationTaskType,
    ConnectionProtocol,
    Criticality,
    EncryptionStatus,
    ExecutionMode,
    Frequency,
    JobStatus,
    JobType,
    QueueJobStatus,
    RestoreStatus,
    RestoreVerification,
    ScheduleKind,
    ScheduleOccurrenceStatus,
    StorageStatus,
    StorageType,
    SystemStatus,
    SystemType,
    VerificationStatus,
)

SEED_KEY = 'demo-v1'
SEED_VERSION = '1'
NAMESPACE = uuid.uuid5(uuid.NAMESPACE_URL, 'backup-sentinel/phase3/demo-v1')


def demo_id(key):
    return uuid.uuid5(NAMESPACE, key)


def demo_sha(key):
    return hashlib.sha256(f'demo-artifact:{key}'.encode()).hexdigest()


def _counts(session):
    return {
        'hosting_accounts': session.scalar(select(func.count()).select_from(HostingAccount)) or 0,
        'systems': session.scalar(select(func.count()).select_from(System)) or 0,
        'agents': session.scalar(select(func.count()).select_from(Agent)) or 0,
        'policies': session.scalar(select(func.count()).select_from(BackupPolicy)) or 0,
        'jobs': session.scalar(select(func.count()).select_from(BackupJob)) or 0,
        'artifacts': session.scalar(select(func.count()).select_from(BackupArtifact)) or 0,
        'storage_locations': session.scalar(select(func.count()).select_from(StorageLocation)) or 0,
        'alerts': session.scalar(select(func.count()).select_from(Alert)) or 0,
        'restore_requests': session.scalar(select(func.count()).select_from(RestoreRequest)) or 0,
        'schedules': session.scalar(select(func.count()).select_from(BackupSchedule)) or 0,
        'schedule_occurrences': session.scalar(select(func.count()).select_from(ScheduleOccurrence)) or 0,
        'queue_jobs': session.scalar(select(func.count()).select_from(JobQueueItem)) or 0,
        'notifications': session.scalar(select(func.count()).select_from(Notification)) or 0,
        'audit_events': session.scalar(select(func.count()).select_from(AuditEvent)) or 0,
    }


def _seed_phase6(session, now):
    """Add Phase 6 demo metadata once, without touching existing schedules."""
    if session.scalar(select(func.count()).select_from(BackupSchedule)):
        return False
    systems = {
        key: session.get(System, demo_id(f'system:{key}'))
        for key in ('sede-demo', 'negocio-demo', 'helpdesk', 'demo-erp', 'demo-site')
    }
    if any(system is None for system in systems.values()):
        return False
    policies = {
        key: session.get(BackupPolicy, demo_id(f'policy:{key}'))
        for key in ('sede-demo', 'negocio-demo', 'helpdesk', 'demo-erp', 'demo-site')
    }
    jobs = {
        key: session.get(BackupJob, demo_id(f'job:{key}'))
        for key in ('sede-demo', 'negocio-demo', 'helpdesk')
    }
    schedules = {
        'sede-demo': BackupSchedule(
            id=demo_id('schedule:sede-demo'), system_id=systems['sede-demo'].id,
            policy_id=policies['sede-demo'].id if policies['sede-demo'] else None,
            name='Respaldo nocturno Sede Demo', kind=ScheduleKind.DAILY,
            timezone='Europe/Madrid', local_time='02:30', task_type=AutomationTaskType.BACKUP_FULL,
            priority=80, enabled=True, next_run_at=now + timedelta(hours=8),
            last_run_at=now - timedelta(hours=16), max_attempts=3, retry_backoff_seconds=60,
            catch_up_grace_minutes=45, is_demo=True, created_at=now - timedelta(days=120),
        ),
        'negocio-demo': BackupSchedule(
            id=demo_id('schedule:negocio-demo'), system_id=systems['negocio-demo'].id,
            policy_id=policies['negocio-demo'].id if policies['negocio-demo'] else None,
            name='Respaldo semanal Negocio Demo', kind=ScheduleKind.WEEKLY,
            timezone='UTC', local_time='03:00', weekday=0, task_type=AutomationTaskType.BACKUP_DATABASE,
            priority=60, enabled=True, next_run_at=now + timedelta(days=2),
            last_run_at=now - timedelta(days=5), max_attempts=2, retry_backoff_seconds=120,
            catch_up_grace_minutes=120, is_demo=True, created_at=now - timedelta(days=90),
        ),
        'helpdesk': BackupSchedule(
            id=demo_id('schedule:helpdesk'), system_id=systems['helpdesk'].id,
            policy_id=policies['helpdesk'].id if policies['helpdesk'] else None,
            name='Verificación HelpDesk', kind=ScheduleKind.INTERVAL,
            timezone='UTC', interval_minutes=360, task_type=AutomationTaskType.VERIFY_BACKUP,
            priority=40, enabled=True, next_run_at=now + timedelta(hours=2),
            last_run_at=now - timedelta(hours=4), max_attempts=3, retry_backoff_seconds=30,
            catch_up_grace_minutes=30, is_demo=True, created_at=now - timedelta(days=60),
        ),
        'demo-site': BackupSchedule(
            id=demo_id('schedule:demo-site'), system_id=systems['demo-site'].id,
            policy_id=policies['demo-site'].id if policies['demo-site'] else None,
            name='Cierre mensual manual Demo', kind=ScheduleKind.MANUAL,
            timezone='Europe/Madrid', task_type=AutomationTaskType.RETENTION_SIMULATION,
            priority=20, enabled=False, next_run_at=None, last_run_at=now - timedelta(days=30),
            max_attempts=1, retry_backoff_seconds=0, catch_up_grace_minutes=60,
            is_demo=True, created_at=now - timedelta(days=45),
        ),
    }
    for schedule in schedules.values():
        schedule.next_run_at = next_for_schedule(schedule, now) if schedule.enabled else None
    session.add_all(schedules.values())
    session.flush()
    occurrences = {
        'completed': ScheduleOccurrence(
            id=demo_id('occurrence:sede-demo:completed'), schedule_id=schedules['sede-demo'].id,
            scheduled_for=now - timedelta(hours=16), status=ScheduleOccurrenceStatus.COMPLETED,
            dedupe_key='demo:schedule:sede-demo:completed', attempt_count=1,
            result='simulated_schedule_backup_completed', queued_at=now - timedelta(hours=16),
            started_at=now - timedelta(hours=16), finished_at=now - timedelta(hours=16),
            is_demo=True, created_at=now - timedelta(hours=16),
        ),
        'failed': ScheduleOccurrence(
            id=demo_id('occurrence:negocio-demo:failed'), schedule_id=schedules['negocio-demo'].id,
            scheduled_for=now - timedelta(days=5), status=ScheduleOccurrenceStatus.FAILED,
            dedupe_key='demo:schedule:negocio-demo:failed', attempt_count=2,
            recovered=True, failure_code='signature_invalid',
            result='simulated_verification_failure', queued_at=now - timedelta(days=5),
            started_at=now - timedelta(days=5), finished_at=now - timedelta(days=5),
            is_demo=True, created_at=now - timedelta(days=5),
        ),
        'missed': ScheduleOccurrence(
            id=demo_id('occurrence:helpdesk:missed'), schedule_id=schedules['helpdesk'].id,
            scheduled_for=now - timedelta(hours=30), status=ScheduleOccurrenceStatus.MISSED,
            dedupe_key='demo:schedule:helpdesk:missed', attempt_count=0,
            result='missed_outside_catch_up_window', is_demo=True,
            created_at=now - timedelta(hours=30),
        ),
    }
    session.add_all(occurrences.values())
    session.flush()
    queue_jobs = [
        JobQueueItem(
            id=demo_id('queue:negocio-demo:cancelled'), occurrence_id=occurrences['failed'].id,
            system_id=systems['negocio-demo'].id, backup_job_id=jobs['negocio-demo'].id if jobs['negocio-demo'] else None,
            task_type=AutomationTaskType.BACKUP_DATABASE, status=QueueJobStatus.CANCELLED,
            priority=60, idempotency_key='demo:queue:negocio-demo:cancelled',
            available_at=now - timedelta(days=5), attempts=0, max_attempts=2,
            retry_base_seconds=120, retry_cap_seconds=3600, recovery_count=0,
            result='cancelled_by_demo_seed',
            payload={'execution_mode': 'SIMULATED'},
            is_simulated=True, real_operations_blocked=True,
            started_at=None, finished_at=now - timedelta(days=5),
            is_demo=True, created_at=now - timedelta(days=5),
        ),
    ]
    session.add_all(queue_jobs)
    return True


def seed_demo(session):
    existing = session.get(DemoSeed, SEED_KEY)
    if existing is not None:
        if _seed_phase6(session, utcnow()):
            session.commit()
        return {'seeded': False, 'dataset': SEED_KEY, 'version': existing.version, 'counts': _counts(session)}
    now = utcnow()
    try:
        accounts = {
            'sede-demo': HostingAccount(
                id=demo_id('account:sede-demo'), name='Sede Demo Hosting', provider='NEUBOX',
                host='hosting.sede-demo.example', connection_protocol=ConnectionProtocol.FTPS,
                credentials_reference='secret-ref://demo/sede-demo-ftps', status=AccountStatus.ACTIVE,
                last_checked_at=now - timedelta(hours=2), created_at=now - timedelta(days=180), is_demo=True,
            ),
            'negocio-demo': HostingAccount(
                id=demo_id('account:negocio-demo'), name='Negocio Demo Hosting', provider='NEUBOX',
                host='hosting.negocio-demo.example', connection_protocol=ConnectionProtocol.FTPS,
                credentials_reference='secret-ref://demo/negocio-demo-ftps', status=AccountStatus.ACTIVE,
                last_checked_at=now - timedelta(hours=6), created_at=now - timedelta(days=150), is_demo=True,
            ),
            'helpdesk': HostingAccount(
                id=demo_id('account:helpdesk'), name='HelpDesk Demo Hosting', provider='NEUBOX',
                host='hosting.helpdesk.example', connection_protocol=ConnectionProtocol.FTPS,
                credentials_reference='secret-ref://demo/helpdesk-ftps', status=AccountStatus.ACTIVE,
                last_checked_at=now - timedelta(days=2), created_at=now - timedelta(days=90), is_demo=True,
            ),
        }
        session.add_all(accounts.values())
        session.flush()
        systems = {
            'sede-demo': System(
                id=demo_id('system:sede-demo'), hosting_account_id=accounts['sede-demo'].id,
                name='Sede Demo', domain='sede-demo.example', system_type=SystemType.WEBSITE,
                description='Portal web ficticio del dataset de demostración.',
                authorized_directories=['public_html', 'private'], database_references=['sede_demo_wp'],
                criticality=Criticality.HIGH, status=SystemStatus.ACTIVE, is_demo=True,
                created_at=now - timedelta(days=170),
            ),
            'negocio-demo': System(
                id=demo_id('system:negocio-demo'), hosting_account_id=accounts['negocio-demo'].id,
                name='Negocio Demo', domain='erp.negocio-demo.example', system_type=SystemType.APPLICATION,
                description='ERP ficticio de demostración.',
                authorized_directories=['app', 'storage'], database_references=['negocio_demo_erp'],
                criticality=Criticality.CRITICAL, status=SystemStatus.ACTIVE, is_demo=True,
                created_at=now - timedelta(days=140),
            ),
            'helpdesk': System(
                id=demo_id('system:helpdesk'), hosting_account_id=accounts['helpdesk'].id,
                name='HelpDesk', domain='helpdesk.example', system_type=SystemType.APPLICATION,
                description='Sistema de tickets ficticio de demostración.',
                authorized_directories=['public_html', 'app'], database_references=['helpdesk'],
                criticality=Criticality.HIGH, status=SystemStatus.ACTIVE, is_demo=True,
                created_at=now - timedelta(days=80),
            ),
            'demo-erp': System(
                id=demo_id('system:demo-erp'), hosting_account_id=accounts['sede-demo'].id,
                name='Sistema empresarial Demo', domain='erp.demo.example', system_type=SystemType.APPLICATION,
                description='Sistema empresarial genérico para el frontend.',
                authorized_directories=['app'], database_references=['demo_erp'],
                criticality=Criticality.MEDIUM, status=SystemStatus.ACTIVE, is_demo=True,
                created_at=now - timedelta(days=40),
            ),
            'demo-site': System(
                id=demo_id('system:demo-site'), hosting_account_id=accounts['sede-demo'].id,
                name='Sitio web Demo', domain='sitio.demo.example', system_type=SystemType.WEBSITE,
                description='Sitio web ficticio sin respaldo reciente.',
                authorized_directories=['public_html'], database_references=[],
                criticality=Criticality.LOW, status=SystemStatus.ACTIVE, is_demo=True,
                created_at=now - timedelta(days=20),
            ),
        }
        session.add_all(systems.values())
        session.flush()
        agents = [
            Agent(id=demo_id('agent:sede-demo'), hosting_account_id=accounts['sede-demo'].id, name='agent-sede-demo-01', version='2.1.0', capability_profile={'backup': True, 'restore': True, 'ftps': True}, status=AgentStatus.ONLINE, last_communication_at=now - timedelta(minutes=20), public_key_ids=['demo-key-sede-demo-v1'], is_demo=True, created_at=now - timedelta(days=170)),
            Agent(id=demo_id('agent:negocio-demo'), hosting_account_id=accounts['negocio-demo'].id, name='agent-negocio-demo-01', version='2.1.0', capability_profile={'backup': True, 'database': True}, status=AgentStatus.ONLINE, last_communication_at=now - timedelta(hours=1), public_key_ids=['demo-key-negocio-demo-v1'], is_demo=True, created_at=now - timedelta(days=140)),
            Agent(id=demo_id('agent:helpdesk'), hosting_account_id=accounts['helpdesk'].id, name='agent-helpdesk-01', version='2.0.3', capability_profile={'backup': True, 'database': True}, status=AgentStatus.STALE, last_communication_at=now - timedelta(days=2), public_key_ids=['demo-key-helpdesk-v1'], is_demo=True, created_at=now - timedelta(days=80)),
        ]
        session.add_all(agents)
        storage = {
            'primary': StorageLocation(
                id=demo_id('storage:primary'), name='Almacenamiento local principal', storage_type=StorageType.LOCAL,
                location_reference='repository/primary', configured_capacity_bytes=8 * 1024**3,
                available_bytes=int(5.2 * 1024**3), capacity_verified=False, status=StorageStatus.ACTIVE,
                is_primary=True, last_checked_at=now - timedelta(hours=1), is_demo=True,
                created_at=now - timedelta(days=180),
            ),
            'secondary': StorageLocation(
                id=demo_id('storage:secondary'), name='Almacenamiento secundario desconectado', storage_type=StorageType.EXTERNAL,
                location_reference='repository/secondary', configured_capacity_bytes=4 * 1024**3,
                available_bytes=int(3.6 * 1024**3), capacity_verified=False, status=StorageStatus.ACTIVE,
                is_primary=False, last_checked_at=None, is_demo=True,
                created_at=now - timedelta(days=120),
            ),
        }
        session.add_all(storage.values())
        session.flush()
        policies = {}
        for key, system, frequency, job_type, budget, enabled in (
            ('sede-demo', systems['sede-demo'], Frequency.DAILY, JobType.FULL, 2 * 1024**3, True),
            ('negocio-demo', systems['negocio-demo'], Frequency.DAILY, JobType.FULL, 3 * 1024**3, True),
            ('helpdesk', systems['helpdesk'], Frequency.WEEKLY, JobType.FULL, 2 * 1024**3, True),
            ('demo-erp', systems['demo-erp'], Frequency.DAILY, JobType.DATABASE, 1 * 1024**3, True),
            ('demo-site', systems['demo-site'], Frequency.DAILY, JobType.FULL, 1 * 1024**3, False),
        ):
            policy = BackupPolicy(
                id=demo_id(f'policy:{key}'), system_id=system.id, name=f'Política {system.name}',
                frequency=frequency, backup_type=job_type, retention_days=30, retention_copies=10,
                max_jobs=4, storage_budget_bytes=budget,
                allowed_window={'start': '01:00', 'end': '05:00', 'timezone': 'UTC'},
                enabled=enabled, is_demo=True, created_at=now - timedelta(days=30),
            )
            policies[key] = policy
            session.add(policy)
        session.flush()
        artifacts = {
            'sede-demo': BackupArtifact(
                id=demo_id('artifact:sede-demo'), system_id=systems['sede-demo'].id,
                storage_location_id=storage['primary'].id, size_bytes=180 * 1024**2,
                sha256=demo_sha('sede-demo'), encryption_status=EncryptionStatus.ENCRYPTED,
                authenticity_status=AuthenticityStatus.VERIFIED, verification_status=VerificationStatus.VERIFIED,
                storage_reference=f"demo/sede-demo/{now.date().isoformat()}.age", manifest_version='1',
                key_id='demo-age-sede-demo-v1', execution_mode=ExecutionMode.SIMULATED,
                is_demo=True, created_at=now - timedelta(hours=6),
            ),
            'negocio-demo': BackupArtifact(
                id=demo_id('artifact:negocio-demo'), system_id=systems['negocio-demo'].id,
                storage_location_id=storage['primary'].id, size_bytes=420 * 1024**2,
                sha256=demo_sha('negocio-demo'), encryption_status=EncryptionStatus.ENCRYPTED,
                authenticity_status=AuthenticityStatus.VERIFIED, verification_status=VerificationStatus.VERIFIED,
                storage_reference=f"demo/negocio-demo/{(now - timedelta(days=3)).date().isoformat()}.age", manifest_version='1',
                key_id='demo-age-negocio-demo-v1', execution_mode=ExecutionMode.SIMULATED,
                is_demo=True, created_at=now - timedelta(days=3),
            ),
            'helpdesk': BackupArtifact(
                id=demo_id('artifact:helpdesk'), system_id=systems['helpdesk'].id,
                storage_location_id=storage['secondary'].id, size_bytes=90 * 1024**2,
                sha256=demo_sha('helpdesk'), encryption_status=EncryptionStatus.ENCRYPTED,
                authenticity_status=AuthenticityStatus.VERIFIED, verification_status=VerificationStatus.PENDING,
                storage_reference=f"demo/helpdesk/{now.date().isoformat()}.age", manifest_version='1',
                key_id='demo-age-helpdesk-v1', execution_mode=ExecutionMode.SIMULATED,
                is_demo=True, created_at=now - timedelta(hours=2),
            ),
            'demo-erp': BackupArtifact(
                id=demo_id('artifact:demo-erp'), system_id=systems['demo-erp'].id,
                storage_location_id=storage['primary'].id, size_bytes=64 * 1024**2,
                sha256=demo_sha('demo-erp'), encryption_status=EncryptionStatus.ENCRYPTED,
                authenticity_status=AuthenticityStatus.VERIFIED, verification_status=VerificationStatus.VERIFIED,
                storage_reference=f"demo/demo-erp/{(now - timedelta(hours=30)).date().isoformat()}.age", manifest_version='1',
                key_id='demo-age-demo-erp-v1', execution_mode=ExecutionMode.SIMULATED,
                is_demo=True, created_at=now - timedelta(hours=30),
            ),
        }
        session.add_all(artifacts.values())
        session.flush()
        jobs = {
            'sede-demo': BackupJob(
                id=demo_id('job:sede-demo'), system_id=systems['sede-demo'].id, policy_id=policies['sede-demo'].id,
                backup_artifact_id=artifacts['sede-demo'].id, job_type=JobType.FULL,
                requested_at=now - timedelta(hours=6, minutes=10), status=JobStatus.COMPLETED,
                priority=60, attempts=1, started_at=now - timedelta(hours=6, minutes=8),
                finished_at=now - timedelta(hours=6), result='simulated_success',
                execution_mode=ExecutionMode.SIMULATED, is_demo=True,
            ),
            'negocio-demo': BackupJob(
                id=demo_id('job:negocio-demo'), system_id=systems['negocio-demo'].id, policy_id=policies['negocio-demo'].id,
                backup_artifact_id=artifacts['negocio-demo'].id, job_type=JobType.FULL,
                requested_at=now - timedelta(days=3, minutes=10), status=JobStatus.COMPLETED,
                priority=80, attempts=1, started_at=now - timedelta(days=3, minutes=8),
                finished_at=now - timedelta(days=3), result='simulated_success',
                execution_mode=ExecutionMode.SIMULATED, is_demo=True,
            ),
            'helpdesk': BackupJob(
                id=demo_id('job:helpdesk'), system_id=systems['helpdesk'].id, policy_id=policies['helpdesk'].id,
                job_type=JobType.FULL, requested_at=now - timedelta(hours=2, minutes=20),
                status=JobStatus.FAILED, priority=50, attempts=2,
                started_at=now - timedelta(hours=2, minutes=18), finished_at=now - timedelta(hours=2),
                result='simulated_transfer_error', execution_mode=ExecutionMode.SIMULATED, is_demo=True,
            ),
            'demo-erp': BackupJob(
                id=demo_id('job:demo-erp'), system_id=systems['demo-erp'].id, policy_id=policies['demo-erp'].id,
                job_type=JobType.DATABASE, requested_at=now - timedelta(hours=31),
                status=JobStatus.BLOCKED, priority=40, attempts=1,
                started_at=now - timedelta(hours=30, minutes=58), result='simulated_incomplete_transfer',
                execution_mode=ExecutionMode.SIMULATED, is_demo=True,
            ),
            'demo-site': BackupJob(
                id=demo_id('job:demo-site'), system_id=systems['demo-site'].id, policy_id=policies['demo-site'].id,
                job_type=JobType.FULL, requested_at=now - timedelta(minutes=30),
                status=JobStatus.REQUESTED, priority=30, attempts=0,
                execution_mode=ExecutionMode.SIMULATED, is_demo=True,
            ),
        }
        session.add_all(jobs.values())
        alerts = [
            Alert(id=demo_id('alert:verification'), system_id=systems['helpdesk'].id, severity=AlertSeverity.HIGH, status=AlertStatus.OPEN, category='verification', title='Respaldo pendiente de verificación', message='El último artefacto simulado de HelpDesk aún no se ha verificado.', is_demo=True, created_at=now - timedelta(hours=2)),
            Alert(id=demo_id('alert:transfer'), system_id=systems['demo-erp'].id, severity=AlertSeverity.MEDIUM, status=AlertStatus.OPEN, category='transfer', title='Transferencia simulada incompleta', message='El trabajo simulado de Sistema empresarial Demo quedó bloqueado antes de verificar.', is_demo=True, created_at=now - timedelta(hours=30)),
            Alert(id=demo_id('alert:resolved'), system_id=systems['sede-demo'].id, severity=AlertSeverity.INFO, status=AlertStatus.RESOLVED, category='backup', title='Respaldo de demostración completado', message='El respaldo simulado de Sede Demo terminó correctamente.', resolved_at=now - timedelta(hours=5), is_demo=True, created_at=now - timedelta(hours=6)),
        ]
        session.add_all(alerts)
        restores = [
            RestoreRequest(id=demo_id('restore:sede-demo'), backup_artifact_id=artifacts['sede-demo'].id, authorized_destination='restore/demo-sede-demo', status=RestoreStatus.COMPLETED, requested_at=now - timedelta(days=1), verification_result=RestoreVerification.VERIFIED, recovery_report_reference='simulated-restore-reports/sede-demo.json', result='simulated_restore_success', completed_at=now - timedelta(days=1, minutes=-5), execution_mode=ExecutionMode.SIMULATED, is_demo=True),
            RestoreRequest(id=demo_id('restore:negocio-demo'), backup_artifact_id=artifacts['negocio-demo'].id, authorized_destination='restore/demo-negocio-demo', status=RestoreStatus.REQUESTED, requested_at=now - timedelta(minutes=45), verification_result=RestoreVerification.VERIFIED, execution_mode=ExecutionMode.SIMULATED, is_demo=True),
            RestoreRequest(id=demo_id('restore:helpdesk'), backup_artifact_id=artifacts['helpdesk'].id, authorized_destination='restore/demo-helpdesk', status=RestoreStatus.BLOCKED, requested_at=now - timedelta(hours=1), verification_result=RestoreVerification.BLOCKED, result='artifact_not_verified', execution_mode=ExecutionMode.SIMULATED, is_demo=True),
        ]
        session.add_all(restores)
        audits = [
            AuditEvent(id=demo_id('audit:seed'), occurred_at=now - timedelta(minutes=5), actor='demo-seed', action='demo.seed', entity_type='demo_dataset', entity_id=SEED_KEY, outcome=AuditOutcome.SUCCESS, details={'dataset': SEED_KEY, 'version': SEED_VERSION}, is_demo=True),
            AuditEvent(id=demo_id('audit:backup'), occurred_at=now - timedelta(hours=6), actor='local-development', action='job.simulate', entity_type='backup_job', entity_id=str(jobs['sede-demo'].id), outcome=AuditOutcome.SUCCESS, details={'scenario': 'success', 'mode': 'SIMULATED'}, is_demo=True),
            AuditEvent(id=demo_id('audit:alert'), occurred_at=now - timedelta(hours=2), actor='simulation', action='alert.create', entity_type='alert', entity_id=str(demo_id('alert:verification')), outcome=AuditOutcome.SUCCESS, details={'severity': 'HIGH'}, is_demo=True),
        ]
        session.add_all(audits)
        session.flush()
        _seed_phase6(session, now)
        seed = DemoSeed(key=SEED_KEY, version=SEED_VERSION, applied_at=now, details={'dataset': SEED_KEY, 'fictional': True})
        session.add(seed)
        session.flush()
        counts = _counts(session)
        session.commit()
        return {'seeded': True, 'dataset': SEED_KEY, 'version': SEED_VERSION, 'counts': counts}
    except IntegrityError as error:
        session.rollback()
        raise RuntimeError('demo dataset is incomplete or conflicts with existing rows; inspect the database instead of deleting evidence') from error
