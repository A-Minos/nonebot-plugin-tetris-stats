# ruff: noqa: S101, RUF001

from shlex import quote
from typing import TYPE_CHECKING

import pytest
from sqlalchemy import select

from tests.tetrio import test_alias
from tests.tetrio.test_alias import UID

if TYPE_CHECKING:
    from tests.tetrio.test_alias import Sender

command_replies = test_alias.command_replies
command_sender = test_alias.command_sender

pytestmark = pytest.mark.asyncio(loop_scope='session')


@pytest.mark.parametrize('command', ['ioalias remove', 'tstats TETR.IO alias remove'])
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
    ]:
        assert (await command_sender(manager, f'{command} {raw}')).startswith('用法：ioalias remove')
        assert set(targets) | set(keep) <= await active_aliases()

    assert await command_sender(manager, f'{command} {payload}') == '已删除 4 项，未找到 1 项。'
    actual = await active_aliases()
    assert not set(targets) & actual
    assert set(keep) <= actual

    assert await command_sender(manager, 'ioalias remove "两 个空格"') == '已删除 两 个空格。'
    assert '两 个空格' not in await active_aliases()
    assert await command_sender(manager, 'ioalias remove "两 个空格"') == '没有名为 两 个空格 的共用别名。'
    assert await command_sender(manager, 'ioalias remove "一个别名" "一个别名"') == '已删除 1 项，未找到 0 项。'

    extras = [f'extra-{n}' for n in range(101)]
    async with get_session() as session:
        await session.merge(TETRIOPlayerAlias(alias='batch-target', uid=UID))
        await session.commit()
    large_batch = ' '.join(['batch-target', *extras])
    assert await command_sender(manager, f'{command} {large_batch}') == '已删除 1 项，未找到 101 项。'
    assert 'batch-target' not in await active_aliases()


@pytest.mark.parametrize(
    ('raw', 'mention'),
    [
        ('ioalias list "不应该删除"', False),
        ('ioalias remove "不应该删除"', True),
        ('ioalias remove " 某 人🙂 " "不应该删除"', False),
    ],
)
async def test_bulk_parser_rejects_wrong_prefix_and_non_text(raw: str, *, mention: bool) -> None:
    from nonebot_plugin_alconna.uniseg import UniMessage  # noqa: PLC0415

    from nonebot_plugin_tetris_stats.games.tetrio.alias import _validate_bulk_aliases  # noqa: PLC0415
    from nonebot_plugin_tetris_stats.utils.exception import MessageFormatError  # noqa: PLC0415

    message = UniMessage(raw)
    if mention:
        message.at('78')
    with pytest.raises(MessageFormatError):
        _validate_bulk_aliases(message, ('不应该删除',))
