# ruff: noqa: PLC0415, S101

import re
from typing import TYPE_CHECKING

import pytest

from tests.tetrio.test_alias import OTHER_UID, UID, allow_alias_management, success
from tests.tetrio.test_alias import command_replies as command_replies  # noqa: PLC0414
from tests.tetrio.test_alias import command_sender as command_sender  # noqa: PLC0414
from tests.tetrio.test_alias import tetrio_http as tetrio_http  # noqa: PLC0414

if TYPE_CHECKING:
    from tests.tetrio.test_alias import Responses, Sender

pytestmark = pytest.mark.asyncio(loop_scope='session')


async def allow_nomination(user_id: int) -> None:
    from arclet.cithun import Permission  # type: ignore[import-untyped]
    from nonebot_plugin_permission import system  # type: ignore[import-untyped]
    from nonebot_plugin_uninfo import SupportScope
    from nonebot_plugin_user import get_user

    user = await get_user(SupportScope.qq_client, str(user_id))
    subject = await system.get_or_create_user(f'user:{user.id}', user.name)
    await system.assign(subject, 'tetris.TETRIO.alias.nominate', Permission.VISIT | Permission.AVAILABLE)


async def nomination_id(command_sender: 'Sender', user: int, alias: str, player: str) -> int:
    reply = await command_sender(user, f'ioalias nominate "{alias}" {player}')
    match = re.fullmatch(r'已提交别名提名 #(\d+)。', reply)
    assert match is not None
    return int(match[1])


async def test_nominations_require_permissions_and_publish_only_after_approval(
    command_sender: 'Sender', tetrio_http: 'Responses'
) -> None:
    submitter, reviewer = 27201, 27202
    tetrio_http['/api/users/nomplayer'] = success('nomplayer', UID)
    tetrio_http['/api/users/nomtarget'] = success('nomtarget', OTHER_UID)
    alias = '测试 nomination 🌱'
    denied = '你没有执行此命令的权限'
    assert await command_sender(submitter, f'ioalias nominate "{alias}" nomplayer') == denied
    await allow_nomination(submitter)
    await allow_alias_management(reviewer)
    pending_id = await nomination_id(command_sender, submitter, alias, 'nomplayer')
    assert await command_sender(submitter, f'ioalias nominate "{alias}" nomtarget') == '这个别名已有待审提名。'
    assert await command_sender(submitter, 'ioalias pending') == denied
    assert await command_sender(submitter, f'ioalias approve {pending_id} "{alias}"') == denied
    assert await command_sender(submitter, f'ioalias reject {pending_id}') == denied
    assert await command_sender(reviewer, 'ioalias list nomplayer') == '该玩家没有共用别名。'
    assert f"#{pending_id} '{alias}' → {UID}" in await command_sender(reviewer, 'ioalias pending')
    assert (
        await command_sender(reviewer, f'ioalias approve {pending_id} wrong') == '没有编号和完整别名均匹配的待审提名。'
    )
    assert (
        await command_sender(reviewer, f'ioalias approve {pending_id} "{alias}"') == f'已批准别名提名 #{pending_id}。'
    )
    assert await command_sender(reviewer, 'ioalias list nomplayer') == alias
    assert await command_sender(reviewer, 'ioalias pending') == '没有待审的别名提名。'
    assert await command_sender(submitter, f'ioalias nominate "{alias}" nomplayer') == '这个别名已经在用。'


async def test_approval_does_not_replace_a_directly_added_alias_and_ids_are_not_reused(
    command_sender: 'Sender', tetrio_http: 'Responses'
) -> None:
    submitter, reviewer = 27203, 27204
    tetrio_http['/api/users/nomfirst'] = success('nomfirst', OTHER_UID)
    tetrio_http['/api/users/nomsecond'] = success('nomsecond', UID)
    await allow_nomination(submitter)
    await allow_alias_management(reviewer)
    pending_id = await nomination_id(command_sender, submitter, 'nomconflict', 'nomfirst')
    assert await command_sender(reviewer, 'ioalias add nomconflict nomsecond') == '已保存别名。'
    assert await command_sender(reviewer, f'ioalias approve {pending_id} nomconflict') == '这个别名已经在用。'
    assert await command_sender(reviewer, f'ioalias reject {pending_id}') == f'已驳回别名提名 #{pending_id}。'
    assert 'nomconflict' in (await command_sender(reviewer, 'ioalias list nomsecond')).splitlines()
    new_id = await nomination_id(command_sender, submitter, 'nomnew', 'nomfirst')
    assert new_id > pending_id
    assert await command_sender(reviewer, f'ioalias reject {pending_id}') == '没有这个编号的待审提名。'
    assert await command_sender(reviewer, f'ioalias reject {new_id}') == f'已驳回别名提名 #{new_id}。'


async def test_pending_previews_only_the_first_eight_and_approval_requires_full_alias(command_sender: 'Sender') -> None:
    from nonebot_plugin_orm import get_session
    from sqlalchemy import delete

    from nonebot_plugin_tetris_stats.games.tetrio.models import TETRIOAliasNomination, TETRIOPlayerAlias

    reviewer = 27205
    await allow_alias_management(reviewer)
    alias = '长' * 64 + '尾'
    async with get_session() as session:
        first = TETRIOAliasNomination(alias=alias, uid=UID)
        session.add(first)
        session.add_all(TETRIOAliasNomination(alias=f'next-{i}', uid=UID) for i in range(8))
        await session.flush()
        first_id = first.id
        await session.commit()

    _, *lines = (await command_sender(reviewer, 'ioalias pending')).splitlines()
    assert lines[0] == f'#{first_id} {alias[:64]!r}… → {UID}'
    assert lines[1:] == [f"#{first_id + i + 1} 'next-{i}' → {UID}" for i in range(7)]
    assert (
        await command_sender(reviewer, f'ioalias approve {first_id} {alias[:64]}')
        == '没有编号和完整别名均匹配的待审提名。'
    )
    assert await command_sender(reviewer, f'ioalias approve {first_id} {alias}') == f'已批准别名提名 #{first_id}。'
    async with get_session() as session:
        saved = await session.get(TETRIOPlayerAlias, alias)
        assert saved is not None and saved.uid == UID
        await session.execute(delete(TETRIOAliasNomination).where(TETRIOAliasNomination.id > first_id))
        await session.delete(saved)
        await session.commit()
