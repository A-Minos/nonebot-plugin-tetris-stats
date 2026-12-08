# ruff: noqa: S101

from unittest.mock import AsyncMock

import pytest
from nonebot import get_adapter
from nonebot.adapters.onebot.v11 import Adapter, Bot, Message, MessageSegment
from nonebot.adapters.onebot.v11.exception import ApiNotAvailable
from nonebot.message import handle_event

from tests.fake_event import FakeGroupMessageEvent, FakePrivateMessageEvent

pytestmark = [
    pytest.mark.asyncio(loop_scope='session'),
    pytest.mark.usefixtures('tetrio_command_database', 'mock_reactions'),
]

_UID = 'fedcba9876543210fedcba98'


@pytest.mark.parametrize(
    ('aliases', 'private', 'reject_forward', 'expected_methods'),
    [
        (['short'], False, False, ['send_msg']),
        (['例🧱' * 251 + '\n第二行 [CQ:at,qq=all]'], False, False, ['send_group_forward_msg']),
        ([f'{i:02}号别名' for i in range(11)], False, False, ['send_group_forward_msg']),
        (['x' * 501], False, True, ['send_group_forward_msg', 'send_msg']),
        (['x' * 501], True, False, ['send_msg']),
    ],
)
async def test_alias_list_folds_only_long_supported_group_lists(
    monkeypatch: pytest.MonkeyPatch,
    aliases: list[str],
    *,
    private: bool,
    reject_forward: bool,
    expected_methods: list[str],
) -> None:
    from nonebot_plugin_orm import get_session  # noqa: PLC0415
    from sqlalchemy import delete  # noqa: PLC0415

    from nonebot_plugin_tetris_stats.games.tetrio.models import TETRIOPlayerAlias  # noqa: PLC0415

    async with get_session() as session:
        await session.execute(delete(TETRIOPlayerAlias).where(TETRIOPlayerAlias.uid == _UID))
        session.add_all(TETRIOPlayerAlias(alias=alias, uid=_UID) for alias in aliases)
        await session.commit()

    sent: list[tuple[str, Message]] = []

    async def call_api(api: str, **data: object) -> object:
        if api == 'get_group_info':
            return {'group_id': data['group_id'], 'group_name': 'Tetris'}
        if api == 'get_group_member_info':
            return {'user_id': data['user_id'], 'card': '', 'sex': 'unknown'}
        if api in ('send_group_forward_msg', 'send_msg'):
            message = data['messages'] if api == 'send_group_forward_msg' else data['message']
            assert isinstance(message, Message)
            sent.append((api, message))
            if api == 'send_group_forward_msg' and reject_forward:
                raise ApiNotAvailable
            return {'message_id': 38450}
        pytest.fail(f'Unexpected API: {api}')

    monkeypatch.setattr(Bot, 'call_api', AsyncMock(side_effect=call_api))
    message = Message(f'ioalias list {_UID}')
    event_type = FakePrivateMessageEvent if private else FakeGroupMessageEvent
    event = event_type(
        message=message, original_message=message, raw_message=str(message), user_id=38400, message_id=38401
    )
    await handle_event(Bot(get_adapter(Adapter), '1'), event)

    assert [method for method, _ in sent] == expected_methods
    expected = Message([MessageSegment.text('\n'.join(aliases))])
    for method, output in sent:
        if method == 'send_group_forward_msg':
            assert len(output) == 1
            assert output[0].type == 'node'
            assert output[0].data['content'] == expected
        else:
            assert output == expected


async def test_alias_list_milky_forward_exports_full_literal_text() -> None:
    from nonebot import get_driver  # noqa: PLC0415
    from nonebot.adapters.milky import Adapter as MilkyAdapter  # noqa: PLC0415
    from nonebot.adapters.milky import Bot as MilkyBot  # noqa: PLC0415
    from nonebot.adapters.milky.config import ClientInfo  # noqa: PLC0415
    from nonebot.adapters.milky.message import Forward  # noqa: PLC0415

    from nonebot_plugin_tetris_stats.games.tetrio.alias import _folded_alias_list  # noqa: PLC0415

    bot = MilkyBot(MilkyAdapter(get_driver()), '1', ClientInfo())
    text = ('中文🧱' * 180) + '\n第二行 [CQ:at,qq=all]'
    message = _folded_alias_list(1, text, bot, is_group=True)
    assert message is not None
    exported = await message.export(bot, fallback=False)
    assert len(exported) == 1
    forward = exported[0]
    assert isinstance(forward, Forward)
    assert 'messages' in forward.data
    (node,) = forward.data['messages']
    (segment,) = node.segments
    assert segment.type == 'text'
    assert segment.data['text'] == text
