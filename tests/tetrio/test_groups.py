# ruff: noqa: PLC0415, S101
from datetime import UTC, datetime
from itertools import count
from typing import TYPE_CHECKING

import pytest
from nonebot.adapters.onebot.v11 import Bot, Message, MessageSegment
from sqlalchemy import select

from tests.tetrio.test_alias import UID, success
from tests.tetrio.test_alias import command_replies as command_replies  # noqa: PLC0414
from tests.tetrio.test_alias import command_sender as command_sender  # noqa: PLC0414
from tests.tetrio.test_alias import tetrio_http as tetrio_http  # noqa: PLC0414
from tests.tetrio.test_list import make_entry, make_snapshot
from tests.tetrio.test_query_progress import GroupQuery

if TYPE_CHECKING:
    from nonebot_plugin_tetris_stats.utils.render.schemas.v2.tetrio.user.list import List
    from tests.tetrio.test_alias import Responses, Sender

pytestmark = pytest.mark.asyncio(loop_scope='session')
MESSAGES = count(52000)


@pytest.mark.parametrize(
    'operation', ['create pending', 'delete pending', 'add pending user_1', 'remove pending user_1']
)
async def test_group_management_denied_by_default(command_sender: 'Sender', operation: str) -> None:
    assert await command_sender(52001, f'iogroup {operation}') == '你没有执行此命令的权限'


async def test_manage_group_by_uid(command_sender: 'Sender', tetrio_http: 'Responses') -> None:
    from arclet.cithun import Permission  # type: ignore[import-untyped]
    from nonebot_plugin_orm import get_session
    from nonebot_plugin_permission import system  # type: ignore[import-untyped]
    from nonebot_plugin_uninfo import SupportScope
    from nonebot_plugin_user import get_user

    from nonebot_plugin_tetris_stats.games.tetrio.models import TETRIOPlayerGroupMember

    manager, other = 52002, 52003
    user = await get_user(SupportScope.qq_client, str(manager))
    subject = await system.get_or_create_user(f'user:{user.id}', user.name)
    for operation in ('create', 'delete', 'add', 'remove'):
        await system.assign(subject, f'tetris.TETRIO.group.{operation}', Permission.AVAILABLE)

    tetrio_http['/api/users/first_name'] = success('first_name', UID)
    tetrio_http['/api/users/renamed'] = success('renamed', UID)
    target = '"示例 小组"'
    padded = '" 示例 小组 "'
    for invalid in ('"   "', '"hidden\ncharacter"'):
        assert '组名不能为空\uff0c且只能包含可显示字符。' in await command_sender(manager, f'iogroup create {invalid}')
    long_name = 'x' * 65
    assert await command_sender(manager, f'iogroup create {long_name}') == f'已创建玩家分组 {long_name}。'
    assert await command_sender(manager, f'iogroup delete {long_name}') == f'已删除玩家分组 {long_name}。'
    assert await command_sender(manager, f'iogroup create {padded}') == '已创建玩家分组 示例 小组。'
    assert await command_sender(manager, f'iogroup create {target}') == '玩家分组 示例 小组 已存在。'
    assert '示例 小组' in (await command_sender(other, 'iogroup list')).splitlines()
    assert await command_sender(other, f'iogroup show {target}') == '玩家分组 示例 小组 暂无成员。'
    assert await command_sender(manager, f'iogroup add {target} first_name') == '已将该玩家添加到分组 示例 小组。'
    assert await command_sender(manager, f'iogroup add {target} renamed') == '该玩家已在分组 示例 小组 中。'
    assert await command_sender(manager, f'iogroup remove {target} {UID.upper()}') == '已将该玩家移出分组 示例 小组。'
    assert await command_sender(manager, f'iogroup remove {target} {UID}') == '该玩家不在分组 示例 小组 中。'
    assert await command_sender(manager, f'iogroup add {target} renamed') == '已将该玩家添加到分组 示例 小组。'
    assert await command_sender(manager, f'iogroup delete {target}') == '已删除玩家分组 示例 小组。'
    assert await command_sender(other, f'iogroup show {target}') == '没有名为 示例 小组 的玩家分组。'
    async with get_session() as session:
        assert (
            await session.scalar(select(TETRIOPlayerGroupMember.uid).where(TETRIOPlayerGroupMember.name == '示例 小组'))
            is None
        )


@pytest.mark.usefixtures('tetrio_command_database', 'mock_reactions')
async def test_group_pages_share_the_league_snapshot(monkeypatch: pytest.MonkeyPatch) -> None:
    from nonebot_plugin_orm import get_session

    from nonebot_plugin_tetris_stats.games.tetrio import list as league_list
    from nonebot_plugin_tetris_stats.games.tetrio.models import (
        TETRIODisplayMask,
        TETRIOPlayerGroup,
        TETRIOPlayerGroupMember,
    )
    from nonebot_plugin_tetris_stats.i18n import Lang

    uids = [f'{i:024x}' for i in range(1, 27)]
    name = '新人'
    async with get_session() as session:
        session.add(TETRIOPlayerGroup(name=name))
        await session.flush()
        session.add_all(TETRIOPlayerGroupMember(name=name, uid=uid) for uid in uids)
        session.add(TETRIODisplayMask(uid=uids[-1], field='name'))
        await session.commit()

    rendered: list[List] = []

    async def capture_render(data: 'List') -> bytes:
        rendered.append(data)
        return b'group-image'

    monkeypatch.setattr(league_list, 'render_image', capture_render)

    async def show(page: int) -> Message:
        query = GroupQuery(message_id=next(MESSAGES))
        monkeypatch.setattr(Bot, 'call_api', query.call_api)
        await query.run(f'iogroup show {name} --page {page}', user_id=52004)
        (reply,) = query.replies
        return reply

    header = Lang.player_group.roster
    missing = Lang.player_group.missing_entries()
    assert await show(2) == Message(
        f'{header(name=name, ranked=0, total=26, page=2, pages=2)}\n{missing}\n{Lang.mask.name()}'
    )
    assert not rendered

    entries = [make_entry(uid, tr=14000 + i) for i, uid in enumerate(uids[:24])]
    entries.extend([entries[0], make_entry(UID, tr=16000)])
    async with get_session() as session:
        session.add(make_snapshot(entries, when=datetime(2026, 8, 30, tzinfo=UTC), request_id=912))
        await session.commit()
    assert await show(1) == (
        Message(f'{header(name=name, ranked=24, total=26, page=1, pages=2)}\n')
        + MessageSegment.image(b'group-image')
        + MessageSegment.text(f'\n{missing}\n{uids[-2]}')
    )
    assert await show(2) == Message(
        f'{header(name=name, ranked=24, total=26, page=2, pages=2)}\n{missing}\n{Lang.mask.name()}'
    )
    assert await show(3) == Message(Lang.player_group.page_out_of_range(pages=2))
    (card,) = rendered
    assert [row.user.id for row in card.data] == uids[:24][::-1]
