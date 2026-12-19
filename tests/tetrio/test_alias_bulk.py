# ruff: noqa: PLC0415, RUF001, S101

from shlex import quote
from typing import TYPE_CHECKING

import pytest
from sqlalchemy import select

from tests.tetrio.test_alias import UID
from tests.tetrio.test_alias import command_replies as command_replies  # noqa: PLC0414
from tests.tetrio.test_alias import command_sender as command_sender  # noqa: PLC0414

if TYPE_CHECKING:
    from tests.tetrio.test_alias import Dispatch, Sender

pytestmark = pytest.mark.asyncio(loop_scope='session')


@pytest.mark.parametrize('command', ['ioalias remove', 'tstats TETR.IO alias remove'])
async def test_bulk_remove_matches_exact_aliases_and_reuses_remove_permission(
    command_sender: 'Sender', command_replies: 'Dispatch', command: str
) -> None:
    from arclet.cithun import Permission  # type: ignore[import-untyped]
    from nonebot_plugin_orm import get_session
    from nonebot_plugin_permission import system  # type: ignore[import-untyped]
    from nonebot_plugin_uninfo import SupportScope
    from nonebot_plugin_user import get_user

    from nonebot_plugin_tetris_stats.games.tetrio.models import TETRIOPlayerAlias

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

    deleted_list = '\n'.join(f'- {alias}' for alias in targets)
    assert await command_replies(manager, f'{command} {payload}') == [
        f'已删除 4 个别名：\n{deleted_list}\n未找到：\n- {absent}',
    ]
    assert await command_replies(manager, f'{command} absent-b absent-a absent-b') == [
        '已删除 0 个别名。\n未找到：\n- absent-b\n- absent-a',
    ]
    actual = await active_aliases()
    assert not set(targets) & actual
    assert set(keep) <= actual

    assert await command_sender(manager, 'ioalias remove "两 个空格"') == '已删除 两 个空格。'
    assert '两 个空格' not in await active_aliases()
    assert await command_sender(manager, 'ioalias remove "两 个空格"') == '没有名为 两 个空格 的共用别名。'
    assert await command_sender(manager, 'ioalias remove "一个别名" "一个别名"') == '已删除 1 个别名：\n- 一个别名'


async def test_large_batch_uses_the_alias_database(command_sender: 'Sender', monkeypatch: pytest.MonkeyPatch) -> None:
    from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

    from nonebot_plugin_tetris_stats.games.tetrio import alias
    from nonebot_plugin_tetris_stats.games.tetrio.models import TETRIOPlayerAlias
    from tests.tetrio.test_alias import allow_alias_management

    manager = 37224
    await allow_alias_management(manager)
    engine = create_async_engine('sqlite+aiosqlite:///:memory:')
    sessions = async_sessionmaker(binds={TETRIOPlayerAlias: engine})
    monkeypatch.setattr(alias, 'get_session', sessions)
    try:
        async with engine.begin() as connection:
            await connection.run_sync(TETRIOPlayerAlias.__table__.create)
        async with sessions.begin() as session:
            session.add_all(TETRIOPlayerAlias(alias=f'extra-{n}', uid=UID) for n in range(101))
            session.add(TETRIOPlayerAlias(alias='batch-target', uid=UID))
        extras = ' '.join(f'extra-{n}' for n in range(101))
        deleted_list = '\n'.join(['- batch-target', *(f'- extra-{n}' for n in range(101))])
        assert (
            await command_sender(manager, f'ioalias remove batch-target {extras}')
            == f'已删除 102 个别名：\n{deleted_list}'
        )
        async with sessions() as session:
            assert await session.get(TETRIOPlayerAlias, 'batch-target') is None
    finally:
        await engine.dispose()


@pytest.mark.usefixtures('tetrio_command_database', 'mock_reactions')
@pytest.mark.parametrize(
    ('targets', 'missing', 'reject_forward', 'folded'),
    [
        (['receipt-a', 'receipt-b'], [], False, False),
        ([f'receipt-{n}' for n in range(11)], [], False, True),
        ([f'receipt-{n}' for n in range(6)], [f'missing-{n}' for n in range(5)], False, True),
        (['receipt-a', 'receipt-b'], ['short-missing'], False, False),
        (['receipt-a', 'receipt-b'], [f'missing-{n}' for n in range(11)], False, True),
        (['receipt-a', 'receipt-b'], ['别名🙂' * 180], False, True),
        (['receipt-a', 'receipt-b'], ['别名🙂' * 180], True, True),
    ],
)
async def test_bulk_remove_sends_one_receipt(
    monkeypatch: pytest.MonkeyPatch, targets: list[str], missing: list[str], *, reject_forward: bool, folded: bool
) -> None:
    from nonebot.adapters.onebot.v11 import Bot, Message, MessageSegment
    from nonebot.adapters.onebot.v11.exception import ApiNotAvailable
    from nonebot_plugin_orm import get_session
    from tarina.lang import lang  # type: ignore[import-untyped]

    from nonebot_plugin_tetris_stats.games.tetrio.models import TETRIOPlayerAlias
    from tests.tetrio.test_alias import allow_alias_management
    from tests.tetrio.test_query_progress import GroupQuery

    manager = 37225
    await allow_alias_management(manager)
    async with get_session() as session:
        session.add_all(TETRIOPlayerAlias(alias=alias, uid=UID) for alias in targets)
        await session.commit()

    query = GroupQuery()
    forwarded: list[list[Message]] = []

    async def call_api(_bot: Bot, api: str, **data: object) -> object:
        if api != 'send_group_forward_msg':
            return await query.call_api(api, **data)
        nodes = data['messages']
        assert isinstance(nodes, Message)
        assert [node.type for node in nodes] == ['node']
        forwarded.append([node.data['content'] for node in nodes])
        if reject_forward:
            raise ApiNotAvailable
        return {'message_id': 38450}

    monkeypatch.setattr(Bot, 'call_api', call_api)
    previous = lang.current
    lang.select('zh-CN')
    try:
        payload = ' '.join(map(quote, [*targets, *missing]))
        await query.run(f'ioalias remove {payload}', user_id=manager)
    finally:
        lang.select(previous)

    parts = [f'已删除 {len(targets)} 个别名：\n' + '\n'.join(f'- {alias}' for alias in targets)]
    if missing:
        parts.append('未找到：\n' + '\n'.join(f'- {alias}' for alias in missing))
    assert forwarded == ([[Message(MessageSegment.text('\n'.join(parts)))]] if folded else [])
    assert query.replies == ([] if folded and not reject_forward else [Message(MessageSegment.text('\n'.join(parts)))])
