"""Persistent local scheduler. It never executes work in the background."""
from datetime import timedelta

from sqlalchemy import func, select

from backend.app.core.errors import conflict, not_found
from backend.app.core.schedule_math import next_for_schedule, preview
from backend.app.core.time import as_utc, utcnow
from backend.app.models.entities import (
    BackupJob,
    BackupPolicy,
    BackupSchedule,
    ScheduleOccurrence,
    System,
)
from backend.app.models.enums import (
    AutomationTaskType,
    ExecutionMode,
    JobStatus,
    JobType,
    ScheduleKind,
    ScheduleOccurrenceStatus,
    SystemStatus,
)
from backend.app.repositories.admin import ScheduleRepository
from backend.app.schemas.automation import (
    SchedulePreviewResponse,
    validate_schedule_definition,
)
from backend.app.security.auth import Principal
from backend.app.services import audit
from backend.app.services.common import commit, page
from backend.app.services.queue import JobQueueService
from backend.app.services.simulation import transition_job

LOCAL_LAB_TASKS = frozenset({AutomationTaskType.BACKUP_FILES, AutomationTaskType.BACKUP_DATABASE})
LOCAL_LAB_JOB_TYPES = {
    AutomationTaskType.BACKUP_FILES: JobType.FILES,
    AutomationTaskType.BACKUP_DATABASE: JobType.DATABASE,
}
PILOT_TASKS = frozenset({AutomationTaskType.DOWNLOAD_BACKUP, AutomationTaskType.VERIFY_BACKUP})
SCHEDULER_PRINCIPAL = Principal('automation-scheduler')

SCHEDULER_NOTES = [
    'Schedules are evaluated only when an explicit tick endpoint is called.',
    'No cron, daemon, external scheduler or real operation is started in this phase.',
    'UTC is stored for every instant; the IANA timezone is retained for display and calculation.',
]


