# ruff: noqa: S101

from importlib import import_module

from alembic.migration import MigrationContext
from alembic.operations import Operations
from sqlalchemy import create_engine, inspect


def test_group_migration_creates_and_drops_group_tables() -> None:
    revision = import_module('nonebot_plugin_tetris_stats.config.migrations.e77e2f54ce9b_add_tetrio_player_groups')
    with create_engine('sqlite://').begin() as connection:
        context = MigrationContext.configure(connection)
        with Operations.context(context):
            revision.upgrade()
            tables = inspect(connection)
            assert set(tables.get_table_names()) == {'nb_t_io_group', 'nb_t_io_group_member'}
            assert set(tables.get_pk_constraint('nb_t_io_group_member')['constrained_columns']) == {'name', 'uid'}
            assert tables.get_foreign_keys('nb_t_io_group_member')[0]['options']['ondelete'] == 'CASCADE'
            revision.downgrade()
            assert not inspect(connection).get_table_names()
