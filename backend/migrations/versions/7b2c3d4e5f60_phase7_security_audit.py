"""phase 7 security and audit

Revision ID: 7b2c3d4e5f60
Revises: 6a1f2c3d4e5f
Create Date: 2026-12-08 10:00:00.000000

"""
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = '7b2c3d4e5f60'
down_revision: str | Sequence[str] | None = '6a1f2c3d4e5f'
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

USER_STATUS = sa.Enum(
    'ACTIVE', 'DISABLED', 'LOCKED', 'PENDING_PASSWORD_CHANGE',
    name='user_status_enum', native_enum=False, length=32,
)
SESSION_STATUS = sa.Enum(
    'ACTIVE', 'REVOKED', 'EXPIRED',
    name='session_status_enum', native_enum=False, length=32,
)
APPROVAL_STATUS = sa.Enum(
    'PENDING', 'APPROVED', 'REJECTED', 'EXPIRED', 'CANCELLED',
    name='approval_status_enum', native_enum=False, length=32,
)
APPROVAL_DECISION = sa.Enum(
    'APPROVE', 'REJECT',
    name='approval_decision_enum', native_enum=False, length=32,
)
SENSITIVE_OPERATION = sa.Enum(
    'RESTORE_REAL', 'DELETE_BACKUP', 'REMOTE_CLEANUP', 'RETENTION_EXECUTE',
    'REPLICATE_REAL', 'NEUBOX_CONNECT', 'EXECUTE_COMMAND', 'MODIFY_CREDENTIALS',
    'ENABLE_REAL_ENGINE',
    name='sensitive_operation_enum', native_enum=False, length=32,
)


