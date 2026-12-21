"""System contracts."""
import uuid
from datetime import datetime

from pydantic import Field, field_validator

from backend.app.models.enums import Criticality, SystemStatus, SystemType
from backend.app.schemas.common import CreateModel, PatchModel, ReadModel
from backend.app.security import validation


class SystemCreate(CreateModel):
    hosting_account_id: uuid.UUID
    name: str = Field(min_length=1, max_length=160)
    domain: str = Field(min_length=1, max_length=253)
    system_type: SystemType
    description: str | None = Field(default=None, max_length=2000)
    authorized_directories: list[str] = Field(default_factory=list, max_length=20)
    database_references: list[str] = Field(default_factory=list, max_length=20)
    criticality: Criticality = Criticality.MEDIUM
    status: SystemStatus = SystemStatus.ACTIVE

    @field_validator('name')
    @classmethod
    def _name(cls, value):
        return validation.safe_name(value)

    @field_validator('domain')
    @classmethod
    def _domain(cls, value):
        return validation.domain(value)

    @field_validator('description')
    @classmethod
    def _description(cls, value):
        if value is None:
            return None
        value = value.strip()
        if len(value) > 2000 or '\x00' in value:
            raise ValueError('description is invalid')
        return value

    @field_validator('authorized_directories')
    @classmethod
    def _directories(cls, value):
        return validation.string_list(value, 'authorized_directories', validation.directory_reference, 20)

    @field_validator('database_references')
    @classmethod
    def _databases(cls, value):
        return validation.string_list(value, 'database_references', validation.database_reference, 20)


class SystemPatch(PatchModel):
    name: str | None = Field(default=None, min_length=1, max_length=160)
    domain: str | None = Field(default=None, min_length=1, max_length=253)
    system_type: SystemType | None = None
    description: str | None = Field(default=None, max_length=2000)
    authorized_directories: list[str] | None = Field(default=None, max_length=20)
    database_references: list[str] | None = Field(default=None, max_length=20)
    criticality: Criticality | None = None
    status: SystemStatus | None = None

    @field_validator('name')
    @classmethod
    def _name(cls, value):
        return None if value is None else validation.safe_name(value)

    @field_validator('domain')
    @classmethod
    def _domain(cls, value):
        return None if value is None else validation.domain(value)

    @field_validator('description')
    @classmethod
    def _description(cls, value):
        if value is None:
            return None
        value = value.strip()
        if len(value) > 2000 or '\x00' in value:
            raise ValueError('description is invalid')
        return value

    @field_validator('authorized_directories')
    @classmethod
    def _directories(cls, value):
        return None if value is None else validation.string_list(value, 'authorized_directories', validation.directory_reference, 20)

    @field_validator('database_references')
    @classmethod
    def _databases(cls, value):
        return None if value is None else validation.string_list(value, 'database_references', validation.database_reference, 20)


class SystemRead(ReadModel):
    id: uuid.UUID
    hosting_account_id: uuid.UUID
    name: str
    domain: str
    system_type: SystemType
    description: str | None
    authorized_directories: list[str]
    database_references: list[str]
    criticality: Criticality
    status: SystemStatus
    created_at: datetime
    updated_at: datetime
    is_demo: bool
