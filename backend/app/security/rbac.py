"""Deny-by-default permission catalog and role definitions.

Initial roles are global-scope roles: they do not express tenant or department
isolation. Resource-level checks are still performed by the backend before any
object is returned or changed.
"""
import re

PERMISSIONS = {
    'dashboard.read': 'Read the operational dashboard.',
    'hosting.read': 'Read hosting accounts.',
    'hosting.write': 'Create and update hosting accounts.',
    'systems.read': 'Read managed systems.',
    'systems.write': 'Create and update managed systems.',
    'agents.read': 'Read backup agents.',
    'policies.read': 'Read backup policies.',
    'policies.write': 'Create backup policies.',
    'backups.read': 'Read backup artifacts and copies.',
    'jobs.read': 'Read backup jobs.',
    'jobs.write': 'Create backup jobs.',
    'jobs.simulate': 'Run deterministic job simulations.',
    'storage.read': 'Read storage locations and summaries.',
    'storage.write': 'Create and update storage locations.',
    'storage.reconcile': 'Run non-destructive storage reconciliation previews.',
    'retention.preview': 'Run retention dry-run previews.',
    'restorations.read': 'Read restoration requests.',
    'restorations.write': 'Create restoration requests.',
    'restorations.simulate': 'Run deterministic restoration simulations.',
    'alerts.read': 'Read alerts.',
    'alerts.write': 'Create, acknowledge and resolve alerts.',
    'audit.read': 'Read the append-only audit trail.',
    'automation.read': 'Read schedules, automation history and queue state.',
    'automation.write': 'Create and update schedules and previews.',
    'automation.run': 'Run an explicit automation tick.',
    'monitoring.read': 'Read component health, RPO and metrics.',
    'monitoring.check': 'Run local monitoring checks.',
    'notifications.read': 'Read in-application notifications.',
    'notifications.write': 'Mark notifications as read.',
    'users.read': 'Read administrative users.',
    'users.write': 'Create and update users and role assignments.',
    'users.reset_password': 'Reset another user password and revoke their sessions.',
    'sessions.read': 'Read all administrative sessions.',
    'sessions.revoke': 'Revoke administrative sessions.',
    'roles.read': 'Read roles and role permissions.',
    'permissions.read': 'Read the permission catalog.',
    'security.summary.read': 'Read the security center summary.',
    'security.events.read': 'Read authentication and security events.',
    'approvals.read': 'Read sensitive-operation approval requests.',
    'approvals.create': 'Request approval for a sensitive operation.',
    'approvals.decide': 'Approve or reject a sensitive-operation request.',
    'neubox.read': 'Read verified NEUBOX pilot repository metadata.',
    'neubox.sync': 'Synchronize verified NEUBOX pilot packages into the catalog and schedules.',
    'neubox.verify': 'Verify NEUBOX pilot packages read-only.',
    'neubox.restore_prepare': 'Prepare controlled NEUBOX pilot restore requests without execution.',
}

ROLE_DEFINITIONS = {
    'ADMIN': {
        'description': 'Full administrative control, except real operations remain hard-blocked.',
        'permissions': set(PERMISSIONS),
    },
    'OPERATOR': {
        'description': 'Operational management without user, audit or security administration.',
        'permissions': {
            'dashboard.read', 'hosting.read', 'hosting.write', 'systems.read', 'systems.write',
            'agents.read', 'policies.read', 'policies.write', 'backups.read', 'jobs.read',
            'jobs.write', 'jobs.simulate', 'storage.read', 'storage.write', 'storage.reconcile',
            'retention.preview', 'restorations.read', 'restorations.write', 'restorations.simulate',
            'alerts.read', 'alerts.write', 'automation.read', 'automation.write', 'automation.run',
            'monitoring.read', 'monitoring.check', 'notifications.read', 'notifications.write',
            'approvals.read', 'approvals.create', 'approvals.decide',
            'neubox.read', 'neubox.sync', 'neubox.verify', 'neubox.restore_prepare',
        },
    },
    'AUDITOR': {
        'description': 'Read-only access to operational evidence, audit and security information.',
        'permissions': {
            'dashboard.read', 'hosting.read', 'systems.read', 'agents.read', 'policies.read',
            'backups.read', 'jobs.read', 'storage.read', 'restorations.read', 'alerts.read',
            'audit.read', 'automation.read', 'monitoring.read', 'notifications.read',
            'users.read', 'sessions.read', 'roles.read', 'permissions.read',
            'security.summary.read', 'security.events.read', 'approvals.read',
            'neubox.read',
        },
    },
    'VIEWER': {
        'description': 'Read-only dashboard, systems, backups, alerts and permitted status.',
        'permissions': {
            'dashboard.read', 'hosting.read', 'systems.read', 'backups.read', 'alerts.read',
            'monitoring.read', 'notifications.read', 'neubox.read',
        },
    },
}

