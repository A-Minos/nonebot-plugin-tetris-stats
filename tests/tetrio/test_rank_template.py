# ruff: noqa: S101

from itertools import count

import pytest
from nonebot.adapters.onebot.v11 import Bot, Message, MessageSegment

from tests.tetrio.test_query_progress import GroupQuery

pytestmark = [pytest.mark.asyncio(loop_scope='session'), pytest.mark.usefixtures('tetrio_command_database')]

_USER_IDS = count(38001)


@pytest.mark.parametrize(
    ('command', 'saved_template', 'expected'),
    [
        ('iorank', None, b'v1'),
        ('iorank', 'v1', b'v1'),
        ('iorank', 'v2', b'v2'),
        ('tstats TETR.IO rank --all', 'v2', b'v2'),
        ('tstats TETR.IO rank --all -T v1', 'v2', b'v1'),
        ('tstats TETR.IO rank --all -T v2', 'v1', b'v2'),
    ],
)
async def test_rank_overview_uses_invoker_template(
    monkeypatch: pytest.MonkeyPatch, command: str, saved_template: str | None, expected: bytes
) -> None:
    from nonebot_plugin_orm import get_session  # noqa: PLC0415
    from nonebot_plugin_uninfo import SupportScope  # noqa: PLC0415
    from nonebot_plugin_user import get_user  # noqa: PLC0415

    from nonebot_plugin_tetris_stats.games.tetrio.models import TETRIOUserConfig  # noqa: PLC0415
    from nonebot_plugin_tetris_stats.games.tetrio.rank import all as rank_all  # noqa: PLC0415

    user_id = next(_USER_IDS)
    if saved_template is not None:
        user = await get_user(SupportScope.qq_client, str(user_id))
        async with get_session() as session:
            session.add(TETRIOUserConfig(id=user.id, query_template=saved_template, compare_delta=None))
            await session.commit()

    async def snapshots(*_: object) -> tuple[None, None]:
        return None, None

    async def render_v1(*_: object) -> bytes:
        return b'v1'

    async def render_v2(*_: object) -> bytes:
        return b'v2'

    result = GroupQuery()
    monkeypatch.setattr(Bot, 'call_api', result.call_api)
    monkeypatch.setattr(rank_all, 'get_latest_and_compare_snapshots', snapshots)
    monkeypatch.setattr(rank_all, 'make_image_v1', render_v1)
    monkeypatch.setattr(rank_all, 'make_image_v2', render_v2)

    await result.run(command, user_id=user_id)

    assert result.replies == [Message(MessageSegment.image(expected))]