def upgrade() -> None:
    op.create_table(
        'roles',
        sa.Column('name', sa.String(length=32), nullable=False),
        sa.Column('description', sa.String(length=200), nullable=False),
        sa.Column('is_system', sa.Boolean(), server_default=sa.true(), nullable=False),
        sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('(CURRENT_TIMESTAMP)'), nullable=False),
        sa.Column('id', sa.Uuid(), nullable=False),
        sa.PrimaryKeyConstraint('id', name=op.f('pk_roles')),
        sa.UniqueConstraint('name', name='uq_roles_name'),
    )
    op.create_table(
        'permissions',
        sa.Column('code', sa.String(length=80), nullable=False),
        sa.Column('description', sa.String(length=200), nullable=False),
        sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('(CURRENT_TIMESTAMP)'), nullable=False),
        sa.Column('id', sa.Uuid(), nullable=False),
        sa.PrimaryKeyConstraint('id', name=op.f('pk_permissions')),
        sa.UniqueConstraint('code', name='uq_permissions_code'),
    )
    op.create_table(
        'users',
        sa.Column('name', sa.String(length=160), nullable=False),
        sa.Column('username', sa.String(length=64), nullable=False),
        sa.Column('email', sa.String(length=254), nullable=True),
        sa.Column('password_hash', sa.String(length=255), nullable=False),
        sa.Column('status', USER_STATUS, nullable=False),
        sa.Column('security_version', sa.Integer(), nullable=False),
        sa.Column('failed_login_count', sa.Integer(), nullable=False),
        sa.Column('locked_until', sa.DateTime(timezone=True), nullable=True),
        sa.Column('last_login_at', sa.DateTime(timezone=True), nullable=True),
        sa.Column('password_changed_at', sa.DateTime(timezone=True), nullable=True),
        sa.Column('must_change_password', sa.Boolean(), server_default=sa.false(), nullable=False),
        sa.Column('id', sa.Uuid(), nullable=False),
        sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('(CURRENT_TIMESTAMP)'), nullable=False),
        sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.text('(CURRENT_TIMESTAMP)'), nullable=False),
        sa.Column('is_demo', sa.Boolean(), server_default=sa.false(), nullable=False),
        sa.CheckConstraint('security_version >= 1', name=op.f('ck_users_security_version_positive')),
        sa.CheckConstraint('failed_login_count >= 0', name=op.f('ck_users_failed_login_count_nonnegative')),
        sa.PrimaryKeyConstraint('id', name=op.f('pk_users')),
        sa.UniqueConstraint('email', name='uq_users_email'),
        sa.UniqueConstraint('username', name='uq_users_username'),
    )
    with op.batch_alter_table('users', schema=None) as batch_op:
        batch_op.create_index(batch_op.f('ix_users_is_demo'), ['is_demo'], unique=False)
        batch_op.create_index('ix_users_status', ['status'], unique=False)

    op.create_table(
        'user_roles',
        sa.Column('user_id', sa.Uuid(), nullable=False),
        sa.Column('role_id', sa.Uuid(), nullable=False),
        sa.Column('assigned_at', sa.DateTime(timezone=True), server_default=sa.text('(CURRENT_TIMESTAMP)'), nullable=False),
        sa.ForeignKeyConstraint(['user_id'], ['users.id'], name=op.f('fk_user_roles_user_id_users'), ondelete='CASCADE'),
        sa.ForeignKeyConstraint(['role_id'], ['roles.id'], name=op.f('fk_user_roles_role_id_roles'), ondelete='CASCADE'),
        sa.PrimaryKeyConstraint('user_id', 'role_id', name=op.f('pk_user_roles')),
    )
    op.create_table(
        'role_permissions',
        sa.Column('role_id', sa.Uuid(), nullable=False),
        sa.Column('permission_id', sa.Uuid(), nullable=False),
        sa.ForeignKeyConstraint(['permission_id'], ['permissions.id'], name=op.f('fk_role_permissions_permission_id_permissions'), ondelete='CASCADE'),
        sa.ForeignKeyConstraint(['role_id'], ['roles.id'], name=op.f('fk_role_permissions_role_id_roles'), ondelete='CASCADE'),
        sa.PrimaryKeyConstraint('role_id', 'permission_id', name=op.f('pk_role_permissions')),
    )
    op.create_table(
        'auth_sessions',
        sa.Column('user_id', sa.Uuid(), nullable=False),
        sa.Column('token_hash', sa.String(length=64), nullable=False),
        sa.Column('csrf_hash', sa.String(length=64), nullable=False),
        sa.Column('status', SESSION_STATUS, nullable=False),
        sa.Column('security_version', sa.Integer(), nullable=False),
        sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('(CURRENT_TIMESTAMP)'), nullable=False),
        sa.Column('last_seen_at', sa.DateTime(timezone=True), server_default=sa.text('(CURRENT_TIMESTAMP)'), nullable=False),
        sa.Column('expires_at', sa.DateTime(timezone=True), nullable=False),
        sa.Column('idle_expires_at', sa.DateTime(timezone=True), nullable=False),
        sa.Column('revoked_at', sa.DateTime(timezone=True), nullable=True),
        sa.Column('revoke_reason', sa.String(length=120), nullable=True),
        sa.Column('id', sa.Uuid(), nullable=False),
        sa.CheckConstraint('security_version >= 1', name=op.f('ck_auth_sessions_security_version_positive')),
        sa.ForeignKeyConstraint(['user_id'], ['users.id'], name=op.f('fk_auth_sessions_user_id_users'), ondelete='CASCADE'),
        sa.PrimaryKeyConstraint('id', name=op.f('pk_auth_sessions')),
        sa.UniqueConstraint('token_hash', name='uq_auth_sessions_token_hash'),
    )
    with op.batch_alter_table('auth_sessions', schema=None) as batch_op:
        batch_op.create_index('ix_auth_sessions_user_id', ['user_id'], unique=False)
        batch_op.create_index('ix_auth_sessions_status', ['status'], unique=False)
        batch_op.create_index('ix_auth_sessions_expires_at', ['expires_at'], unique=False)

    op.create_table(
        'auth_attempts',
        sa.Column('user_id', sa.Uuid(), nullable=True),
        sa.Column('username', sa.String(length=64), nullable=False),
        sa.Column('succeeded', sa.Boolean(), server_default=sa.false(), nullable=False),
        sa.Column('reason', sa.String(length=80), nullable=True),
        sa.Column('attempted_at', sa.DateTime(timezone=True), server_default=sa.text('(CURRENT_TIMESTAMP)'), nullable=False),
        sa.Column('request_id', sa.String(length=64), nullable=True),
        sa.Column('id', sa.Uuid(), nullable=False),
        sa.ForeignKeyConstraint(['user_id'], ['users.id'], name=op.f('fk_auth_attempts_user_id_users'), ondelete='SET NULL'),
        sa.PrimaryKeyConstraint('id', name=op.f('pk_auth_attempts')),
    )
    with op.batch_alter_table('auth_attempts', schema=None) as batch_op:
        batch_op.create_index('ix_auth_attempts_username', ['username'], unique=False)
        batch_op.create_index('ix_auth_attempts_attempted_at', ['attempted_at'], unique=False)

    op.create_table(
        'approval_requests',
        sa.Column('requester_id', sa.Uuid(), nullable=False),
        sa.Column('approver_id', sa.Uuid(), nullable=True),
        sa.Column('operation', SENSITIVE_OPERATION, nullable=False),
        sa.Column('resource_type', sa.String(length=80), nullable=False),
        sa.Column('resource_id', sa.String(length=64), nullable=True),
        sa.Column('reason', sa.String(length=300), nullable=False),
        sa.Column('status', APPROVAL_STATUS, nullable=False),
        sa.Column('decision', APPROVAL_DECISION, nullable=True),
        sa.Column('decision_reason', sa.String(length=300), nullable=True),
        sa.Column('decided_at', sa.DateTime(timezone=True), nullable=True),
        sa.Column('expires_at', sa.DateTime(timezone=True), nullable=False),
        sa.Column('id', sa.Uuid(), nullable=False),
        sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('(CURRENT_TIMESTAMP)'), nullable=False),
        sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.text('(CURRENT_TIMESTAMP)'), nullable=False),
        sa.Column('is_demo', sa.Boolean(), server_default=sa.false(), nullable=False),
        sa.CheckConstraint('length(reason) >= 5', name=op.f('ck_approval_requests_reason_minimum')),
        sa.ForeignKeyConstraint(['requester_id'], ['users.id'], name=op.f('fk_approval_requests_requester_id_users'), ondelete='RESTRICT'),
        sa.ForeignKeyConstraint(['approver_id'], ['users.id'], name=op.f('fk_approval_requests_approver_id_users'), ondelete='RESTRICT'),
        sa.PrimaryKeyConstraint('id', name=op.f('pk_approval_requests')),
    )
    with op.batch_alter_table('approval_requests', schema=None) as batch_op:
        batch_op.create_index('ix_approval_requests_status', ['status'], unique=False)
        batch_op.create_index('ix_approval_requests_requester_id', ['requester_id'], unique=False)
        batch_op.create_index('ix_approval_requests_expires_at', ['expires_at'], unique=False)
        batch_op.create_index(batch_op.f('ix_approval_requests_is_demo'), ['is_demo'], unique=False)

    with op.batch_alter_table('audit_events', schema=None) as batch_op:
        batch_op.add_column(sa.Column('actor_user_id', sa.Uuid(), nullable=True))
        batch_op.add_column(sa.Column('reason', sa.String(length=300), nullable=True))
        batch_op.create_foreign_key(
            batch_op.f('fk_audit_events_actor_user_id_users'), 'users',
            ['actor_user_id'], ['id'], ondelete='SET NULL',
        )
        batch_op.create_index('ix_audit_events_actor_user_id', ['actor_user_id'], unique=False)


