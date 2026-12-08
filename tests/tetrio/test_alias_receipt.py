# ruff: noqa: S101

from typing import TYPE_CHECKING

import pytest
from nonebot import get_adapter
from nonebot.adapters.onebot.v11 import Adapter, Bot

from tests.tetrio.test_alias import command_replies as command_replies  # noqa: PLC0414
from tests.tetrio.test_alias import command_sender as command_sender  # noqa: PLC0414
from tests.tetrio.test_alias import success
from tests.tetrio.test_alias import tetrio_http as tetrio_http  # noqa: PLC0414

if TYPE_CHECKING:
    from tests.tetrio.test_alias import Responses, Sender

pytestmark = pytest.mark.asyncio(loop_scope='session')

OTHER_UID = '00123456789abcdef0123456'


async def test_add_long_alias_omits_alias_from_receipt_without_truncating_storage(
    command_sender: 'Sender', tetrio_http: 'Responses'
) -> None:
    from nonebot_plugin_orm import get_session  # noqa: PLC0415

    from nonebot_plugin_tetris_stats.games.tetrio.alias import resolve_player  # noqa: PLC0415
    from nonebot_plugin_tetris_stats.games.tetrio.models import TETRIOPlayerAlias  # noqa: PLC0415

    tetrio_http['/api/users/longaliasplayer'] = success('longaliasplayer', OTHER_UID)
    alias = '中文🧱' * 30 + '\n第二行'
    command = f'ioalias add "{alias}" longaliasplayer'
    expected = '已保存别名。'
    assert await command_sender(21031, command) == expected
    assert await command_sender(21031, command) == expected
    player = await resolve_player(alias, Bot(get_adapter(Adapter), '1'))
    assert player.user_id == OTHER_UID
    single_line = alias.splitlines()[0]
    assert await command_sender(21031, f'ioalias add "{single_line}" longaliasplayer') == expected
    tetrio_http[f'/api/users/{OTHER_UID}'] = success('longaliasplayer', OTHER_UID)
    assert await command_sender(21031, f'iostats "{single_line}" --template v2') == OTHER_UID
    async with get_session() as session:
        row = await session.get(TETRIOPlayerAlias, alias)
        assert row is not None and row.uid == OTHER_UID
        assert await session.get(TETRIOPlayerAlias, alias[:63]) is None
