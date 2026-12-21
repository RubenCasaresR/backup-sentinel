"""Health contract. No database paths, secrets or connection strings are exposed."""
from datetime import datetime

from pydantic import BaseModel


class HealthResponse(BaseModel):
    status: str
    service: str
    version: str
    environment: str
    mode: str
    simulated_only: bool
    real_operations_enabled: bool
    database_ok: bool
    database_dialect: str
    generated_at: datetime
