"""Explicit job and restore state machines.

Administrative status is metadata only. COMPLETED is refused unless a linked
artifact has passed encryption, authenticity and verification checks.
"""
from backend.app.models.enums import JobStatus, RestoreStatus

JOB_TRANSITIONS = {
    JobStatus.REQUESTED: {JobStatus.QUEUED, JobStatus.CANCELLED, JobStatus.BLOCKED},
    JobStatus.QUEUED: {JobStatus.RUNNING, JobStatus.CANCELLED, JobStatus.BLOCKED},
    JobStatus.RUNNING: {JobStatus.ENCRYPTING, JobStatus.FAILED, JobStatus.CANCELLED, JobStatus.BLOCKED},
    JobStatus.ENCRYPTING: {JobStatus.TRANSFERRING, JobStatus.FAILED, JobStatus.CANCELLED, JobStatus.BLOCKED},
    JobStatus.TRANSFERRING: {JobStatus.VERIFYING, JobStatus.FAILED, JobStatus.CANCELLED, JobStatus.BLOCKED},
    JobStatus.VERIFYING: {JobStatus.COMPLETED, JobStatus.FAILED, JobStatus.BLOCKED},
    JobStatus.COMPLETED: set(),
    JobStatus.FAILED: set(),
    JobStatus.CANCELLED: set(),
    JobStatus.BLOCKED: {JobStatus.QUEUED, JobStatus.FAILED, JobStatus.CANCELLED},
}

LOCAL_LAB_JOB_TRANSITIONS = {
    **JOB_TRANSITIONS,
    JobStatus.RUNNING: {
        JobStatus.ENCRYPTING,
        JobStatus.TRANSFERRING,
        JobStatus.FAILED,
        JobStatus.CANCELLED,
        JobStatus.BLOCKED,
    },
}

RESTORE_TRANSITIONS = {
    RestoreStatus.REQUESTED: {RestoreStatus.VALIDATING, RestoreStatus.BLOCKED, RestoreStatus.CANCELLED},
    RestoreStatus.VALIDATING: {RestoreStatus.READY, RestoreStatus.FAILED, RestoreStatus.BLOCKED},
    RestoreStatus.READY: {RestoreStatus.RUNNING, RestoreStatus.CANCELLED, RestoreStatus.BLOCKED},
    RestoreStatus.RUNNING: {RestoreStatus.COMPLETED, RestoreStatus.FAILED, RestoreStatus.BLOCKED},
    RestoreStatus.COMPLETED: set(),
    RestoreStatus.FAILED: set(),
    RestoreStatus.REJECTED: set(),
    RestoreStatus.BLOCKED: {RestoreStatus.VALIDATING, RestoreStatus.READY, RestoreStatus.CANCELLED},
    RestoreStatus.CANCELLED: set(),
}


def can_transition(mapping, current, target):
    return target in mapping.get(current, set())


def allowed_targets(mapping, current):
    return sorted(status.value for status in mapping.get(current, set()))
