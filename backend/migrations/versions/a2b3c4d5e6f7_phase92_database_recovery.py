"""phase 9.2 database backup and recovery metadata

Revision ID: a2b3c4d5e6f7
Revises: 9d4e5f607182
Create Date: 2026-12-10 20:00:00.000000

"""
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = 'a2b3c4d5e6f7'
down_revision: str | Sequence[str] | None = '9d4e5f607182'
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        'database_backup_metadata',
        sa.Column('id', sa.Uuid(), nullable=False),
        sa.Column('artifact_id', sa.Uuid(), nullable=False),
        sa.Column('engine', sa.String(length=40), nullable=False),
        sa.Column('engine_version', sa.String(length=80), nullable=False),
        sa.Column('logical_database_name', sa.String(length=64), nullable=False),
        sa.Column('export_format', sa.String(length=80), nullable=False),
        sa.Column('consistency_method', sa.String(length=80), nullable=False),
        sa.Column('source_instance_sha256', sa.String(length=64), nullable=False),
        sa.Column('dump_size_bytes', sa.BigInteger(), nullable=False),
        sa.Column('dump_sha256', sa.String(length=64), nullable=False),
        sa.Column('dump_uncompressed_size_bytes', sa.BigInteger(), nullable=False),
        sa.Column('dump_uncompressed_sha256', sa.String(length=64), nullable=False),
        sa.Column('inventory_sha256', sa.String(length=64), nullable=False),
        sa.Column('tables', sa.Integer(), nullable=False),
        sa.Column('rows', sa.BigInteger(), nullable=False),
        sa.Column('objects', sa.JSON(), nullable=False),
        sa.Column('manifest_reference', sa.String(length=255), nullable=False),
        sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('(CURRENT_TIMESTAMP)'), nullable=False),
        sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.text('(CURRENT_TIMESTAMP)'), nullable=False),
        sa.Column('is_demo', sa.Boolean(), server_default=sa.false(), nullable=False),
        sa.CheckConstraint('tables >= 0', name='database_tables_nonnegative'),
        sa.CheckConstraint('rows >= 0', name='database_rows_nonnegative'),
        sa.CheckConstraint('dump_size_bytes >= 0', name='database_dump_size_nonnegative'),
        sa.ForeignKeyConstraint(['artifact_id'], ['backup_artifacts.id'], ondelete='RESTRICT'),
        sa.PrimaryKeyConstraint('id'),
        sa.UniqueConstraint('artifact_id', name='uq_database_backup_metadata_artifact'),
    )
    op.create_index('ix_database_backup_metadata_artifact_id', 'database_backup_metadata', ['artifact_id'])
    op.create_index('ix_database_backup_metadata_is_demo', 'database_backup_metadata', ['is_demo'])
    op.create_table(
        'database_recovery_metadata',
        sa.Column('id', sa.Uuid(), nullable=False),
        sa.Column('request_id', sa.Uuid(), nullable=False),
        sa.Column('destination_database', sa.String(length=64), nullable=False),
        sa.Column('destination_instance_sha256', sa.String(length=64), nullable=False),
        sa.Column('engine_version', sa.String(length=80), nullable=False),
        sa.Column('tables_restored', sa.Integer(), nullable=False),
        sa.Column('rows_restored', sa.BigInteger(), nullable=False),
        sa.Column('inventory_sha256', sa.String(length=64), nullable=True),
        sa.Column('functional_checks_passed', sa.Integer(), nullable=False),
        sa.Column('import_completed', sa.Boolean(), server_default=sa.false(), nullable=False),
        sa.Column('partial_database_retained', sa.Boolean(), server_default=sa.false(), nullable=False),
        sa.Column('report_reference', sa.String(length=255), nullable=True),
        sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('(CURRENT_TIMESTAMP)'), nullable=False),
        sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.text('(CURRENT_TIMESTAMP)'), nullable=False),
        sa.Column('is_demo', sa.Boolean(), server_default=sa.false(), nullable=False),
        sa.CheckConstraint('tables_restored >= 0', name='database_recovery_tables_nonnegative'),
        sa.CheckConstraint('rows_restored >= 0', name='database_recovery_rows_nonnegative'),
        sa.ForeignKeyConstraint(['request_id'], ['restore_requests.id'], ondelete='RESTRICT'),
        sa.PrimaryKeyConstraint('id'),
        sa.UniqueConstraint('request_id', name='uq_database_recovery_metadata_request'),
    )
    op.create_index('ix_database_recovery_metadata_request_id', 'database_recovery_metadata', ['request_id'])
    op.create_index('ix_database_recovery_metadata_is_demo', 'database_recovery_metadata', ['is_demo'])


def downgrade() -> None:
    op.drop_index('ix_database_recovery_metadata_is_demo', table_name='database_recovery_metadata')
    op.drop_index('ix_database_recovery_metadata_request_id', table_name='database_recovery_metadata')
    op.drop_table('database_recovery_metadata')
    op.drop_index('ix_database_backup_metadata_is_demo', table_name='database_backup_metadata')
    op.drop_index('ix_database_backup_metadata_artifact_id', table_name='database_backup_metadata')
    op.drop_table('database_backup_metadata')
