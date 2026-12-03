import os
from collections.abc import AsyncIterator
from unittest.mock import AsyncMock

import nonebot
import pytest
from nonebot.adapters.onebot.v11 import Adapter as OnebotV11Adapter
from nonebot.adapters.satori import Adapter as SatoriAdapter
from nonebug import NONEBOT_INIT_KWARGS, NONEBOT_START_LIFESPAN  # type: ignore[import-untyped]

os.environ['ENVIRONMENT'] = 'test'


def pytest_configure(config: pytest.Config) -> None:
    config.stash[NONEBOT_INIT_KWARGS] = {
        'driver': '~fastapi+~aiohttp',
        'log_level': 'DEBUG',
        'sqlalchemy_database_url': 'sqlite+aiosqlite:///:memory:',
    }
    config.stash[NONEBOT_START_LIFESPAN] = False


@pytest.fixture(scope='session', autouse=True)
async def after_nonebot_init(after_nonebot_init: None) -> None:  # noqa: ARG001
    driver = nonebot.get_driver()
    driver.register_adapter(OnebotV11Adapter)
    driver.register_adapter(SatoriAdapter)

    nonebot.load_from_toml('pyproject.toml')


@pytest.fixture
def mock_reactions(monkeypatch: pytest.MonkeyPatch) -> None:
    from nonebot_plugin_tetris_stats import reactions  # noqa: PLC0415
    from nonebot_plugin_tetris_stats.games.tetrio import alias  # noqa: PLC0415

    monkeypatch.setattr(reactions, 'message_reaction', AsyncMock())
    monkeypatch.setattr(alias, 'message_reaction', AsyncMock())


@pytest.fixture(scope='module')
async def tetrio_command_database() -> AsyncIterator[None]:
    from nonebot_plugin_orm import Model, get_session  # noqa: PLC0415
    from nonebot_plugin_permission import system  # type: ignore[import-untyped]  # noqa: PLC0415

    async with get_session() as session:
        connection = await session.connection()
        engine = connection.engine
        await connection.run_sync(Model.metadata.create_all)
        await session.commit()
    await system.load()
    yield
    await engine.dispose()
