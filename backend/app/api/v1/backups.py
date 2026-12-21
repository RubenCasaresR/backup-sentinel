"""Backup artifact and secondary-copy read endpoints."""
import uuid
from typing import Annotated

from fastapi import APIRouter, Query, Request

from backend.app.api.deps import PaginationDep, SessionDep
from backend.app.models.enums import (
    AuthenticityStatus,
    CatalogStatus,
    EncryptionStatus,
    JobType,
    RecoveryStatus,
    VerificationStatus,
)
from backend.app.schemas.backups import BackupArtifactRead, BackupCopyRead
from backend.app.schemas.common import Page
from backend.app.services.storage_engine import BackupCatalogService

router = APIRouter(tags=['backups'])


@router.get('/api/v1/backups', response_model=Page[BackupArtifactRead])
def list_backups(
    request: Request,
    session: SessionDep,
    params: PaginationDep,
    system_id: Annotated[uuid.UUID | None, Query()] = None,
    verification_status: Annotated[VerificationStatus | None, Query()] = None,
    authenticity_status: Annotated[AuthenticityStatus | None, Query()] = None,
    encryption_status: Annotated[EncryptionStatus | None, Query()] = None,
    storage_location_id: Annotated[uuid.UUID | None, Query()] = None,
    catalog_status: Annotated[CatalogStatus | None, Query()] = None,
    recovery_status: Annotated[RecoveryStatus | None, Query()] = None,
    backup_type: Annotated[JobType | None, Query()] = None,
    is_pinned: Annotated[bool | None, Query()] = None,
):
    return BackupCatalogService(session, request.app.state.settings).list(
        params,
        system_id=system_id,
        verification_status=verification_status,
        authenticity_status=authenticity_status,
        encryption_status=encryption_status,
        storage_location_id=storage_location_id,
        catalog_status=catalog_status,
        recovery_status=recovery_status,
        backup_type=backup_type,
        is_pinned=is_pinned,
    )


@router.get('/api/v1/backups/{artifact_id}/copies', response_model=Page[BackupCopyRead])
def list_backup_copies(artifact_id: uuid.UUID, session: SessionDep, params: PaginationDep):
    return BackupCatalogService(session).copies(artifact_id, params)


@router.get('/api/v1/backups/{artifact_id}', response_model=BackupArtifactRead)
def get_backup(artifact_id: uuid.UUID, session: SessionDep):
    return BackupCatalogService(session).get(artifact_id)
