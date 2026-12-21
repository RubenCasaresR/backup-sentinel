"""Backup policy service."""
from sqlalchemy import select

from backend.app.core.errors import APIError, conflict, not_found
from backend.app.models.entities import BackupPolicy, System
from backend.app.models.enums import SystemStatus
from backend.app.repositories.admin import BackupPolicyRepository
from backend.app.schemas.policies import BackupPolicyCreate
from backend.app.services import audit
from backend.app.services.common import commit, page


class BackupPolicyService:
    def __init__(self, session):
        self.session = session
        self.repository = BackupPolicyRepository(session)

    def list(self, params, system_id=None, enabled=None, frequency=None):
        items, total = self.repository.list(params, system_id, enabled, frequency)
        return page(items, total, params)

    def get(self, policy_id):
        policy = self.repository.get(policy_id)
        if policy is None:
            raise not_found('backup policy')
        return policy

    def create(self, payload: BackupPolicyCreate, principal, request_id=None):
        system = self.session.get(System, payload.system_id)
        if system is None:
            raise not_found('system')
        if system.status == SystemStatus.DISABLED:
            raise conflict('system_disabled', 'The system is disabled')
        duplicate = self.session.scalar(
            select(BackupPolicy.id).where(BackupPolicy.system_id == payload.system_id, BackupPolicy.name == payload.name)
        )
        if duplicate is not None:
            raise APIError(409, 'duplicate_policy', 'A policy with that name already exists for the system')
        policy = BackupPolicy(
            system_id=payload.system_id,
            name=payload.name,
            frequency=payload.frequency,
            backup_type=payload.backup_type,
            retention_days=payload.retention_days,
            retention_copies=payload.retention_copies,
            weekly_retention_weeks=payload.weekly_retention_weeks,
            monthly_retention_months=payload.monthly_retention_months,
            minimum_copies=payload.minimum_copies,
            protect_pinned=payload.protect_pinned,
            max_jobs=payload.max_jobs,
            storage_budget_bytes=payload.storage_budget_bytes,
            allowed_window=payload.allowed_window,
            enabled=payload.enabled,
            is_demo=False,
        )
        self.session.add(policy)
        self.session.flush()
        audit.record(
            self.session, principal, 'policy.create', 'backup_policy', policy.id,
            request_id=request_id,
            details={'system_id': str(policy.system_id), 'name': policy.name, 'frequency': policy.frequency.value},
        )
        commit(self.session)
        self.session.refresh(policy)
        return policy