class SchedulerService:
    def __init__(self, session, settings):
        self.session = session
        self.settings = settings
        self.repository = ScheduleRepository(session)

    def list(self, params, system_id=None, enabled=None, kind=None):
        items, total = self.repository.list(params, system_id, enabled, kind)
        return page(items, total, params)

    def get(self, schedule_id):
        schedule = self.repository.get(schedule_id)
        if schedule is None:
            raise not_found('backup schedule')
        return schedule

    def _target(self, system_id, policy_id):
        system = self.session.get(System, system_id)
        if system is None:
            raise not_found('system')
        if system.status != SystemStatus.ACTIVE:
            raise conflict('system_not_active', 'The system must be active to schedule automation')
        if policy_id is not None:
            policy = self.session.get(BackupPolicy, policy_id)
            if policy is None:
                raise not_found('backup policy')
            if policy.system_id != system_id:
                raise conflict('policy_system_mismatch', 'The policy does not belong to the selected system')
            if not policy.enabled:
                raise conflict('policy_disabled', 'The policy is disabled')

    def create(
        self,
        payload,
        principal,
        request_id=None,
        *,
        execution_mode=ExecutionMode.SIMULATED,
        local_lab_authorized=False,
        pilot_authorized=False,
        now=None,
    ):
        if execution_mode is ExecutionMode.REAL:
            raise conflict('real_operations_disabled', 'REAL schedules are not available')
        if execution_mode not in {ExecutionMode.SIMULATED, ExecutionMode.LOCAL_LAB, ExecutionMode.PILOT}:
            raise conflict('invalid_execution_mode', 'The schedule execution mode is not supported')
        if execution_mode is ExecutionMode.LOCAL_LAB:
            if not local_lab_authorized:
                raise conflict('local_lab_authorization_required', 'LOCAL_LAB schedules require explicit backend authorization')
            if payload.task_type not in LOCAL_LAB_TASKS:
                raise conflict('local_lab_task_unsupported', 'LOCAL_LAB only supports files and database backups')
        if execution_mode is ExecutionMode.PILOT:
            if not pilot_authorized:
                raise conflict('pilot_authorization_required', 'PILOT schedules require explicit backend authorization')
            if payload.task_type not in PILOT_TASKS:
                raise conflict('pilot_task_unsupported', 'PILOT only supports local synchronization and verification tasks')
        self._target(payload.system_id, payload.policy_id)
        duplicate = self.session.scalar(
            select(BackupSchedule.id).where(
                BackupSchedule.system_id == payload.system_id,
                BackupSchedule.name == payload.name,
            )
        )
        if duplicate is not None:
            raise conflict('duplicate_schedule_name', 'A schedule with that name already exists for the system')
        now = as_utc(now) or utcnow()
        schedule = BackupSchedule(
            system_id=payload.system_id,
            policy_id=payload.policy_id,
            name=payload.name,
            kind=payload.kind,
            timezone=payload.timezone,
            local_time=payload.local_time,
            weekday=payload.weekday,
            day_of_month=payload.day_of_month,
            interval_minutes=payload.interval_minutes,
            task_type=payload.task_type,
            execution_mode=execution_mode,
            priority=payload.priority,
            enabled=payload.enabled,
            max_attempts=payload.max_attempts,
            retry_backoff_seconds=payload.retry_backoff_seconds,
            catch_up_grace_minutes=payload.catch_up_grace_minutes,
            is_demo=False,
        )
        schedule.next_run_at = next_for_schedule(schedule, now) if schedule.enabled else None
        self.session.add(schedule)
        self.session.flush()
        audit.record(
            self.session, principal, 'schedule.create', 'backup_schedule', schedule.id,
            request_id=request_id,
            details={
                'system_id': str(schedule.system_id),
                'kind': schedule.kind.value,
                'timezone': schedule.timezone,
                'task_type': schedule.task_type.value,
                'execution_mode': schedule.execution_mode.value,
                'next_run_at': schedule.next_run_at.isoformat() if schedule.next_run_at else None,
            },
        )
        commit(self.session)
        self.session.refresh(schedule)
        return schedule

    def update(self, schedule_id, payload, principal, request_id=None):
        schedule = self.get(schedule_id)
        changes = payload.model_dump(exclude_unset=True)
        if (
            schedule.execution_mode is ExecutionMode.LOCAL_LAB
            and changes.get('task_type', schedule.task_type) not in LOCAL_LAB_TASKS
        ):
            raise conflict('local_lab_task_unsupported', 'LOCAL_LAB only supports files and database backups')
        if (
            schedule.execution_mode is ExecutionMode.PILOT
            and changes.get('task_type', schedule.task_type) not in PILOT_TASKS
        ):
            raise conflict('pilot_task_unsupported', 'PILOT only supports local synchronization and verification tasks')
        candidate = {
            'kind': changes.get('kind', schedule.kind),
            'timezone': changes.get('timezone', schedule.timezone),
            'local_time': changes.get('local_time', schedule.local_time),
            'weekday': changes.get('weekday', schedule.weekday),
            'day_of_month': changes.get('day_of_month', schedule.day_of_month),
            'interval_minutes': changes.get('interval_minutes', schedule.interval_minutes),
        }
        if 'kind' in changes and changes['kind'] is ScheduleKind.INTERVAL and 'interval_minutes' not in changes:
            candidate['interval_minutes'] = schedule.interval_minutes
        try:
            validate_schedule_definition(**candidate)
        except ValueError as error:
            raise conflict('invalid_schedule', str(error)) from error
        if 'name' in changes:
            duplicate = self.session.scalar(
                select(BackupSchedule.id).where(
                    BackupSchedule.system_id == schedule.system_id,
                    BackupSchedule.name == changes['name'],
                    BackupSchedule.id != schedule.id,
                )
            )
            if duplicate is not None:
                raise conflict('duplicate_schedule_name', 'A schedule with that name already exists for the system')
        if 'policy_id' in changes:
            self._target(schedule.system_id, changes['policy_id'])
        for field, value in changes.items():
            setattr(schedule, field, value)
        if schedule.enabled:
            reference = utcnow()
            schedule.next_run_at = next_for_schedule(schedule, reference)
        else:
            schedule.next_run_at = None
        audit.record(
            self.session, principal, 'schedule.update', 'backup_schedule', schedule.id,
            request_id=request_id,
            details={'fields': sorted(changes), 'enabled': schedule.enabled, 'timezone': schedule.timezone},
        )
        commit(self.session)
        self.session.refresh(schedule)
        return schedule

    def upcoming(self, limit=10):
        statement = (
            select(BackupSchedule)
            .where(
                BackupSchedule.enabled.is_(True),
                BackupSchedule.next_run_at.is_not(None),
                BackupSchedule.kind != ScheduleKind.MANUAL,
            )
            .order_by(BackupSchedule.next_run_at.asc(), BackupSchedule.id)
            .limit(max(1, min(limit, 50)))
        )
        return list(self.session.scalars(statement).all())

    def preview(self, payload, now=None):
        now = as_utc(now) or utcnow()
        runs = preview(payload, now, payload.count)
        return SchedulePreviewResponse(
            timezone=payload.timezone,
            generated_at=now,
            runs=runs,
            simulated=True,
            notes=SCHEDULER_NOTES,
        )

    def due_count(self, now=None):
        now = as_utc(now) or utcnow()
        return self.session.scalar(
            select(func.count()).select_from(BackupSchedule).where(
                BackupSchedule.enabled.is_(True),
                BackupSchedule.next_run_at.is_not(None),
                BackupSchedule.next_run_at <= now,
            )
        ) or 0

    def _local_lab_job(self, schedule, occurrence):
        if schedule.task_type not in LOCAL_LAB_TASKS:
            raise conflict('local_lab_task_unsupported', 'LOCAL_LAB only supports files and database backups')
        job = BackupJob(
            system_id=schedule.system_id,
            policy_id=schedule.policy_id,
            job_type=LOCAL_LAB_JOB_TYPES[schedule.task_type],
            status=JobStatus.REQUESTED,
            priority=schedule.priority,
            attempts=0,
            execution_mode=ExecutionMode.LOCAL_LAB,
            is_demo=False,
        )
        self.session.add(job)
        self.session.flush()
        transition_job(self.session, job, JobStatus.QUEUED)
        audit.record(
            self.session,
            SCHEDULER_PRINCIPAL,
            'lab.job.queued',
            'backup_job',
            job.id,
            request_id=f'lab-schedule:{occurrence.dedupe_key}'[:64],
            details={
                'schedule_id': str(schedule.id),
                'occurrence_id': str(occurrence.id),
                'execution_mode': ExecutionMode.LOCAL_LAB.value,
                'task_type': schedule.task_type.value,
                'scheduled_for': occurrence.scheduled_for.isoformat(),
            },
            is_demo=False,
        )
        return job

    def run_due(self, now=None, max_schedules=20, *, local_lab_authorized=False, pilot_authorized=False):
        now = as_utc(now) or utcnow()
        queue = JobQueueService(self.session, self.settings)
        schedules = list(
            self.session.scalars(
                select(BackupSchedule)
                .where(
                    BackupSchedule.enabled.is_(True),
                    BackupSchedule.next_run_at.is_not(None),
                    BackupSchedule.next_run_at <= now,
                )
                .order_by(BackupSchedule.next_run_at.asc(), BackupSchedule.id)
                .limit(max_schedules)
            ).all()
        )
        enqueued = 0
        enqueued_local_lab = 0
        enqueued_pilot = 0
        missed = 0
        blocked_real = 0
        blocked_local_lab = 0
        blocked_pilot = 0
        for schedule in schedules:
            if schedule.execution_mode is ExecutionMode.REAL:
                blocked_real += 1
                continue
            if schedule.execution_mode is ExecutionMode.LOCAL_LAB and not local_lab_authorized:
                blocked_local_lab += 1
                continue
            if schedule.execution_mode is ExecutionMode.PILOT and not pilot_authorized:
                blocked_pilot += 1
                continue
            if schedule.execution_mode not in {ExecutionMode.SIMULATED, ExecutionMode.LOCAL_LAB, ExecutionMode.PILOT}:
                blocked_real += 1
                continue
            scheduled_for = as_utc(schedule.next_run_at)
            age = now - scheduled_for
            dedupe_key = f'{schedule.id}:{scheduled_for.isoformat()}'
            prefix = 'neubox-schedule' if schedule.execution_mode is ExecutionMode.PILOT else 'lab-schedule'
            request_id = f'{prefix}:{dedupe_key}'[:64]
            occurrence = self.session.scalar(select(ScheduleOccurrence).where(ScheduleOccurrence.dedupe_key == dedupe_key))
            if occurrence is None:
                occurrence = ScheduleOccurrence(
                    schedule_id=schedule.id,
                    scheduled_for=scheduled_for,
                    dedupe_key=dedupe_key,
                    status=ScheduleOccurrenceStatus.PENDING,
                    is_demo=schedule.is_demo,
                )
                self.session.add(occurrence)
                self.session.flush()
                if schedule.execution_mode in {ExecutionMode.LOCAL_LAB, ExecutionMode.PILOT}:
                    audit.record(
                        self.session,
                        SCHEDULER_PRINCIPAL,
                        'neubox.occurrence.created'
                        if schedule.execution_mode is ExecutionMode.PILOT
                        else 'lab.occurrence.created',
                        'schedule_occurrence',
                        occurrence.id,
                        request_id=request_id,
                        details={
                            'schedule_id': str(schedule.id),
                            'execution_mode': schedule.execution_mode.value,
                            'scheduled_for': scheduled_for.isoformat(),
                        },
                        is_demo=False,
                    )
                if age > timedelta(minutes=schedule.catch_up_grace_minutes):
                    occurrence.status = ScheduleOccurrenceStatus.MISSED
                    occurrence.result = 'missed_outside_catch_up_window'
                    occurrence.finished_at = now
                    missed += 1
                else:
                    job = None
                    payload = {
                        'schedule_id': str(schedule.id),
                        'policy_id': str(schedule.policy_id) if schedule.policy_id else None,
                        'timezone': schedule.timezone,
                        'execution_mode': schedule.execution_mode.value,
                    }
                    if schedule.execution_mode is ExecutionMode.LOCAL_LAB:
                        job = self._local_lab_job(schedule, occurrence)
                        payload.update({
                            'occurrence_id': str(occurrence.id),
                            'backup_job_id': str(job.id),
                            'secure_transfer': True,
                        })
                    if schedule.execution_mode is ExecutionMode.PILOT:
                        payload.update({
                            'occurrence_id': str(occurrence.id),
                            'neubox_local_only': True,
                        })
                    item = queue.enqueue(
                        schedule.task_type,
                        dedupe_key,
                        system_id=schedule.system_id,
                        occurrence=occurrence,
                        priority=schedule.priority,
                        available_at=now,
                        max_attempts=schedule.max_attempts,
                        retry_base_seconds=schedule.retry_backoff_seconds,
                        payload=payload,
                        backup_job_id=job.id if job is not None else None,
                        is_simulated=schedule.execution_mode is ExecutionMode.SIMULATED,
                        real_operations_blocked=True,
                        is_demo=schedule.is_demo,
                    )
                    if schedule.execution_mode in {ExecutionMode.LOCAL_LAB, ExecutionMode.PILOT}:
                        details = {
                            'schedule_id': str(schedule.id),
                            'occurrence_id': str(occurrence.id),
                            'execution_mode': schedule.execution_mode.value,
                            'max_attempts': item.max_attempts,
                        }
                        if job is not None:
                            details['backup_job_id'] = str(job.id)
                        if schedule.execution_mode is ExecutionMode.PILOT:
                            details['remote_operations_enabled'] = False
                            details['simulated'] = False
                        audit.record(
                            self.session,
                            SCHEDULER_PRINCIPAL,
                            'neubox.job.enqueued'
                            if schedule.execution_mode is ExecutionMode.PILOT
                            else 'lab.job.enqueued',
                            'job_queue_item',
                            item.id,
                            request_id=request_id,
                            details=details,
                            is_demo=False,
                        )
                        if schedule.execution_mode is ExecutionMode.PILOT:
                            enqueued_pilot += 1
                        else:
                            enqueued_local_lab += 1
                    schedule.last_run_at = now
                    enqueued += 1
            reference = now if age > timedelta(minutes=schedule.catch_up_grace_minutes) else scheduled_for
            schedule.next_run_at = next_for_schedule(schedule, reference)
        commit(self.session)
        return {
            'generated_at': now,
            'due_schedules': len(schedules),
            'enqueued': enqueued,
            'enqueued_local_lab': enqueued_local_lab,
            'enqueued_pilot': enqueued_pilot,
            'missed': missed,
            'blocked_real': blocked_real,
            'blocked_local_lab': blocked_local_lab,
            'blocked_pilot': blocked_pilot,
        }
