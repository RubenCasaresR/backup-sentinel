"""Hosting account service."""
from sqlalchemy import select

from backend.app.core.errors import APIError, not_found
from backend.app.models.entities import HostingAccount
from backend.app.models.enums import AccountStatus
from backend.app.repositories.admin import HostingAccountRepository
from backend.app.schemas.accounts import HostingAccountCreate, HostingAccountPatch
from backend.app.services import audit
from backend.app.services.common import commit, page, reject_none


class HostingAccountService:
    def __init__(self, session):
        self.session = session
        self.repository = HostingAccountRepository(session)

    def list(self, params, status=None, provider=None):
        items, total = self.repository.list(params, status, provider)
        return page(items, total, params)

    def get(self, account_id):
        account = self.repository.get(account_id)
        if account is None:
            raise not_found('hosting account')
        return account

    def create(self, payload: HostingAccountCreate, principal, request_id=None):
        if self.session.scalar(select(HostingAccount.id).where(HostingAccount.name == payload.name)) is not None:
            raise APIError(409, 'duplicate_hosting_account', 'A hosting account with that name already exists')
        account = HostingAccount(
            name=payload.name,
            provider=payload.provider,
            host=payload.host,
            connection_protocol=payload.connection_protocol,
            credentials_reference=payload.credentials_reference,
            status=payload.status,
            is_demo=False,
        )
        self.session.add(account)
        self.session.flush()
        audit.record(
            self.session, principal, 'hosting_account.create', 'hosting_account', account.id,
            request_id=request_id,
            details={'name': account.name, 'provider': account.provider, 'host': account.host, 'status': account.status.value},
        )
        commit(self.session)
        self.session.refresh(account)
        return account

    def update(self, account_id, payload: HostingAccountPatch, principal, request_id=None):
        account = self.get(account_id)
        data = payload.model_dump(exclude_unset=True)
        reject_none(data, {'name', 'provider', 'host', 'connection_protocol', 'credentials_reference', 'status'})
        if not data:
            return account
        name = data.get('name')
        if name and self.session.scalar(select(HostingAccount.id).where(HostingAccount.name == name, HostingAccount.id != account_id)) is not None:
            raise APIError(409, 'duplicate_hosting_account', 'A hosting account with that name already exists')
        for key, value in data.items():
            setattr(account, key, value)
        audit.record(
            self.session, principal, 'hosting_account.update', 'hosting_account', account.id,
            request_id=request_id,
            details={'changed_fields': sorted(data), 'status': account.status.value},
        )
        commit(self.session)
        self.session.refresh(account)
        return account


__all__ = ['AccountStatus', 'HostingAccountService']
