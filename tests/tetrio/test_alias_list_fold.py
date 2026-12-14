# ruff: noqa: PLC0415, S101
from itertools import count

import pytest
from nonebot.adapters.onebot.v11 import Bot, Message, MessageSegment
from nonebot.adapters.onebot.v11.exception import ApiNotAvailable
from sqlalchemy import delete

from tests.tetrio.test_alias import UID
from tests.tetrio.test_query_progress import GroupQuery

MESSAGES = count(38400)
pytestmark = [
    pytest.mark.asyncio(loop_scope='session'),
    pytest.mark.usefixtures('tetrio_command_database', 'mock_reactions'),
]


@pytest.mark.parametrize(
    ('aliases', 'private', 'reject_forward', 'folded'),
    [
        (['x' * 500], False, False, False),
        ([f'{i:02}号别名' for i in range(10)], False, False, False),
        ([f'{i:02}号别名' for i in range(11)], False, False, True),
        (['例🧱' * 251 + '\n第二行 [CQ:at,qq=all]'], False, False, True),
        (['x' * 501], False, True, True),
        (['x' * 501], True, False, False),
    ],
)
async def test_alias_list_folds_only_long_supported_group_lists(
    monkeypatch: pytest.MonkeyPatch, aliases: list[str], *, private: bool, reject_forward: bool, folded: bool
) -> None:
    from nonebot_plugin_orm import get_session

    from nonebot_plugin_tetris_stats.games.tetrio.models import TETRIOPlayerAlias

    async with get_session() as session:
        await session.execute(delete(TETRIOPlayerAlias).where(TETRIOPlayerAlias.uid == UID))
        session.add_all(TETRIOPlayerAlias(alias=alias, uid=UID) for alias in aliases)
        await session.commit()

    query = GroupQuery(message_id=next(MESSAGES))
    forwarded: list[Message] = []

    async def call_api(_bot: Bot, api: str, **data: object) -> object:
        if api != 'send_group_forward_msg':
            return await query.call_api(api, **data)
        nodes = data['messages']
        assert isinstance(nodes, Message)
        (node,) = nodes
        assert node.type == 'node'
        forwarded.append(node.data['content'])
        if reject_forward:
            raise ApiNotAvailable
        return {'message_id': 38450}

    monkeypatch.setattr(Bot, 'call_api', call_api)
    await query.run(f'ioalias list {UID}', user_id=38400, private=private)

    expected = Message(MessageSegment.text('\n'.join(aliases)))
    assert forwarded == ([expected] if folded else [])
    assert query.replies == ([expected] if not folded or reject_forward else [])


async def test_alias_list_milky_forward_exports_full_literal_text() -> None:
    from nonebot import get_driver
    from nonebot.adapters.milky import Adapter as MilkyAdapter
    from nonebot.adapters.milky import Bot as MilkyBot
    from nonebot.adapters.milky.config import ClientInfo
    from nonebot.adapters.milky.message import Forward

    from nonebot_plugin_tetris_stats.games.tetrio.alias import _alias_forward

    bot = MilkyBot(MilkyAdapter(get_driver()), '1', ClientInfo())
    text = ('中文🧱' * 180) + '\n第二行 [CQ:at,qq=all]'
    message = _alias_forward(bot.self_id, text)
    exported = await message.export(bot, fallback=False)
    assert len(exported) == 1
    forward = exported[0]
    assert isinstance(forward, Forward)
    assert 'forward_id' not in forward.data
    (node,) = forward.data['messages']
    (segment,) = node.segments
    assert segment.type == 'text'
    assert segment.data['text'] == text