PUBLIC_ROUTES = {
    ('GET', '/health'),
    ('GET', '/api/v1/auth/csrf'),
    ('POST', '/api/v1/auth/login'),
}

AUTH_ONLY_PREFIXES = (
    '/api/v1/auth/',
    '/docs',
    '/redoc',
    '/openapi.json',
)

PERMISSION_RULES = (
    ('GET', r'^/api/v1/dashboard/summary$', 'dashboard.read'),
    ('GET', r'^/api/v1/hosting-accounts$', 'hosting.read'),
    ('POST', r'^/api/v1/hosting-accounts$', 'hosting.write'),
    ('GET', r'^/api/v1/hosting-accounts/[^/]+$', 'hosting.read'),
    ('PATCH', r'^/api/v1/hosting-accounts/[^/]+$', 'hosting.write'),
    ('GET', r'^/api/v1/systems$', 'systems.read'),
    ('POST', r'^/api/v1/systems$', 'systems.write'),
    ('GET', r'^/api/v1/systems/[^/]+$', 'systems.read'),
    ('PATCH', r'^/api/v1/systems/[^/]+$', 'systems.write'),
    ('GET', r'^/api/v1/agents$', 'agents.read'),
    ('GET', r'^/api/v1/agents/[^/]+$', 'agents.read'),
    ('GET', r'^/api/v1/policies$', 'policies.read'),
    ('POST', r'^/api/v1/policies$', 'policies.write'),
    ('GET', r'^/api/v1/policies/[^/]+$', 'policies.read'),
    ('GET', r'^/api/v1/backups$', 'backups.read'),
    ('GET', r'^/api/v1/backups/[^/]+$', 'backups.read'),
    ('GET', r'^/api/v1/backups/[^/]+/copies$', 'backups.read'),
    ('GET', r'^/api/v1/jobs$', 'jobs.read'),
    ('POST', r'^/api/v1/jobs$', 'jobs.write'),
    ('GET', r'^/api/v1/jobs/[^/]+$', 'jobs.read'),
    ('POST', r'^/api/v1/jobs/[^/]+/simulate$', 'jobs.simulate'),
    ('GET', r'^/api/v1/storage$', 'storage.read'),
    ('POST', r'^/api/v1/storage$', 'storage.write'),
    ('GET', r'^/api/v1/storage/summary$', 'storage.read'),
    ('GET', r'^/api/v1/storage/usage-by-system$', 'storage.read'),
    ('GET', r'^/api/v1/storage/alerts$', 'alerts.read'),
    ('POST', r'^/api/v1/storage/reconciliation/preview$', 'storage.reconcile'),
    ('GET', r'^/api/v1/storage/[^/]+$', 'storage.read'),
    ('PATCH', r'^/api/v1/storage/[^/]+$', 'storage.write'),
    ('GET', r'^/api/v1/storage/[^/]+/capacity$', 'storage.read'),
    ('GET', r'^/api/v1/storage/[^/]+/health$', 'storage.read'),
    ('POST', r'^/api/v1/retention/preview$', 'retention.preview'),
    ('GET', r'^/api/v1/restorations$', 'restorations.read'),
    ('POST', r'^/api/v1/restorations$', 'restorations.write'),
    ('GET', r'^/api/v1/restorations/[^/]+$', 'restorations.read'),
    ('POST', r'^/api/v1/restorations/[^/]+/simulate$', 'restorations.simulate'),
    ('GET', r'^/api/v1/alerts$', 'alerts.read'),
    ('POST', r'^/api/v1/alerts$', 'alerts.write'),
    ('GET', r'^/api/v1/alerts/[^/]+$', 'alerts.read'),
    ('PATCH', r'^/api/v1/alerts/[^/]+$', 'alerts.write'),
    ('GET', r'^/api/v1/audit-events$', 'audit.read'),
    ('GET', r'^/api/v1/schedules$', 'automation.read'),
    ('POST', r'^/api/v1/schedules$', 'automation.write'),
    ('GET', r'^/api/v1/schedules/upcoming$', 'automation.read'),
    ('POST', r'^/api/v1/schedules/preview$', 'automation.write'),
    ('GET', r'^/api/v1/schedules/[^/]+$', 'automation.read'),
    ('PATCH', r'^/api/v1/schedules/[^/]+$', 'automation.write'),
    ('GET', r'^/api/v1/automation/summary$', 'automation.read'),
    ('GET', r'^/api/v1/automation/history$', 'automation.read'),
    ('GET', r'^/api/v1/automation/jobs$', 'automation.read'),
    ('POST', r'^/api/v1/automation/run$', 'automation.run'),
    ('GET', r'^/api/v1/monitoring/components$', 'monitoring.read'),
    ('GET', r'^/api/v1/monitoring/summary$', 'monitoring.read'),
    ('GET', r'^/api/v1/monitoring/rpo$', 'monitoring.read'),
    ('POST', r'^/api/v1/monitoring/check$', 'monitoring.check'),
    ('GET', r'^/api/v1/notifications$', 'notifications.read'),
    ('PATCH', r'^/api/v1/notifications/[^/]+/read$', 'notifications.write'),
    ('GET', r'^/api/v1/users$', 'users.read'),
    ('POST', r'^/api/v1/users$', 'users.write'),
    ('GET', r'^/api/v1/users/[^/]+$', 'users.read'),
    ('PATCH', r'^/api/v1/users/[^/]+$', 'users.write'),
    ('POST', r'^/api/v1/users/[^/]+/reset-password$', 'users.reset_password'),
    ('GET', r'^/api/v1/roles$', 'roles.read'),
    ('GET', r'^/api/v1/permissions$', 'permissions.read'),
    ('GET', r'^/api/v1/security/summary$', 'security.summary.read'),
    ('GET', r'^/api/v1/security/events$', 'security.events.read'),
    ('GET', r'^/api/v1/security/sessions$', 'sessions.read'),
    ('DELETE', r'^/api/v1/security/sessions/[^/]+$', 'sessions.revoke'),
    ('GET', r'^/api/v1/approvals$', 'approvals.read'),
    ('POST', r'^/api/v1/approvals$', 'approvals.create'),
    ('POST', r'^/api/v1/approvals/[^/]+/decision$', 'approvals.decide'),
    ('GET', r'^/api/v1/neubox/overview$', 'neubox.read'),
    ('GET', r'^/api/v1/neubox/backups$', 'neubox.read'),
    ('GET', r'^/api/v1/neubox/events$', 'neubox.read'),
    ('POST', r'^/api/v1/neubox/sync$', 'neubox.sync'),
    ('POST', r'^/api/v1/neubox/backups/[^/]+/verify$', 'neubox.verify'),
    ('POST', r'^/api/v1/neubox/backups/[^/]+/restore-preparation$', 'neubox.restore_prepare'),
    ('POST', r'^/api/v1/neubox/schedules$', 'neubox.sync'),
)

_COMPILED = tuple((method, re.compile(pattern), permission) for method, pattern, permission in PERMISSION_RULES)

MUTATING_METHODS = {'POST', 'PUT', 'PATCH', 'DELETE'}


def required_permission(method, path):
    """Return (is_public, permission). A None permission means authenticated only.

    Unknown /api/v1 routes deliberately fall through to a deny result so a new
    route cannot become anonymously reachable by forgetting a declaration.
    """
    method = method.upper()
    normalized = path.rstrip('/') or '/'
    if (method, normalized) in PUBLIC_ROUTES:
        return True, None
    if any(normalized == prefix.rstrip('/') or normalized.startswith(prefix) for prefix in AUTH_ONLY_PREFIXES):
        return False, None
    for rule_method, pattern, permission in _COMPILED:
        if rule_method == method and pattern.match(normalized):
            return False, permission
    if normalized.startswith('/api/v1/'):
        return False, '__unmapped__'
    return False, None
