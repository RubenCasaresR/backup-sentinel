"""Administrative audit and secret-sanitizing helpers."""
from backend.app.models.entities import AuditEvent
from backend.app.models.enums import AuditOutcome

SENSITIVE_KEYWORDS = ('password', 'passwd', 'secret', 'token', 'credential', 'private_key', 'api_key')


def sanitize(value, depth=0):
    if depth > 4:
        return '[truncated]'
    if isinstance(value, dict):
        clean = {}
        for key, item in value.items():
            key = str(key)[:80]
            if any(word in key.lower() for word in SENSITIVE_KEYWORDS):
                clean[key] = '[redacted]'
            else:
                clean[key] = sanitize(item, depth + 1)
        return clean
    if isinstance(value, list):
        return [sanitize(item, depth + 1) for item in value[:20]]
    if isinstance(value, str):
        return value[:500]
    if isinstance(value, (int, float, bool)) or value is None:
        return value
    return str(value)[:200]


def record(session, principal, action, entity_type, entity_id, request_id=None, outcome=AuditOutcome.SUCCESS, details=None, is_demo=False, reason=None):
    event = AuditEvent(
        actor=principal.actor,
        actor_user_id=getattr(principal, 'user_id', None),
        action=action,
        entity_type=entity_type,
        entity_id=str(entity_id),
        request_id=request_id,
        outcome=outcome,
        details=sanitize(details or {}),
        reason=sanitize(reason) if reason else None,
        is_demo=is_demo,
    )
    session.add(event)
    return event
