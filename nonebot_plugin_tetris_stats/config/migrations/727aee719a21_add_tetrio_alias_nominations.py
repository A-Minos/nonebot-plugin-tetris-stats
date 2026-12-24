"""add pending TETR.IO alias nominations"""

import sqlalchemy as sa
from alembic import op

revision: str = '727aee719a21'
down_revision: str = 'd4e6a8b2c9f1'
branch_labels: None = None
depends_on: None = None


def upgrade(name: str = '') -> None:
    if name:
        return
    op.create_table(
        'nb_t_io_alias_nomination',
        sa.Column('id', sa.Integer(), nullable=False),
        sa.Column('alias', sa.Text(), nullable=False),
        sa.Column('uid', sa.String(24), nullable=False),
        sa.PrimaryKeyConstraint('id', name=op.f('pk_nb_t_io_alias_nomination')),
        sa.UniqueConstraint('alias', name=op.f('uq_nb_t_io_alias_nomination_alias')),
        sqlite_autoincrement=True,
        info={'bind_key': 'nonebot_plugin_tetris_stats'},
    )


def downgrade(name: str = '') -> None:
    if name:
        return
    op.drop_table('nb_t_io_alias_nomination')
