"""System service."""
from sqlalchemy import select

from backend.app.core.errors import APIError, conflict, not_found
from backend.app.models.entities import HostingAccount, System
from backend.app.models.enums import AccountStatus
from backend.app.repositories.admin import SystemRepository
from backend.app.schemas.systems import SystemCreate, SystemPatch
from backend.app.services import audit
from backend.app.services.common import commit, page, reject_none


class SystemService:
    def __init__(self, session):
        self.session = session
        self.repository = SystemRepository(session)

    def list(self, params, account_id=None, status=None, criticality=None, system_type=None):
        items, total = self.repository.list(params, account_id, status, criticality, system_type)
        return page(items, total, params)

    def get(self, system_id):
        system = self.repository.get(system_id)
        if system is None:
            raise not_found('system')
        return system

    def _ensure_unique(self, account_id, name, domain, exclude_id=None):
        name_query = select(System.id).where(System.hosting_account_id == account_id, System.name == name)
        domain_query = select(System.id).where(System.hosting_account_id == account_id, System.domain == domain)
        if exclude_id is not None:
            name_query = name_query.where(System.id != exclude_id)
            domain_query = domain_query.where(System.id != exclude_id)
        if self.session.scalar(name_query) is not None:
            raise APIError(409, 'duplicate_system_name', 'A system with that name already exists for the account')
        if self.session.scalar(domain_query) is not None:
            raise APIError(409, 'duplicate_system_domain', 'A system with that domain already exists for the account')

    def create(self, payload: SystemCreate, principal, request_id=None):
        account = self.session.get(HostingAccount, payload.hosting_account_id)
        if account is None:
            raise not_found('hosting account')
        if account.status == AccountStatus.DISABLED:
            raise conflict('hosting_account_disabled', 'The hosting account is disabled')
        self._ensure_unique(payload.hosting_account_id, payload.name, payload.domain)
        system = System(
            hosting_account_id=payload.hosting_account_id,
            name=payload.name,
            domain=payload.domain,
            system_type=payload.system_type,
            description=payload.description,
            authorized_directories=payload.authorized_directories,
            database_references=payload.database_references,
            criticality=payload.criticality,
            status=payload.status,
            is_demo=False,
        )
        self.session.add(system)
        self.session.flush()
        audit.record(
            self.session, principal, 'system.create', 'system', system.id,
            request_id=request_id,
            details={'name': system.name, 'domain': system.domain, 'status': system.status.value},
        )
        commit(self.session)
        self.session.refresh(system)
        return system

    def update(self, system_id, payload: SystemPatch, principal, request_id=None):
        system = self.get(system_id)
        data = payload.model_dump(exclude_unset=True)
        reject_none(data, {'name', 'domain', 'system_type', 'authorized_directories', 'database_references', 'criticality', 'status'})
        if not data:
            return system
        self._ensure_unique(
            system.hosting_account_id,
            data.get('name', system.name),
            data.get('domain', system.domain),
            exclude_id=system.id,
        )
        for key, value in data.items():
            setattr(system, key, value)
        audit.record(
            self.session, principal, 'system.update', 'system', system.id,
            request_id=request_id,
            details={'changed_fields': sorted(data), 'status': system.status.value},
        )
        commit(self.session)
        self.session.refresh(system)
        return system
