"""Backup policy endpoints."""
import uuid
from typing import Annotated

from fastapi import APIRouter, Query

from backend.app.api.deps import PaginationDep, PrincipalDep, RequestIdDep, SessionDep
from backend.app.models.enums import Frequency
from backend.app.schemas.common import Page
from backend.app.schemas.policies import BackupPolicyCreate, BackupPolicyRead
from backend.app.services.policies import BackupPolicyService

router = APIRouter(tags=['policies'])


@router.get('/api/v1/policies', response_model=Page[BackupPolicyRead])
def list_policies(
    session: SessionDep,
    params: PaginationDep,
    system_id: Annotated[uuid.UUID | None, Query()] = None,
    enabled: Annotated[bool | None, Query()] = None,
    frequency: Annotated[Frequency | None, Query()] = None,
):
    return BackupPolicyService(session).list(params, system_id, enabled, frequency)


@router.post('/api/v1/policies', response_model=BackupPolicyRead, status_code=201)
def create_policy(payload: BackupPolicyCreate, session: SessionDep, principal: PrincipalDep, request_id: RequestIdDep):
    return BackupPolicyService(session).create(payload, principal, request_id)


@router.get('/api/v1/policies/{policy_id}', response_model=BackupPolicyRead)
def get_policy(policy_id: uuid.UUID, session: SessionDep):
    return BackupPolicyService(session).get(policy_id)
