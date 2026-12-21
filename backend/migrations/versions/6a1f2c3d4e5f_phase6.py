"""phase 6 automation and monitoring

Revision ID: 6a1f2c3d4e5f
Revises: 874272c58c9c
Create Date: 2026-12-07 16:00:00.000000

"""
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = '6a1f2c3d4e5f'
down_revision: str | Sequence[str] | None = '874272c58c9c'
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        'backup_schedules',
        sa.Column('system_id', sa.Uuid(), nullable=False),
        sa.Column('policy_id', sa.Uuid(), nullable=True),
        sa.Column('name', sa.String(length=160), nullable=False),
        sa.Column('kind', sa.Enum('DAILY', 'WEEKLY', 'MONTHLY', 'INTERVAL', 'MANUAL', name='schedule_kind_enum', native_enum=False, length=32), nullable=False),
        sa.Column('timezone', sa.String(length=64), nullable=False),
        sa.Column('local_time', sa.String(length=5), nullable=True),
        sa.Column('weekday', sa.Integer(), nullable=True),
        sa.Column('day_of_month', sa.Integer(), nullable=True),
        sa.Column('interval_minutes', sa.Integer(), nullable=True),
        sa.Column('task_type', sa.Enum('BACKUP_FULL', 'BACKUP_FILES', 'BACKUP_DATABASE', 'DETECT_CHANGES', 'DOWNLOAD_BACKUP', 'VERIFY_BACKUP', 'RECONCILE_STORAGE', 'CAPACITY_CHECK', 'RETENTION_SIMULATION', 'COPY_TO_SECONDARY', 'AGENT_CHECK', name='automation_task_type_enum', native_enum=False, length=32), nullable=False),
        sa.Column('priority', sa.Integer(), nullable=False),
        sa.Column('enabled', sa.Boolean(), nullable=False),
        sa.Column('next_run_at', sa.DateTime(timezone=True), nullable=True),
        sa.Column('last_run_at', sa.DateTime(timezone=True), nullable=True),
        sa.Column('max_attempts', sa.Integer(), nullable=False),
        sa.Column('retry_backoff_seconds', sa.Integer(), nullable=False),
        sa.Column('catch_up_grace_minutes', sa.Integer(), nullable=False),
        sa.Column('id', sa.Uuid(), nullable=False),
        sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('(CURRENT_TIMESTAMP)'), nullable=False),
        sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.text('(CURRENT_TIMESTAMP)'), nullable=False),
        sa.Column('is_demo', sa.Boolean(), server_default=sa.false(), nullable=False),
        sa.CheckConstraint('catch_up_grace_minutes >= 0 AND catch_up_grace_minutes <= 10080', name=op.f('ck_backup_schedules_catch_up_grace_range')),
        sa.CheckConstraint('interval_minutes IS NULL OR interval_minutes > 0', name=op.f('ck_backup_schedules_interval_positive')),
        sa.CheckConstraint('max_attempts >= 1 AND max_attempts <= 10', name=op.f('ck_backup_schedules_max_attempts_range')),
        sa.CheckConstraint('priority >= 0 AND priority <= 100', name=op.f('ck_backup_schedules_priority_range')),
        sa.CheckConstraint('retry_backoff_seconds >= 0 AND retry_backoff_seconds <= 86400', name=op.f('ck_backup_schedules_retry_backoff_range')),
        sa.ForeignKeyConstraint(['policy_id'], ['backup_policies.id'], name=op.f('fk_backup_schedules_policy_id_backup_policies'), ondelete='RESTRICT'),
        sa.ForeignKeyConstraint(['system_id'], ['systems.id'], name=op.f('fk_backup_schedules_system_id_systems'), ondelete='RESTRICT'),
        sa.PrimaryKeyConstraint('id', name=op.f('pk_backup_schedules')),
        sa.UniqueConstraint('system_id', 'name', name='uq_backup_schedules_system_name'),
    )
    with op.batch_alter_table('backup_schedules', schema=None) as batch_op:
        batch_op.create_index(batch_op.f('ix_backup_schedules_is_demo'), ['is_demo'], unique=False)
        batch_op.create_index(batch_op.f('ix_backup_schedules_policy_id'), ['policy_id'], unique=False)
        batch_op.create_index(batch_op.f('ix_backup_schedules_system_id'), ['system_id'], unique=False)
        batch_op.create_index('ix_backup_schedules_enabled', ['enabled'], unique=False)
        batch_op.create_index('ix_backup_schedules_next_run_at', ['next_run_at'], unique=False)

    op.create_table(
        'schedule_occurrences',
        sa.Column('schedule_id', sa.Uuid(), nullable=False),
        sa.Column('scheduled_for', sa.DateTime(timezone=True), nullable=False),
        sa.Column('status', sa.Enum('PENDING', 'QUEUED', 'RUNNING', 'COMPLETED', 'FAILED', 'SKIPPED', 'MISSED', 'CANCELLED', name='schedule_occurrence_status_enum', native_enum=False, length=32), nullable=False),
        sa.Column('dedupe_key', sa.String(length=160), nullable=False),
        sa.Column('attempt_count', sa.Integer(), nullable=False),
        sa.Column('recovered', sa.Boolean(), server_default=sa.false(), nullable=False),
        sa.Column('failure_code', sa.String(length=80), nullable=True),
        sa.Column('result', sa.String(length=500), nullable=True),
        sa.Column('queued_at', sa.DateTime(timezone=True), nullable=True),
        sa.Column('started_at', sa.DateTime(timezone=True), nullable=True),
        sa.Column('finished_at', sa.DateTime(timezone=True), nullable=True),
        sa.Column('id', sa.Uuid(), nullable=False),
        sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('(CURRENT_TIMESTAMP)'), nullable=False),
        sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.text('(CURRENT_TIMESTAMP)'), nullable=False),
        sa.Column('is_demo', sa.Boolean(), server_default=sa.false(), nullable=False),
        sa.CheckConstraint('attempt_count >= 0', name=op.f('ck_schedule_occurrences_attempt_count_nonnegative')),
        sa.ForeignKeyConstraint(['schedule_id'], ['backup_schedules.id'], name=op.f('fk_schedule_occurrences_schedule_id_backup_schedules'), ondelete='RESTRICT'),
        sa.PrimaryKeyConstraint('id', name=op.f('pk_schedule_occurrences')),
        sa.UniqueConstraint('dedupe_key', name='uq_schedule_occurrences_dedupe_key'),
        sa.UniqueConstraint('schedule_id', 'scheduled_for', name='uq_schedule_occurrences_schedule_scheduled_for'),
    )
    with op.batch_alter_table('schedule_occurrences', schema=None) as batch_op:
        batch_op.create_index(batch_op.f('ix_schedule_occurrences_is_demo'), ['is_demo'], unique=False)
        batch_op.create_index(batch_op.f('ix_schedule_occurrences_schedule_id'), ['schedule_id'], unique=False)
        batch_op.create_index('ix_schedule_occurrences_status', ['status'], unique=False)
        batch_op.create_index('ix_schedule_occurrences_scheduled_for', ['scheduled_for'], unique=False)

    op.create_table(
        'job_queue_items',
        sa.Column('occurrence_id', sa.Uuid(), nullable=True),
        sa.Column('system_id', sa.Uuid(), nullable=True),
        sa.Column('backup_job_id', sa.Uuid(), nullable=True),
        sa.Column('task_type', sa.Enum('BACKUP_FULL', 'BACKUP_FILES', 'BACKUP_DATABASE', 'DETECT_CHANGES', 'DOWNLOAD_BACKUP', 'VERIFY_BACKUP', 'RECONCILE_STORAGE', 'CAPACITY_CHECK', 'RETENTION_SIMULATION', 'COPY_TO_SECONDARY', 'AGENT_CHECK', name='queue_task_type_enum', native_enum=False, length=32), nullable=False),
        sa.Column('status', sa.Enum('QUEUED', 'RUNNING', 'COMPLETED', 'FAILED', 'CANCELLED', 'DEAD_LETTER', name='queue_job_status_enum', native_enum=False, length=32), nullable=False),
        sa.Column('priority', sa.Integer(), nullable=False),
        sa.Column('idempotency_key', sa.String(length=160), nullable=False),
        sa.Column('available_at', sa.DateTime(timezone=True), nullable=False),
        sa.Column('attempts', sa.Integer(), nullable=False),
        sa.Column('max_attempts', sa.Integer(), nullable=False),
        sa.Column('retry_base_seconds', sa.Integer(), server_default='60', nullable=False),
        sa.Column('retry_cap_seconds', sa.Integer(), server_default='3600', nullable=False),
        sa.Column('lease_token', sa.String(length=64), nullable=True),
        sa.Column('lease_expires_at', sa.DateTime(timezone=True), nullable=True),
        sa.Column('heartbeat_at', sa.DateTime(timezone=True), nullable=True),
        sa.Column('recovery_count', sa.Integer(), nullable=False),
        sa.Column('last_error_code', sa.String(length=80), nullable=True),
        sa.Column('last_error', sa.String(length=500), nullable=True),
        sa.Column('result', sa.String(length=500), nullable=True),
        sa.Column('payload', sa.JSON(), nullable=False),
        sa.Column('is_simulated', sa.Boolean(), server_default=sa.true(), nullable=False),
        sa.Column('real_operations_blocked', sa.Boolean(), server_default=sa.true(), nullable=False),
        sa.Column('started_at', sa.DateTime(timezone=True), nullable=True),
        sa.Column('finished_at', sa.DateTime(timezone=True), nullable=True),
        sa.Column('id', sa.Uuid(), nullable=False),
        sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('(CURRENT_TIMESTAMP)'), nullable=False),
        sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.text('(CURRENT_TIMESTAMP)'), nullable=False),
        sa.Column('is_demo', sa.Boolean(), server_default=sa.false(), nullable=False),
        sa.CheckConstraint('attempts >= 0', name=op.f('ck_job_queue_items_attempts_nonnegative')),
        sa.CheckConstraint('max_attempts >= 1 AND max_attempts <= 10', name=op.f('ck_job_queue_items_max_attempts_range')),
        sa.CheckConstraint('priority >= 0 AND priority <= 100', name=op.f('ck_job_queue_items_priority_range')),
        sa.CheckConstraint('recovery_count >= 0', name=op.f('ck_job_queue_items_recovery_count_nonnegative')),
        sa.ForeignKeyConstraint(['backup_job_id'], ['backup_jobs.id'], name=op.f('fk_job_queue_items_backup_job_id_backup_jobs'), ondelete='RESTRICT'),
        sa.ForeignKeyConstraint(['occurrence_id'], ['schedule_occurrences.id'], name=op.f('fk_job_queue_items_occurrence_id_schedule_occurrences'), ondelete='RESTRICT'),
        sa.ForeignKeyConstraint(['system_id'], ['systems.id'], name=op.f('fk_job_queue_items_system_id_systems'), ondelete='RESTRICT'),
        sa.PrimaryKeyConstraint('id', name=op.f('pk_job_queue_items')),
        sa.UniqueConstraint('idempotency_key', name='uq_job_queue_items_idempotency_key'),
    )
    with op.batch_alter_table('job_queue_items', schema=None) as batch_op:
        batch_op.create_index(batch_op.f('ix_job_queue_items_backup_job_id'), ['backup_job_id'], unique=False)
        batch_op.create_index(batch_op.f('ix_job_queue_items_is_demo'), ['is_demo'], unique=False)
        batch_op.create_index(batch_op.f('ix_job_queue_items_occurrence_id'), ['occurrence_id'], unique=True)
        batch_op.create_index(batch_op.f('ix_job_queue_items_system_id'), ['system_id'], unique=False)
        batch_op.create_index('ix_job_queue_items_status', ['status'], unique=False)
        batch_op.create_index('ix_job_queue_items_available_at', ['available_at'], unique=False)

    op.create_table(
        'component_health_snapshots',
        sa.Column('component', sa.Enum('API', 'DATABASE', 'SCHEDULER', 'QUEUE', 'BACKUP_ENGINE', 'TRANSFER_ENGINE', 'VERIFICATION_ENGINE', 'RESTORE_ENGINE', 'PRIMARY_STORAGE', 'SECONDARY_STORAGE', 'AGENT', 'NEUBOX', 'RESTORE_VERIFICATION', name='component_kind_enum', native_enum=False, length=32), nullable=False),
        sa.Column('status', sa.Enum('HEALTHY', 'DEGRADED', 'UNAVAILABLE', 'UNKNOWN', 'DISABLED', 'SIMULATED', name='component_health_enum', native_enum=False, length=32), nullable=False),
        sa.Column('source', sa.String(length=80), nullable=False),
        sa.Column('reason', sa.String(length=500), nullable=False),
        sa.Column('latency_ms', sa.Integer(), nullable=True),
        sa.Column('simulated', sa.Boolean(), server_default=sa.true(), nullable=False),
        sa.Column('checked_at', sa.DateTime(timezone=True), nullable=False),
        sa.Column('details', sa.JSON(), nullable=False),
        sa.Column('id', sa.Uuid(), nullable=False),
        sa.PrimaryKeyConstraint('id', name=op.f('pk_component_health_snapshots')),
    )
    with op.batch_alter_table('component_health_snapshots', schema=None) as batch_op:
        batch_op.create_index('ix_component_health_snapshots_component', ['component'], unique=False)
        batch_op.create_index('ix_component_health_snapshots_checked_at', ['checked_at'], unique=False)

    op.create_table(
        'notifications',
        sa.Column('alert_id', sa.Uuid(), nullable=True),
        sa.Column('severity', sa.Enum('INFO', 'LOW', 'MEDIUM', 'HIGH', 'CRITICAL', name='notification_severity_enum', native_enum=False, length=32), nullable=False),
        sa.Column('status', sa.Enum('UNREAD', 'READ', name='notification_status_enum', native_enum=False, length=32), nullable=False),
        sa.Column('title', sa.String(length=200), nullable=False),
        sa.Column('message', sa.Text(), nullable=False),
        sa.Column('channel', sa.String(length=40), nullable=False),
        sa.Column('delivery_status', sa.String(length=40), nullable=False),
        sa.Column('read_at', sa.DateTime(timezone=True), nullable=True),
        sa.Column('id', sa.Uuid(), nullable=False),
        sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('(CURRENT_TIMESTAMP)'), nullable=False),
        sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.text('(CURRENT_TIMESTAMP)'), nullable=False),
        sa.Column('is_demo', sa.Boolean(), server_default=sa.false(), nullable=False),
        sa.ForeignKeyConstraint(['alert_id'], ['alerts.id'], name=op.f('fk_notifications_alert_id_alerts'), ondelete='RESTRICT'),
        sa.PrimaryKeyConstraint('id', name=op.f('pk_notifications')),
    )
    with op.batch_alter_table('notifications', schema=None) as batch_op:
        batch_op.create_index(batch_op.f('ix_notifications_alert_id'), ['alert_id'], unique=False)
        batch_op.create_index(batch_op.f('ix_notifications_is_demo'), ['is_demo'], unique=False)
        batch_op.create_index('ix_notifications_status', ['status'], unique=False)
        batch_op.create_index('ix_notifications_created_at', ['created_at'], unique=False)


