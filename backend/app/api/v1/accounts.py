"""Hosting account endpoints."""
import uuid
from typing import Annotated

from fastapi import APIRouter, Query

from backend.app.api.deps import PaginationDep, PrincipalDep, RequestIdDep, SessionDep
from backend.app.models.enums import AccountStatus
from backend.app.schemas.accounts import (
    HostingAccountCreate,
    HostingAccountPatch,
    HostingAccountRead,
)
from backend.app.schemas.common import Page
from backend.app.services.accounts import HostingAccountService

router = APIRouter(tags=['hosting accounts'])


@router.get('/api/v1/hosting-accounts', response_model=Page[HostingAccountRead])
def list_accounts(
    session: SessionDep,
    params: PaginationDep,
    status: Annotated[AccountStatus | None, Query()] = None,
    provider: Annotated[str | None, Query(max_length=80)] = None,
):
    return HostingAccountService(session).list(params, status, provider)


@router.post('/api/v1/hosting-accounts', response_model=HostingAccountRead, status_code=201)
def create_account(payload: HostingAccountCreate, session: SessionDep, principal: PrincipalDep, request_id: RequestIdDep):
    return HostingAccountService(session).create(payload, principal, request_id)


@router.get('/api/v1/hosting-accounts/{account_id}', response_model=HostingAccountRead)
def get_account(account_id: uuid.UUID, session: SessionDep):
    return HostingAccountService(session).get(account_id)


@router.patch('/api/v1/hosting-accounts/{account_id}', response_model=HostingAccountRead)
def update_account(account_id: uuid.UUID, payload: HostingAccountPatch, session: SessionDep, principal: PrincipalDep, request_id: RequestIdDep):
    return HostingAccountService(session).update(account_id, payload, principal, request_id)
