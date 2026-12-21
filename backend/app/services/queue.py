"""Persistent, idempotent queue for simulated automation tasks."""
import secrets
from datetime import timedelta

from sqlalchemy import func, select

from backend.app.core.errors import conflict, not_found
from backend.app.core.time import as_utc, utcnow
from backend.app.models.entities import JobQueueItem
from backend.app.models.enums import QueueJobStatus, ScheduleOccurrenceStatus
from backend.app.services.retry import RetryPolicyService


class JobQueueService:
    def __init__(self, session, settings):
        self.session = session
        self.settings = settings

    def enqueue(
        self,
        task_type,
        idempotency_key,
        *,
        system_id=None,
        occurrence=None,
        priority=50,
        available_at=None,
        max_attempts=None,
        retry_base_seconds=60,
        retry_cap_seconds=None,
        payload=None,
        is_demo=False,
        backup_job_id=None,
        is_simulated=True,
        real_operations_blocked=True,
    ):
        key = str(idempotency_key).strip()
        if not key or len(key) > 160:
            raise conflict('invalid_idempotency_key', 'The idempotency key is invalid')
        existing = self.session.scalar(select(JobQueueItem).where(JobQueueItem.idempotency_key == key))
        if existing is not None:
            return existing
        now = as_utc(available_at) or utcnow()
        item = JobQueueItem(
            occurrence_id=occurrence.id if occurrence is not None else None,
            system_id=system_id,
            backup_job_id=backup_job_id,
            task_type=task_type,
            status=QueueJobStatus.QUEUED,
            priority=priority,
            idempotency_key=key,
            available_at=now,
            attempts=0,
            max_attempts=max_attempts or self.settings.automation_max_attempts,
            retry_base_seconds=max(0, retry_base_seconds),
            retry_cap_seconds=max(0, retry_cap_seconds if retry_cap_seconds is not None else self.settings.automation_retry_cap_seconds),
            payload=payload or {},
            is_simulated=is_simulated,
            real_operations_blocked=real_operations_blocked,
            is_demo=is_demo,
        )
        self.session.add(item)
        if occurrence is not None:
            occurrence.status = ScheduleOccurrenceStatus.QUEUED
            occurrence.queued_at = now
            occurrence.failure_code = None
            occurrence.result = None
        self.session.flush()
        return item

    def get(self, item_id):
        item = self.session.get(JobQueueItem, item_id)
        if item is None:
            raise not_found('queue job')
        return item

    def active_count(self, now=None):
        now = as_utc(now) or utcnow()
        return self.session.scalar(
            select(func.count()).select_from(JobQueueItem).where(
                JobQueueItem.status == QueueJobStatus.RUNNING,
                JobQueueItem.lease_expires_at > now,
            )
        ) or 0

    def claim_next(self, now=None, lease_seconds=None, concurrency=None):
        now = as_utc(now) or utcnow()
        limit = concurrency or self.settings.automation_worker_concurrency
        if self.active_count(now) >= limit:
            return None
        item = self.session.scalar(
            select(JobQueueItem)
            .where(
                JobQueueItem.status == QueueJobStatus.QUEUED,
                JobQueueItem.available_at <= now,
            )
            .order_by(JobQueueItem.priority.desc(), JobQueueItem.available_at.asc(), JobQueueItem.created_at.asc())
            .limit(1)
        )
        if item is None:
            return None
        token = secrets.token_hex(16)
        item.status = QueueJobStatus.RUNNING
        item.attempts += 1
        item.lease_token = token
        item.lease_expires_at = now + timedelta(seconds=lease_seconds or self.settings.automation_lease_seconds)
        item.heartbeat_at = now
        item.started_at = item.started_at or now
        item.last_error_code = None
        if item.occurrence is not None:
            item.occurrence.status = ScheduleOccurrenceStatus.RUNNING
            item.occurrence.attempt_count = item.attempts
            item.occurrence.started_at = item.occurrence.started_at or now
        self.session.flush()
        return item

    def _require_lease(self, item, lease_token):
        if item.status != QueueJobStatus.RUNNING:
            raise conflict('queue_job_not_running', 'The queue job is not running')
        if not lease_token or item.lease_token != lease_token:
            raise conflict('stale_lease', 'The lease token is stale; this result must not be applied')

    def heartbeat(self, item_id, lease_token, now=None):
        item = self.get(item_id)
        self._require_lease(item, lease_token)
        now = as_utc(now) or utcnow()
        item.heartbeat_at = now
        item.lease_expires_at = now + timedelta(seconds=self.settings.automation_lease_seconds)
        self.session.flush()
        return item

    def complete(self, item_id, lease_token, result, now=None):
        item = self.get(item_id)
        self._require_lease(item, lease_token)
        now = as_utc(now) or utcnow()
        item.status = QueueJobStatus.COMPLETED
        item.result = str(result)[:500]
        item.lease_token = None
        item.lease_expires_at = None
        item.heartbeat_at = now
        item.finished_at = now
        item.last_error_code = None
        item.last_error = None
        if item.occurrence is not None:
            item.occurrence.status = ScheduleOccurrenceStatus.COMPLETED
            item.occurrence.attempt_count = item.attempts
            item.occurrence.result = item.result
            item.occurrence.finished_at = now
        self.session.flush()
        return item

    def fail(self, item_id, lease_token, code, message, now=None):
        item = self.get(item_id)
        self._require_lease(item, lease_token)
        now = as_utc(now) or utcnow()
        decision = RetryPolicyService(
            item.retry_base_seconds,
            item.retry_cap_seconds,
            item.max_attempts,
        ).decide(item.attempts, code, item.max_attempts)
        item.last_error_code = str(code)[:80]
        item.last_error = str(message)[:500]
        item.lease_token = None
        item.lease_expires_at = None
        item.heartbeat_at = now
        if decision.retry:
            item.status = QueueJobStatus.QUEUED
            item.available_at = now + timedelta(seconds=decision.delay_seconds)
            if item.occurrence is not None:
                item.occurrence.status = ScheduleOccurrenceStatus.QUEUED
                item.occurrence.attempt_count = item.attempts
                item.occurrence.failure_code = str(code)[:80]
        else:
            item.status = QueueJobStatus.DEAD_LETTER if decision.permanent else QueueJobStatus.FAILED
            item.finished_at = now
            if item.occurrence is not None:
                item.occurrence.status = ScheduleOccurrenceStatus.FAILED
                item.occurrence.attempt_count = item.attempts
                item.occurrence.failure_code = str(code)[:80]
                item.occurrence.result = str(message)[:500]
                item.occurrence.finished_at = now
        self.session.flush()
        return item, decision

    def cancel(self, item_id, now=None):
        item = self.get(item_id)
        if item.status in {QueueJobStatus.COMPLETED, QueueJobStatus.FAILED, QueueJobStatus.CANCELLED, QueueJobStatus.DEAD_LETTER}:
            raise conflict('queue_job_finished', 'The queue job is already in a terminal state')
        now = as_utc(now) or utcnow()
        item.status = QueueJobStatus.CANCELLED
        item.lease_token = None
        item.lease_expires_at = None
        item.finished_at = now
        item.result = 'cancelled'
        if item.occurrence is not None:
            item.occurrence.status = ScheduleOccurrenceStatus.CANCELLED
            item.occurrence.finished_at = now
            item.occurrence.result = 'cancelled'
        self.session.flush()
        return item

    def expire_lease(self, item, now=None):
        if item.status != QueueJobStatus.RUNNING:
            return item
        now = as_utc(now) or utcnow()
        item.status = QueueJobStatus.QUEUED
        item.lease_token = None
        item.lease_expires_at = None
        item.available_at = now
        if item.occurrence is not None:
            item.occurrence.status = ScheduleOccurrenceStatus.QUEUED
            item.occurrence.recovered = True
            item.occurrence.failure_code = 'lease_expired'
        self.session.flush()
        return item