def downgrade() -> None:
    with op.batch_alter_table('audit_events', schema=None) as batch_op:
        batch_op.drop_index('ix_audit_events_actor_user_id')
        batch_op.drop_constraint(batch_op.f('fk_audit_events_actor_user_id_users'), type_='foreignkey')
        batch_op.drop_column('reason')
        batch_op.drop_column('actor_user_id')

    with op.batch_alter_table('approval_requests', schema=None) as batch_op:
        batch_op.drop_index(batch_op.f('ix_approval_requests_is_demo'))
        batch_op.drop_index('ix_approval_requests_expires_at')
        batch_op.drop_index('ix_approval_requests_requester_id')
        batch_op.drop_index('ix_approval_requests_status')
    op.drop_table('approval_requests')

    with op.batch_alter_table('auth_attempts', schema=None) as batch_op:
        batch_op.drop_index('ix_auth_attempts_attempted_at')
        batch_op.drop_index('ix_auth_attempts_username')
    op.drop_table('auth_attempts')

    with op.batch_alter_table('auth_sessions', schema=None) as batch_op:
        batch_op.drop_index('ix_auth_sessions_expires_at')
        batch_op.drop_index('ix_auth_sessions_status')
        batch_op.drop_index('ix_auth_sessions_user_id')
    op.drop_table('auth_sessions')

    op.drop_table('role_permissions')
    op.drop_table('user_roles')

    with op.batch_alter_table('users', schema=None) as batch_op:
        batch_op.drop_index('ix_users_status')
        batch_op.drop_index(batch_op.f('ix_users_is_demo'))
    op.drop_table('users')
    op.drop_table('permissions')
    op.drop_table('roles')
