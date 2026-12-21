"""In-application notifications. External channels are intentionally absent."""
from sqlalchemy import func, select

from backend.app.core.errors import not_found
from backend.app.core.time import utcnow
from backend.app.models.entities import Notification
from backend.app.models.enums import NotificationStatus
from backend.app.repositories.admin import NotificationRepository
from backend.app.services import audit
from backend.app.services.common import commit, page


class NotificationService:
    def __init__(self, session):
        self.session = session
        self.repository = NotificationRepository(session)

    def list(self, params, status=None, severity=None, unread_only=False):
        items, total = self.repository.list(params, status, severity, unread_only)
        return page(items, total, params)

    def get(self, notification_id):
        notification = self.session.get(Notification, notification_id)
        if notification is None:
            raise not_found('notification')
        return notification

    def for_alert(self, alert):
        existing = self.session.scalar(
            select(Notification)
            .where(Notification.alert_id == alert.id)
            .order_by(Notification.created_at.desc())
            .limit(1)
        )
        if existing is not None:
            return existing
        notification = Notification(
            alert_id=alert.id,
            severity=alert.severity,
            status=NotificationStatus.UNREAD,
            title=alert.title,
            message=alert.message,
            channel='IN_APP',
            delivery_status='STORED_LOCAL',
            is_demo=alert.is_demo,
        )
        self.session.add(notification)
        self.session.flush()
        return notification

    def mark_read(self, notification_id, principal=None, request_id=None):
        notification = self.get(notification_id)
        if notification.status is NotificationStatus.UNREAD:
            notification.status = NotificationStatus.READ
            notification.read_at = utcnow()
            if principal is not None:
                audit.record(
                    self.session, principal, 'notification.read', 'notification', notification.id,
                    request_id=request_id,
                    details={'channel': notification.channel, 'delivery_status': notification.delivery_status},
                    is_demo=notification.is_demo,
                )
            commit(self.session)
            self.session.refresh(notification)
        return notification

    def unread_count(self):
        return self.session.scalar(
            select(func.count()).select_from(Notification).where(Notification.status == NotificationStatus.UNREAD)
        ) or 0
