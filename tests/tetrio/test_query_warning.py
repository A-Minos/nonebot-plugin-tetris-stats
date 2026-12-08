from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from datetime import timedelta
from types import SimpleNamespace
from typing import TYPE_CHECKING, cast

import pytest
from nonebot.exception import FinishedException

if TYPE_CHECKING:
    from nonebot_plugin_uninfo.model import Session as UninfoSession

    from nonebot_plugin_tetris_stats.games.tetrio.typedefs import Template


@pytest.mark.asyncio
@pytest.mark.parametrize('case', [(False, True), (True, False)])
async def test_bound_query_warns_only_for_unverified_account(
    monkeypatch: pytest.MonkeyPatch,
    case: tuple[bool, bool],
) -> None:
    from nonebot_plugin_alconna.uniseg import UniMessage  # noqa: PLC0415
    from nonebot_plugin_alconna.uniseg.segment import I18n  # noqa: PLC0415
    from nonebot_plugin_user.models import User  # noqa: PLC0415

    from nonebot_plugin_tetris_stats.db.models import Bind  # noqa: PLC0415
    from nonebot_plugin_tetris_stats.games import alc  # noqa: PLC0415
    from nonebot_plugin_tetris_stats.games.tetrio import query  # noqa: PLC0415

    verified, expects_warning = case
    bind = Bind(user_id=1, game_platform='IO', game_account='tester', verify=verified)
    user = User()
    user.id = 1
    sent: list[UniMessage] = []

    @asynccontextmanager
    async def fake_trigger(**_: object) -> AsyncIterator[None]:
        yield

    @asynccontextmanager
    async def fake_get_session() -> AsyncIterator[object]:
        yield object()

    async def fake_get_session_persist_id(_: object) -> int:
        return 1

    async def fake_query_bind_info(**_: object) -> Bind:
        return bind

    async def fake_resolve_compare_delta(*_: object) -> timedelta:
        return timedelta()

    async def fake_make_query_result(*_: object) -> UniMessage:
        return UniMessage('result')

    async def capture_send(self: UniMessage, *_: object, **__: object) -> None:
        sent.append(self)

    monkeypatch.setattr(query, 'trigger', fake_trigger)
    monkeypatch.setattr(query, 'get_session', fake_get_session)
    monkeypatch.setattr(query, 'get_session_persist_id', fake_get_session_persist_id)
    monkeypatch.setattr(query, 'query_bind_info', fake_query_bind_info)
    monkeypatch.setattr(query, 'resolve_compare_delta', fake_resolve_compare_delta)
    monkeypatch.setattr(query, 'make_query_result', fake_make_query_result)
    monkeypatch.setattr(UniMessage, 'send', capture_send)

    bound_query_handler = next(handler.call for handler in alc.handlers if handler.call.__module__ == query.__name__)

    with pytest.raises(FinishedException):
        await bound_query_handler(
            user=user,
            who='我',
            event_session=cast('UninfoSession', SimpleNamespace(scope='qq')),
            template='v2',
        )

    assert len(sent) == 1  # noqa: S101
    assert any(isinstance(segment, I18n) for segment in sent[0]) is expects_warning  # noqa: S101


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ('template', 'v1_unavailable', 'wants_notice', 'expected_image'),
    [
        (None, True, False, b'v2'),
        ('v1', True, True, b'v2'),
        ('v1', False, False, b'v1'),
        ('v2', False, False, b'v2'),
    ],
)
async def test_query_explains_only_a_selected_v1_fallback(
    monkeypatch: pytest.MonkeyPatch,
    template: 'Template | None',
    *,
    v1_unavailable: bool,
    wants_notice: bool,
    expected_image: bytes,
) -> None:
    from nonebot_plugin_alconna.uniseg import Image  # noqa: PLC0415
    from nonebot_plugin_alconna.uniseg.segment import I18n  # noqa: PLC0415

    from nonebot_plugin_tetris_stats.games.tetrio import query  # noqa: PLC0415
    from nonebot_plugin_tetris_stats.games.tetrio.api import Player  # noqa: PLC0415
    from nonebot_plugin_tetris_stats.i18n import Lang  # noqa: PLC0415
    from nonebot_plugin_tetris_stats.utils.exception import FallbackError  # noqa: PLC0415

    async def render_v1(*_: object) -> bytes:
        if v1_unavailable:
            raise FallbackError
        return b'v1'

    async def render_v2(*_: object) -> bytes:
        return b'v2'

    monkeypatch.setattr(query, 'make_query_image_v1', render_v1)
    monkeypatch.setattr(query, 'make_query_image_v2', render_v2)
    sent = await query.make_query_result(Player(user_name='example'), template, timedelta())

    images = [segment for segment in sent if isinstance(segment, Image)]
    notices = [segment for segment in sent if isinstance(segment, I18n)]
    assert [image.raw for image in images] == [expected_image]  # noqa: S101
    assert notices == ([I18n(Lang.interaction.warning.tetrio_v1_fallback)] if wants_notice else [])  # noqa: S101


@pytest.mark.asyncio(loop_scope='session')
@pytest.mark.usefixtures('tetrio_command_database')
@pytest.mark.parametrize(
    ('command', 'saved_template', 'expects_notice'),
    [
        ('io查 example -T v1', None, True),
        ('io查 example', 'v1', True),
        ('io查 example', None, False),
        ('io查 example -T v2', 'v1', False),
    ],
)
async def test_io_query_sends_v1_notice_with_the_image(
    monkeypatch: pytest.MonkeyPatch,
    command: str,
    saved_template: 'Template | None',
    *,
    expects_notice: bool,
) -> None:
    from nonebot.adapters.onebot.v11 import Message, MessageSegment  # noqa: PLC0415
    from nonebot_plugin_orm import get_session  # noqa: PLC0415
    from nonebot_plugin_uninfo import SupportScope  # noqa: PLC0415
    from nonebot_plugin_user import get_user  # noqa: PLC0415

    from nonebot_plugin_tetris_stats.games.tetrio import query  # noqa: PLC0415
    from nonebot_plugin_tetris_stats.games.tetrio.models import TETRIOUserConfig  # noqa: PLC0415
    from nonebot_plugin_tetris_stats.utils.exception import FallbackError  # noqa: PLC0415
    from tests.tetrio.test_query_progress import group_query  # noqa: PLC0415

    user_id = 38901 + int(saved_template is not None)
    if saved_template is not None:
        user = await get_user(SupportScope.qq_client, str(user_id))
        async with get_session() as session:
            await session.merge(TETRIOUserConfig(id=user.id, query_template=saved_template, compare_delta=None))
            await session.commit()

    async def unavailable(*_: object) -> bytes:
        raise FallbackError

    monkeypatch.setattr(query, 'make_query_image_v1', unavailable)
    async with group_query(monkeypatch) as result:
        await result.run(command, user_id=user_id)

    expected = Message(MessageSegment.image(b'example'))
    if expects_notice:
        expected += MessageSegment.text('该玩家暂无 v1 所需的排位数据，本次使用 v2。')  # noqa: RUF001
    assert result.replies == [expected]  # noqa: S101