def downgrade() -> None:
    with op.batch_alter_table('notifications', schema=None) as batch_op:
        batch_op.drop_index('ix_notifications_created_at')
        batch_op.drop_index('ix_notifications_status')
        batch_op.drop_index(batch_op.f('ix_notifications_is_demo'))
        batch_op.drop_index(batch_op.f('ix_notifications_alert_id'))
    op.drop_table('notifications')

    with op.batch_alter_table('component_health_snapshots', schema=None) as batch_op:
        batch_op.drop_index('ix_component_health_snapshots_checked_at')
        batch_op.drop_index('ix_component_health_snapshots_component')
    op.drop_table('component_health_snapshots')

    with op.batch_alter_table('job_queue_items', schema=None) as batch_op:
        batch_op.drop_index('ix_job_queue_items_available_at')
        batch_op.drop_index('ix_job_queue_items_status')
        batch_op.drop_index(batch_op.f('ix_job_queue_items_system_id'))
        batch_op.drop_index(batch_op.f('ix_job_queue_items_occurrence_id'))
        batch_op.drop_index(batch_op.f('ix_job_queue_items_is_demo'))
        batch_op.drop_index(batch_op.f('ix_job_queue_items_backup_job_id'))
    op.drop_table('job_queue_items')

    with op.batch_alter_table('schedule_occurrences', schema=None) as batch_op:
        batch_op.drop_index('ix_schedule_occurrences_scheduled_for')
        batch_op.drop_index('ix_schedule_occurrences_status')
        batch_op.drop_index(batch_op.f('ix_schedule_occurrences_schedule_id'))
        batch_op.drop_index(batch_op.f('ix_schedule_occurrences_is_demo'))
    op.drop_table('schedule_occurrences')

    with op.batch_alter_table('backup_schedules', schema=None) as batch_op:
        batch_op.drop_index('ix_backup_schedules_next_run_at')
        batch_op.drop_index('ix_backup_schedules_enabled')
        batch_op.drop_index(batch_op.f('ix_backup_schedules_system_id'))
        batch_op.drop_index(batch_op.f('ix_backup_schedules_policy_id'))
        batch_op.drop_index(batch_op.f('ix_backup_schedules_is_demo'))
    op.drop_table('backup_schedules')
