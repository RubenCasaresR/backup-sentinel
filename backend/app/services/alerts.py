"""Alert service."""
from backend.app.core.errors import not_found
from backend.app.models.entities import Alert, System
from backend.app.models.enums import AlertStatus
from backend.app.repositories.admin import AlertRepository
from backend.app.schemas.alerts import AlertCreate
from backend.app.services import audit
from backend.app.services.common import commit, page


class AlertService:
    def __init__(self, session):
        self.session = session
        self.repository = AlertRepository(session)

    def list(self, params, status=None, severity=None, system_id=None):
        items, total = self.repository.list(params, status, severity, system_id)
        return page(items, total, params)

    def get(self, alert_id):
        alert = self.repository.get(alert_id)
        if alert is None:
            raise not_found('alert')
        return alert

    def create(self, payload: AlertCreate, principal, request_id=None):
        if payload.system_id is not None and self.session.get(System, payload.system_id) is None:
            raise not_found('system')
        alert = Alert(
            system_id=payload.system_id,
            severity=payload.severity,
            status=AlertStatus.OPEN,
            category=payload.category,
            title=payload.title,
            message=payload.message,
            is_demo=False,
        )
        self.session.add(alert)
        self.session.flush()
        audit.record(
            self.session, principal, 'alert.create', 'alert', alert.id,
            request_id=request_id,
            details={'system_id': str(alert.system_id) if alert.system_id else None, 'severity': alert.severity.value, 'status': alert.status.value},
        )
        commit(self.session)
        self.session.refresh(alert)
        return alert
