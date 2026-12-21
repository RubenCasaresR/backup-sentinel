"""In-application notification endpoints."""
import uuid
from typing import Annotated

from fastapi import APIRouter, Query

from backend.app.api.deps import PaginationDep, PrincipalDep, RequestIdDep, SessionDep
from backend.app.models.enums import AlertSeverity, NotificationStatus
from backend.app.schemas.common import Page
from backend.app.schemas.monitoring import NotificationRead
from backend.app.services.notifications import NotificationService

router = APIRouter(tags=['notifications'])


@router.get('/api/v1/notifications', response_model=Page[NotificationRead])
def list_notifications(
    session: SessionDep,
    params: PaginationDep,
    status: Annotated[NotificationStatus | None, Query()] = None,
    severity: Annotated[AlertSeverity | None, Query()] = None,
    unread_only: Annotated[bool, Query()] = False,
):
    return NotificationService(session).list(params, status, severity, unread_only)


@router.patch('/api/v1/notifications/{notification_id}/read', response_model=NotificationRead)
def mark_notification_read(
    notification_id: uuid.UUID,
    session: SessionDep,
    principal: PrincipalDep,
    request_id: RequestIdDep,
):
    return NotificationService(session).mark_read(notification_id, principal, request_id)
