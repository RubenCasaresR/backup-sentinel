"""Versioned API router."""
from fastapi import APIRouter

from backend.app.api.v1 import (
    accounts,
    agents,
    alerts,
    approvals,
    audit,
    auth,
    automation,
    backups,
    dashboard,
    health,
    jobs,
    monitoring,
    neubox,
    notifications,
    policies,
    restorations,
    retention,
    security_center,
    storage,
    systems,
    users,
)

router = APIRouter()
for module in (
    health, auth, users, security_center, approvals,
    dashboard, accounts, systems, agents, policies, backups, jobs, retention, storage,
    alerts, audit, restorations, automation, monitoring, notifications, neubox,
):
    router.include_router(module.router)
