"""phase 9.1 file recovery metadata

Revision ID: 9d4e5f607182
Revises: 8c3d4e5f6071
Create Date: 2026-12-10 18:00:00.000000

"""
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = '9d4e5f607182'
down_revision: str | Sequence[str] | None = '8c3d4e5f6071'
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    with op.batch_alter_table('restore_requests', schema=None) as batch_op:
        batch_op.add_column(sa.Column('started_at', sa.DateTime(timezone=True), nullable=True))
        batch_op.add_column(sa.Column('failure_code', sa.String(length=80), nullable=True))
        batch_op.add_column(
            sa.Column('files_restored', sa.Integer(), server_default='0', nullable=False)
        )
        batch_op.add_column(
            sa.Column('bytes_restored', sa.BigInteger(), server_default='0', nullable=False)
        )
        batch_op.add_column(
            sa.Column('provenance', sa.String(length=40), server_default='SIMULATED', nullable=False)
        )


def downgrade() -> None:
    with op.batch_alter_table('restore_requests', schema=None) as batch_op:
        batch_op.drop_column('provenance')
        batch_op.drop_column('bytes_restored')
        batch_op.drop_column('files_restored')
        batch_op.drop_column('failure_code')
        batch_op.drop_column('started_at')
