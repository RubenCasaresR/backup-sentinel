"""Automation history, summary and explicit manual tick orchestration."""
from sqlalchemy import func, select

from backend.app.core.time import utcnow
from backend.app.models.entities import BackupSchedule, JobQueueItem, ScheduleOccurrence
from backend.app.models.enums import (
    QueueJobStatus,
    ScheduleKind,
    ScheduleOccurrenceStatus,
)
from backend.app.repositories.admin import QueueRepository, count_by
from backend.app.repositories.base import search_pattern
from backend.app.schemas.automation import (
    AutomationHistoryItem,
    AutomationRunResponse,
    AutomationSummary,
)
from backend.app.schemas.common import Page
from backend.app.services.common import page
from backend.app.services.dispatcher import AutomationWorker
from backend.app.services.notifications import NotificationService
from backend.app.services.recovery import JobRecoveryService
from backend.app.services.scheduler import SchedulerService


class AutomationService:
    def __init__(self, session, settings):
        self.session = session
        self.settings = settings

    def jobs(self, params, status=None, task_type=None, system_id=None):
        items, total = QueueRepository(self.session).list(params, status, task_type, system_id)
        return page(items, total, params)

    def history(self, params, schedule_id=None, status=None, queue_status=None):
        statement = (
            select(ScheduleOccurrence, BackupSchedule, JobQueueItem.status)
            .join(BackupSchedule, ScheduleOccurrence.schedule_id == BackupSchedule.id)
            .outerjoin(JobQueueItem, JobQueueItem.occurrence_id == ScheduleOccurrence.id)
        )
        if schedule_id is not None:
            statement = statement.where(ScheduleOccurrence.schedule_id == schedule_id)
        if status is not None:
            statement = statement.where(ScheduleOccurrence.status == status)
        if queue_status is not None:
            statement = statement.where(JobQueueItem.status == queue_status)
        if params.search:
            statement = statement.where(BackupSchedule.name.ilike(search_pattern(params.search), escape='\\'))
        total = self.session.scalar(select(func.count()).select_from(statement.subquery())) or 0
        rows = self.session.execute(
            statement
            .order_by(ScheduleOccurrence.scheduled_for.desc(), ScheduleOccurrence.id)
            .offset((params.page - 1) * params.page_size)
            .limit(params.page_size)
        ).all()
        items = [
            AutomationHistoryItem(
                occurrence_id=occurrence.id,
                schedule_id=schedule.id,
                schedule_name=schedule.name,
                system_id=schedule.system_id,
                task_type=schedule.task_type,
                scheduled_for=occurrence.scheduled_for,
                occurrence_status=occurrence.status,
                queue_status=queue_status_value,
                result=occurrence.result,
                attempt_count=occurrence.attempt_count,
                recovered=occurrence.recovered,
                created_at=occurrence.created_at,
            )
            for occurrence, schedule, queue_status_value in rows
        ]
        pages = (total + params.page_size - 1) // params.page_size if total else 0
        return Page(items=items, total=total, page=params.page, page_size=params.page_size, pages=pages)

    def summary(self):
        occurrences = {status: count_by(self.session, ScheduleOccurrence, ScheduleOccurrence.status == status) for status in ScheduleOccurrenceStatus}
        return AutomationSummary(
            generated_at=utcnow(),
            mode='SIMULATED',
            simulated=True,
            schedules_total=count_by(self.session, BackupSchedule),
            schedules_enabled=count_by(self.session, BackupSchedule, BackupSchedule.enabled.is_(True)),
            schedules_due=SchedulerService(self.session, self.settings).due_count(),
            schedules_manual=count_by(
                self.session, BackupSchedule,
                BackupSchedule.enabled.is_(True), BackupSchedule.kind == ScheduleKind.MANUAL,
            ),
            queue_queued=count_by(self.session, JobQueueItem, JobQueueItem.status == QueueJobStatus.QUEUED),
            queue_running=count_by(self.session, JobQueueItem, JobQueueItem.status == QueueJobStatus.RUNNING),
            queue_failed=count_by(self.session, JobQueueItem, JobQueueItem.status == QueueJobStatus.FAILED),
            queue_dead_letter=count_by(self.session, JobQueueItem, JobQueueItem.status == QueueJobStatus.DEAD_LETTER),
            occurrences_completed=occurrences[ScheduleOccurrenceStatus.COMPLETED],
            occurrences_failed=occurrences[ScheduleOccurrenceStatus.FAILED],
            occurrences_missed=occurrences[ScheduleOccurrenceStatus.MISSED],
            occurrences_recovered=count_by(self.session, ScheduleOccurrence, ScheduleOccurrence.recovered.is_(True)),
            notifications_unread=NotificationService(self.session).unread_count(),
            next_run_at=self.session.scalar(
                select(func.min(BackupSchedule.next_run_at)).where(
                    BackupSchedule.enabled.is_(True), BackupSchedule.next_run_at.is_not(None),
                )
            ),
            last_run_at=self.session.scalar(select(func.max(BackupSchedule.last_run_at))),
            notes=[
                'Automation remains simulation-only and is advanced by an explicit administrative tick.',
                'Counts are derived from local persisted queue and occurrence records.',
            ],
        )

    def run_once(self, now=None):
        now = utcnow() if now is None else now
        recovered = JobRecoveryService(self.session, self.settings).recover_expired(now)
        due = SchedulerService(self.session, self.settings).run_due(now, pilot_authorized=True)
        item = AutomationWorker(self.session, self.settings).process_one(now)
        return AutomationRunResponse(
            generated_at=now,
            mode='SIMULATED',
            simulated=True,
            due_schedules=due['due_schedules'],
            enqueued=due['enqueued'],
            missed=due['missed'],
            recovered=recovered['recovered'],
            recovery_exhausted=recovered['exhausted'],
            processed=1 if item is not None else 0,
            queue_status=item.status if item is not None else None,
            result=item.result if item is not None else None,
            notes=[
                'This manual tick is local, bounded and does not start a daemon or a real operation.',
                'Expired leases are recovered before due schedules are evaluated and one item is processed.',
            ],
        )
