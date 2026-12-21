"""phase 8.3 operational automation

Revision ID: 8c3d4e5f6071
Revises: 7b2c3d4e5f60
Create Date: 2026-12-10 10:00:00.000000

"""
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = '8c3d4e5f6071'
down_revision: str | Sequence[str] | None = '7b2c3d4e5f60'
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

SCHEDULE_EXECUTION_MODE = sa.Enum(
    'SIMULATED', 'LOCAL_LAB', 'REAL',
    name='schedule_execution_mode_enum', native_enum=False, length=32,
)


def upgrade() -> None:
    with op.batch_alter_table('backup_schedules', schema=None) as batch_op:
        batch_op.add_column(
            sa.Column(
                'execution_mode',
                SCHEDULE_EXECUTION_MODE,
                server_default='SIMULATED',
                nullable=False,
            )
        )


def downgrade() -> None:
    with op.batch_alter_table('backup_schedules', schema=None) as batch_op:
        batch_op.drop_column('execution_mode')
