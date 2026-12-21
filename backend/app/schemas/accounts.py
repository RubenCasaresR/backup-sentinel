"""Hosting account contracts. The credential reference is write-only."""
import uuid
from datetime import datetime

from pydantic import Field, field_validator

from backend.app.models.enums import AccountStatus, ConnectionProtocol
from backend.app.schemas.common import CreateModel, PatchModel, ReadModel
from backend.app.security import validation


class HostingAccountCreate(CreateModel):
    name: str = Field(min_length=1, max_length=160)
    provider: str = Field(default='NEUBOX', min_length=1, max_length=80)
    host: str = Field(min_length=1, max_length=253)
    connection_protocol: ConnectionProtocol = ConnectionProtocol.FTPS
    credentials_reference: str = Field(min_length=1, max_length=200)
    status: AccountStatus = AccountStatus.UNVERIFIED

    @field_validator('name')
    @classmethod
    def _name(cls, value):
        return validation.safe_name(value)

    @field_validator('provider')
    @classmethod
    def _provider(cls, value):
        value = validation.safe_name(value, 'provider', 80)
        return value

    @field_validator('host')
    @classmethod
    def _host(cls, value):
        return validation.hostname(value)

    @field_validator('credentials_reference')
    @classmethod
    def _credentials(cls, value):
        return validation.credentials_reference(value)


class HostingAccountPatch(PatchModel):
    name: str | None = Field(default=None, min_length=1, max_length=160)
    provider: str | None = Field(default=None, min_length=1, max_length=80)
    host: str | None = Field(default=None, min_length=1, max_length=253)
    connection_protocol: ConnectionProtocol | None = None
    credentials_reference: str | None = Field(default=None, min_length=1, max_length=200)
    status: AccountStatus | None = None

    @field_validator('name')
    @classmethod
    def _name(cls, value):
        return None if value is None else validation.safe_name(value)

    @field_validator('provider')
    @classmethod
    def _provider(cls, value):
        return None if value is None else validation.safe_name(value, 'provider', 80)

    @field_validator('host')
    @classmethod
    def _host(cls, value):
        return None if value is None else validation.hostname(value)

    @field_validator('credentials_reference')
    @classmethod
    def _credentials(cls, value):
        return None if value is None else validation.credentials_reference(value)


class HostingAccountRead(ReadModel):
    id: uuid.UUID
    name: str
    provider: str
    host: str
    connection_protocol: ConnectionProtocol
    credentials_configured: bool
    status: AccountStatus
    created_at: datetime
    updated_at: datetime
    last_checked_at: datetime | None
    is_demo: bool
