# ruff: noqa: F811, S101

import re
from typing import TYPE_CHECKING

import pytest

from tests.tetrio.test_alias import (  # noqa: F401
    OTHER_UID,
    UID,
    allow_alias_management,
    command_replies,
    command_sender,
    success,
    tetrio_http,
)

if TYPE_CHECKING:
    from tests.tetrio.test_alias import Responses, Sender

pytestmark = pytest.mark.asyncio(loop_scope='session')


async def allow_nomination(user_id: int) -> None:
    from arclet.cithun import Permission  # type: ignore[import-untyped]  # noqa: PLC0415
    from nonebot_plugin_permission import system  # type: ignore[import-untyped]  # noqa: PLC0415
    from nonebot_plugin_uninfo import SupportScope  # noqa: PLC0415
    from nonebot_plugin_user import get_user  # noqa: PLC0415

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
    assert await command_sender(reviewer, 'ioalias add nomconflict nomsecond') == '已保存 nomconflict。'
    assert await command_sender(reviewer, f'ioalias approve {pending_id} nomconflict') == '这个别名已经在用。'
    assert await command_sender(reviewer, f'ioalias reject {pending_id}') == f'已驳回别名提名 #{pending_id}。'
    assert 'nomconflict' in (await command_sender(reviewer, 'ioalias list nomsecond')).splitlines()
    new_id = await nomination_id(command_sender, submitter, 'nomnew', 'nomfirst')
    assert new_id > pending_id
    assert await command_sender(reviewer, f'ioalias reject {pending_id}') == '没有这个编号的待审提名。'
    assert await command_sender(reviewer, f'ioalias reject {new_id}') == f'已驳回别名提名 #{new_id}。'
