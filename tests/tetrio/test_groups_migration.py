# ruff: noqa: S101

from importlib import import_module

from alembic.migration import MigrationContext
from alembic.operations import Operations
from sqlalchemy import Text, create_engine, inspect


def test_group_migration_creates_and_drops_group_tables() -> None:
    revision = import_module('nonebot_plugin_tetris_stats.config.migrations.e77e2f54ce9b_add_tetrio_player_groups')
    with create_engine('sqlite://').begin() as connection:
        connection.exec_driver_sql('PRAGMA foreign_keys=ON')
        context = MigrationContext.configure(connection)
        with Operations.context(context):
            revision.upgrade()
            tables = inspect(connection)
            assert set(tables.get_table_names()) == {'nb_t_io_group', 'nb_t_io_group_member'}
            assert set(tables.get_pk_constraint('nb_t_io_group_member')['constrained_columns']) == {'name', 'uid'}
            for table in ('nb_t_io_group', 'nb_t_io_group_member'):
                name_column = next(column for column in tables.get_columns(table) if column['name'] == 'name')
                assert isinstance(name_column['type'], Text)
            name = 'x' * 65
            connection.exec_driver_sql('INSERT INTO nb_t_io_group (name) VALUES (?)', (name,))
            connection.exec_driver_sql(
                "INSERT INTO nb_t_io_group_member (name, uid) VALUES (?, '123456789abcdef012345678')", (name,)
            )
            connection.exec_driver_sql('DELETE FROM nb_t_io_group WHERE name = ?', (name,))
            assert connection.exec_driver_sql('SELECT uid FROM nb_t_io_group_member').first() is None
            revision.downgrade()
            assert not inspect(connection).get_table_names()
