# ruff: noqa: S101, RUF001

from shlex import quote
from typing import TYPE_CHECKING

import pytest
from nonebot.adapters.onebot.v11 import Message, MessageSegment
from sqlalchemy import select

from tests.fake_event import FakeGroupMessageEvent
from tests.tetrio import test_alias
from tests.tetrio.test_alias import UID

if TYPE_CHECKING:
    from tests.tetrio.test_alias import Sender

command_replies = test_alias.command_replies
command_sender = test_alias.command_sender

pytestmark = pytest.mark.asyncio(loop_scope='session')


@pytest.mark.parametrize('command', ['ioalias remove-many', 'tstats TETR.IO alias remove-many'])
async def test_bulk_remove_matches_exact_aliases_and_reuses_remove_permission(
    command_sender: 'Sender', command: str
) -> None:
    from arclet.cithun import Permission  # type: ignore[import-untyped]  # noqa: PLC0415
    from nonebot_plugin_orm import get_session  # noqa: PLC0415
    from nonebot_plugin_permission import system  # type: ignore[import-untyped]  # noqa: PLC0415
    from nonebot_plugin_uninfo import SupportScope  # noqa: PLC0415
    from nonebot_plugin_user import get_user  # noqa: PLC0415

    from nonebot_plugin_tetris_stats.games.tetrio.models import TETRIOPlayerAlias  # noqa: PLC0415

    manager, other = 37222, 37223
    user = await get_user(SupportScope.qq_client, str(manager))
    subject = await system.get_or_create_user(f'user:{user.id}', user.name)
    await system.assign(subject, 'tetris.TETRIO.alias.remove', Permission.VISIT | Permission.AVAILABLE)

    targets = ['某 人🙂', '一个\n别名', '两  个空格', '双"引号']
    keep = [' 某 人🙂 ', '一个别名', '两 个空格']
    absent = '未找到🙂' * 60
    payload = ' '.join(map(quote, [*targets, targets[0], absent]))

    async def active_aliases() -> set[str]:
        async with get_session() as session:
            return set(await session.scalars(select(TETRIOPlayerAlias.alias)))

    async with get_session() as session:
        for alias in [*targets, *keep]:
            await session.merge(TETRIOPlayerAlias(alias=alias, uid=UID))
        await session.commit()

    assert await command_sender(other, f'{command} {payload}') == '你没有执行此命令的权限'
    assert set(targets) | set(keep) <= await active_aliases()

    for raw in [
        '"某 人🙂" "unclosed',
        '"某 人🙂" ""',
        '" 某 人🙂 " "某 人🙂"',
        '"某 人🙂" ' + ' '.join(['extra'] * 100),
    ]:
        assert (await command_sender(manager, f'{command} {raw}')).startswith('用法：ioalias remove-many')
        assert set(targets) | set(keep) <= await active_aliases()

    reply = await command_sender(manager, f'{command} {payload}')
    assert reply.startswith('已删除 4 项，未找到 1 项。未找到：')
    assert '…' in reply and absent not in reply
    actual = await active_aliases()
    assert not set(targets) & actual
    assert set(keep) <= actual

    assert await command_sender(manager, 'ioalias remove "两 个空格"') == '已删除 两 个空格。'
    assert '两 个空格' not in await active_aliases()

    extras = [f'extra-{n}' for n in range(7)]
    missing = await command_sender(manager, f'{command} {" ".join(extras)}')
    assert missing == '已删除 0 项，未找到 7 项。未找到："extra-0", "extra-1", "extra-2", "extra-3", "extra-4", …'


@pytest.mark.parametrize(
    'message',
    [
        Message('ioalias list "不应该删除"'),
        Message('ioalias remove-many "不应该删除"') + MessageSegment.at(78),
        Message('ioalias remove-many " 某 人🙂 " "不应该删除"'),
    ],
)
async def test_bulk_parser_rejects_wrong_prefix_and_non_text(message: Message) -> None:
    from nonebot_plugin_tetris_stats.games.tetrio.alias import _validate_bulk_aliases  # noqa: PLC0415
    from nonebot_plugin_tetris_stats.utils.exception import MessageFormatError  # noqa: PLC0415

    event = FakeGroupMessageEvent(message=message, original_message=message, raw_message=str(message))
    with pytest.raises(MessageFormatError):
        _validate_bulk_aliases(event, ('不应该删除',))
