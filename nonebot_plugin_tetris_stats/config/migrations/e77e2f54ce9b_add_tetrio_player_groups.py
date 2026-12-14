"""add TETR.IO player groups

迁移 ID: e77e2f54ce9b
父迁移: d4e6a8b2c9f1

"""

import sqlalchemy as sa
from alembic import op

revision: str = 'e77e2f54ce9b'
down_revision: str = 'd4e6a8b2c9f1'
branch_labels: None = None
depends_on: None = None


def upgrade(name: str = '') -> None:
    if name:
        return
    op.create_table(
        'nb_t_io_group',
        sa.Column('name', sa.String(64), primary_key=True),
    )
    op.create_table(
        'nb_t_io_group_member',
        sa.Column('name', sa.String(64), sa.ForeignKey('nb_t_io_group.name', ondelete='CASCADE'), primary_key=True),
        sa.Column('uid', sa.String(24), primary_key=True),
    )


def downgrade(name: str = '') -> None:
    if name:
        return
    op.drop_table('nb_t_io_group_member')
    op.drop_table('nb_t_io_group')
