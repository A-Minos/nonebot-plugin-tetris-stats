# ruff: noqa: S101

from asyncio import Event, create_task, timeout, wait, wait_for
from contextlib import asynccontextmanager
from dataclasses import dataclass, field
from itertools import count
from typing import TYPE_CHECKING, cast
from unittest.mock import AsyncMock

import pytest
from nonebot import get_adapter, get_driver
from nonebot.adapters import satori
from nonebot.adapters.onebot.v11 import Adapter, Bot, Message, MessageSegment
from nonebot.adapters.satori.config import ClientInfo
from nonebot.adapters.satori.event import PrivateMessageCreatedEvent, PublicMessageCreatedEvent
from nonebot.adapters.satori.models import ChannelType, LoginOnline, MessageObject, User
from nonebot.compat import type_validate_python
from nonebot.message import handle_event
from tarina.lang import lang  # type: ignore[import-untyped]

from tests.fake_event import FakeGroupMessageEvent, FakePrivateMessageEvent

if TYPE_CHECKING:
    from collections.abc import AsyncGenerator, Awaitable, Callable

    from nonebot_plugin_tetris_stats.games.tetrio.api import Player

pytestmark = [pytest.mark.asyncio(loop_scope='session'), pytest.mark.usefixtures('tetrio_command_database')]

_MESSAGE_IDS = count(27001)
_ALIAS_UID = '123456789abcdef012345678'
_HOURGLASS = '9203'


@dataclass
class GroupQuery:
    message_id: int = field(default_factory=lambda: next(_MESSAGE_IDS))
    reactions: list[tuple[int, str, bool]] = field(default_factory=list)
    replies: list[Message] = field(default_factory=list)
    on_reaction: 'Callable[[str, bool], Awaitable[None]] | None' = None
    send_error: Exception | None = None

    async def call_api(self, api: str, **data: object) -> object:
        if api == 'get_version_info':
            return {'app_name': 'NapCat.Onebot'}
        if api == 'get_group_info':
            return {'group_id': data['group_id'], 'group_name': 'Tetris'}
        if api == 'get_group_member_info':
            return {'user_id': data['user_id'], 'card': '', 'sex': 'unknown'}
        if api == 'set_msg_emoji_like':
            face, add = cast('str', data['emoji_id']), cast('bool', data['set'])
            self.reactions.append((cast('int', data['message_id']), face, add))
            if self.on_reaction is not None:
                await self.on_reaction(face, add)
            return None
        if api == 'send_msg':
            if self.send_error is not None:
                raise self.send_error
            self.replies.append(cast('Message', data['message']))
            return {'message_id': self.message_id + 10000}
        pytest.fail(f'Unexpected OneBot API: {api}')

    async def run(self, command: str | Message, *, user_id: int = 31001, private: bool = False) -> None:
        message = Message(command)
        event_type = FakePrivateMessageEvent if private else FakeGroupMessageEvent
        event = event_type(
            message=message,
            original_message=message,
            raw_message=str(message),
            user_id=user_id,
            message_id=self.message_id,
        )
        await handle_event(Bot(get_adapter(Adapter), '1'), event)


@asynccontextmanager
async def group_query(monkeypatch: pytest.MonkeyPatch) -> 'AsyncGenerator[GroupQuery]':
    from nonebot_plugin_tetris_stats.games.tetrio import query  # noqa: PLC0415
    from nonebot_plugin_tetris_stats.games.tetrio.record import blitz, sprint  # noqa: PLC0415
    from nonebot_plugin_tetris_stats.reactions import busy, tasks  # noqa: PLC0415

    result = GroupQuery()

    async def render(player: 'Player', *_: object) -> bytes:
        return f'{player.user_id or player.user_name}'.encode()

    monkeypatch.setattr(Bot, 'call_api', result.call_api)
    monkeypatch.setattr(query, 'make_query_image_v2', render)
    monkeypatch.setattr(sprint, 'make_sprint_image', render)
    monkeypatch.setattr(blitz, 'make_blitz_image', render)
    previous = lang.current
    lang.select('zh-CN')
    async with timeout(5):
        try:
            yield result
        finally:
            lang.select(previous)
            pending = tasks.union(busy.values())
            if pending:
                await wait(pending)
            assert not busy
            assert not tasks


@pytest.mark.parametrize(
    ('command', 'target', 'account', 'alias_match'),
    [
        ('iostats', 'plainplayer', 'plainplayer', False),
        ('iostats', 'queryalias', _ALIAS_UID, True),
        ('iostats', '~queryalias', 'queryalias', False),
        ('iostats', '我', _ALIAS_UID, False),
        ('iorecord40l', 'queryalias', _ALIAS_UID, True),
        ('iorecord40l', '我', _ALIAS_UID, False),
        ('iorecord40l', 31500, _ALIAS_UID, False),
        ('iorecordblitz', 'queryalias', _ALIAS_UID, True),
        ('iorecordblitz', '我', _ALIAS_UID, False),
        ('ioalias list', 'queryalias', 'queryalias', True),
    ],
)
async def test_query_reacts_to_the_original_message_and_sends_one_reply(
    monkeypatch: pytest.MonkeyPatch, command: str, target: str | int, account: str, *, alias_match: bool
) -> None:
    from nonebot_plugin_orm import get_session  # noqa: PLC0415
    from nonebot_plugin_uninfo import SupportScope  # noqa: PLC0415
    from nonebot_plugin_user import get_user  # noqa: PLC0415

    from nonebot_plugin_tetris_stats.db.models import Bind  # noqa: PLC0415
    from nonebot_plugin_tetris_stats.games.tetrio.models import TETRIOPlayerAlias  # noqa: PLC0415

    user_id = next(_MESSAGE_IDS)
    async with get_session() as session:
        if isinstance(target, int) or target == '我':
            user = await get_user(SupportScope.qq_client, str(target if isinstance(target, int) else user_id))
            session.add(Bind(user_id=user.id, game_platform='IO', game_account=_ALIAS_UID, verify=True))
        elif target.removeprefix('~') == 'queryalias':
            await session.merge(TETRIOPlayerAlias(alias='queryalias', uid=_ALIAS_UID))
        await session.commit()

    async with group_query(monkeypatch) as result:
        option = ' --template v2' if command == 'iostats' else ''
        who = MessageSegment.at(target) if isinstance(target, int) else target
        await result.run(Message(f'{command} ') + who + option, user_id=user_id)

    expected_reply = Message(account if command == 'ioalias list' else MessageSegment.image(account.encode()))
    assert result.replies == [expected_reply]

    assert result.reactions == [
        (result.message_id, _HOURGLASS, True),
        *([(result.message_id, '269', True)] if alias_match else []),
        (result.message_id, _HOURGLASS, False),
    ]


@pytest.mark.parametrize(
    ('platform', 'channel_type', 'expected_faces'),
    [
        ('chronocat', ChannelType.DIRECT, ('269', '307', '478')),
        ('chronocat', ChannelType.TEXT, ('269', _HOURGLASS, f'-{_HOURGLASS}')),
        ('discord', ChannelType.DIRECT, ()),
        ('discord', ChannelType.TEXT, ()),
    ],
)
async def test_satori_reactions_follow_the_underlying_platform(
    monkeypatch: pytest.MonkeyPatch, platform: str, channel_type: ChannelType, expected_faces: tuple[str, ...]
) -> None:
    from nonebot_plugin_orm import get_session  # noqa: PLC0415

    from nonebot_plugin_tetris_stats.games.tetrio.models import TETRIOPlayerAlias  # noqa: PLC0415

    async with get_session() as session:
        await session.merge(TETRIOPlayerAlias(alias='platformalias', uid='abcdefabcdefabcdefabcdef'))
        await session.commit()

    login = LoginOnline(sn=0, adapter='satori', platform=platform, user=User(id='1'))
    bot = satori.Bot(get_adapter(satori.Adapter), '1', login, ClientInfo(port=5140), [])
    event = type_validate_python(
        PrivateMessageCreatedEvent if channel_type is ChannelType.DIRECT else PublicMessageCreatedEvent,
        {
            'type': 'message-created',
            'timestamp': 0,
            'login': login,
            'channel': {'id': platform, 'type': channel_type},
            'guild': {'id': '12345'} if channel_type is ChannelType.TEXT else None,
            'member': {'user': {'id': '31001'}} if channel_type is ChannelType.TEXT else None,
            'user': {'id': '31001'},
            'message': {'id': str(next(_MESSAGE_IDS)), 'content': 'ioalias list platformalias'},
        },
    )
    reactions: list[str] = []
    replies: list[str] = []

    async def call_api(_bot: satori.Bot, api: str, **data: object) -> object:
        if api in ('reaction_create', 'reaction_delete'):
            assert data['message_id'] == event.message.id
            emoji_id = cast('str', data['emoji_id'])
            reactions.append(f'-{emoji_id}' if api == 'reaction_delete' else emoji_id)
            return None
        if api == 'message_create':
            content = cast('str', data['content'])
            replies.append(content)
            return [MessageObject(id='reply', content=content)]
        pytest.fail(f'Unexpected Satori API: {api}')

    monkeypatch.setattr(satori.Bot, 'call_api', call_api)
    async with group_query(monkeypatch):
        await handle_event(bot, event)

    assert replies == ['platformalias']
    assert sorted(reactions) == sorted(expected_faces)


@pytest.mark.parametrize('private', [False, True])
async def test_alias_reacts_while_query_is_running_even_if_it_fails(
    monkeypatch: pytest.MonkeyPatch, *, private: bool
) -> None:
    from nonebot_plugin_orm import get_session  # noqa: PLC0415

    from nonebot_plugin_tetris_stats.games.tetrio import query  # noqa: PLC0415
    from nonebot_plugin_tetris_stats.games.tetrio.models import TETRIOPlayerAlias  # noqa: PLC0415
    from nonebot_plugin_tetris_stats.utils.exception import RequestError  # noqa: PLC0415

    async with get_session() as session:
        await session.merge(TETRIOPlayerAlias(alias='failingqueryalias', uid=_ALIAS_UID))
        await session.commit()

    alias_reacted = Event()
    error = '查询失败'

    async def render(_player: 'Player') -> bytes:
        await alias_reacted.wait()
        raise RequestError(error)

    async with group_query(monkeypatch) as result:

        async def reaction(face: str, add: bool) -> None:  # noqa: FBT001
            if face == '269' and add:
                alias_reacted.set()

        result.on_reaction = reaction
        monkeypatch.setattr(query, 'make_query_image_v2', render)
        await wait_for(result.run('iostats failingqueryalias --template v2', private=private), 2)

    assert result.replies == [Message(error)]
    if private:
        assert sorted(result.reactions) == [
            (result.message_id, '269', True),
            (result.message_id, '307', True),
            (result.message_id, '479', True),
        ]
    else:
        assert result.reactions == [
            (result.message_id, _HOURGLASS, True),
            (result.message_id, '269', True),
            (result.message_id, _HOURGLASS, False),
        ]


async def test_alias_reaction_error_stops_query(monkeypatch: pytest.MonkeyPatch) -> None:
    from nonebot_plugin_orm import get_session  # noqa: PLC0415

    from nonebot_plugin_tetris_stats.games.tetrio.models import TETRIOPlayerAlias  # noqa: PLC0415

    async with get_session() as session:
        await session.merge(TETRIOPlayerAlias(alias='reactionerror', uid=_ALIAS_UID))
        await session.commit()

    async with group_query(monkeypatch) as result:

        async def reaction(face: str, add: bool) -> None:  # noqa: FBT001
            if face == '269' and add:
                message = 'bridge failed to react'
                raise RuntimeError(message)

        result.on_reaction = reaction
        await result.run('iostats reactionerror --template v2')

    assert result.replies == []
    assert result.reactions == [
        (result.message_id, _HOURGLASS, True),
        (result.message_id, '269', True),
        (result.message_id, _HOURGLASS, False),
    ]


async def test_query_replies_without_waiting_for_pending_reaction_add(monkeypatch: pytest.MonkeyPatch) -> None:
    add_started = Event()
    allow_add_to_finish = Event()
    async with group_query(monkeypatch) as result:

        async def reaction(face: str, add: bool) -> None:  # noqa: FBT001
            if face == _HOURGLASS and add:
                add_started.set()
                await allow_add_to_finish.wait()

        result.on_reaction = reaction
        running = create_task(result.run('iostats plainplayer --template v2'))
        try:
            await wait_for(add_started.wait(), 2)
            await wait_for(running, 2)
            assert result.replies == [Message(MessageSegment.image(b'plainplayer'))]
            assert result.reactions == [(result.message_id, _HOURGLASS, True)]
        finally:
            allow_add_to_finish.set()

    assert result.reactions == [
        (result.message_id, _HOURGLASS, True),
        (result.message_id, _HOURGLASS, False),
    ]


async def test_hourglass_stays_on_original_until_slow_query_finishes(monkeypatch: pytest.MonkeyPatch) -> None:
    from nonebot_plugin_tetris_stats.games.tetrio import query  # noqa: PLC0415

    render_started = Event()
    allow_render = Event()
    added = Event()

    async def render(_player: 'Player') -> bytes:
        render_started.set()
        await allow_render.wait()
        return b'result'

    async with group_query(monkeypatch) as result:

        async def reaction(face: str, add: bool) -> None:  # noqa: FBT001
            if face == _HOURGLASS and add:
                added.set()

        result.on_reaction = reaction
        monkeypatch.setattr(query, 'make_query_image_v2', render)
        running = create_task(result.run('iostats plainplayer --template v2'))
        try:
            await wait_for(render_started.wait(), 2)
            await wait_for(added.wait(), 2)
            assert not result.replies
            assert result.reactions == [(result.message_id, _HOURGLASS, True)]
        finally:
            allow_render.set()
        await wait_for(running, 2)

    assert result.replies == [Message(MessageSegment.image(b'result'))]
    assert result.reactions == [
        (result.message_id, _HOURGLASS, True),
        (result.message_id, _HOURGLASS, False),
    ]


@pytest.mark.parametrize(
    ('command', 'error', 'recorded'),
    [
        ('iostats 我', '未找到绑定信息', 1),
        ('iorecord40l 我', '未找到绑定信息', 1),
        ('iorecordblitz 我', '未找到绑定信息', 1),
        ('iostats ~未登记', '用户名/ID不合法', 0),
        ('iorecord40l ~未登记', '用户名/ID不合法', 0),
        ('iorecordblitz ~未登记', '用户名/ID不合法', 0),
        ('ioalias list ~未登记', '用户名/ID不合法', 0),
    ],
)
async def test_failed_group_query_removes_hourglass(
    monkeypatch: pytest.MonkeyPatch, command: str, error: str, recorded: int
) -> None:
    from nonebot_plugin_orm import get_session  # noqa: PLC0415
    from sqlalchemy import func, select  # noqa: PLC0415

    from nonebot_plugin_tetris_stats.db.models import TriggerHistoricalDataV2  # noqa: PLC0415

    count_triggers = select(func.count()).select_from(TriggerHistoricalDataV2)
    async with get_session() as session:
        before = (await session.execute(count_triggers)).scalar_one()

    async with group_query(monkeypatch) as result:
        await result.run(command)
    assert result.replies == [Message(error)]
    async with get_session() as session:
        assert (await session.execute(count_triggers)).scalar_one() == before + recorded
    assert result.reactions == [
        (result.message_id, _HOURGLASS, True),
        (result.message_id, _HOURGLASS, False),
    ]


async def test_failed_send_removes_hourglass(monkeypatch: pytest.MonkeyPatch) -> None:
    async with group_query(monkeypatch) as result:
        result.send_error = RuntimeError('bridge failed to send')
        await result.run('iorecord40l plainplayer')
    assert result.replies == []
    assert result.reactions == [
        (result.message_id, _HOURGLASS, True),
        (result.message_id, _HOURGLASS, False),
    ]


@pytest.mark.parametrize(
    ('command', 'permission'),
    [
        ('iostats plainplayer', 'query'),
        ('iorecord40l plainplayer', 'record.sprint'),
        ('iorecordblitz plainplayer', 'record.blitz'),
        ('ioalias list plainplayer', 'alias.list'),
    ],
)
async def test_denied_group_query_removes_hourglass(
    monkeypatch: pytest.MonkeyPatch, command: str, permission: str
) -> None:
    from arclet.cithun import Permission  # type: ignore[import-untyped]  # noqa: PLC0415
    from nonebot_plugin_permission import system  # type: ignore[import-untyped]  # noqa: PLC0415
    from nonebot_plugin_uninfo import SupportScope  # noqa: PLC0415
    from nonebot_plugin_user import get_user  # noqa: PLC0415

    user_id = 31003
    user = await get_user(SupportScope.qq_client, str(user_id))
    subject = await system.get_or_create_user(f'user:{user.id}', user.name)
    await system.assign(subject, f'tetris.TETRIO.{permission}', Permission.NONE, deny_mask=Permission.AVAILABLE)
    async with group_query(monkeypatch) as result:
        await result.run(command, user_id=user_id)
    assert result.replies == [Message('你没有执行此命令的权限')]
    assert result.reactions == [
        (result.message_id, _HOURGLASS, True),
        (result.message_id, _HOURGLASS, False),
    ]


@pytest.mark.parametrize('fail_on_add', [True, False])
async def test_group_query_reply_survives_progress_bridge_failure(
    monkeypatch: pytest.MonkeyPatch, *, fail_on_add: bool
) -> None:
    async with group_query(monkeypatch) as result:

        async def reaction(face: str, add: bool) -> None:  # noqa: FBT001
            if face == _HOURGLASS and add is fail_on_add:
                message = 'bridge unavailable'
                raise RuntimeError(message)

        result.on_reaction = reaction
        await result.run('iostats plainplayer --template v2')

    assert result.replies == [Message(MessageSegment.image(b'plainplayer'))]
    assert result.reactions == [
        (result.message_id, _HOURGLASS, True),
        *([] if fail_on_add else [(result.message_id, _HOURGLASS, False)]),
    ]


@pytest.mark.parametrize(
    ('command', 'reply', 'face'),
    [
        ('ioalias add bad~alias plainplayer', '别名不能包含 ~。', '479'),
        ('top配置 --default-compare 7d', '配置成功', '478'),
        ('茶服配置 --default-compare 7d', '配置成功', '478'),
    ],
)
async def test_non_query_commands_react(monkeypatch: pytest.MonkeyPatch, command: str, reply: str, face: str) -> None:
    async with group_query(monkeypatch) as result:
        await result.run(command)
    assert result.replies == [Message(reply)]
    assert sorted(result.reactions) == [(result.message_id, '307', True), (result.message_id, face, True)]


@pytest.mark.parametrize(('updated', 'reply', 'face'), [(True, '模板更新成功', '478'), (False, '模板更新失败', '479')])
async def test_update_templates_reacts(
    monkeypatch: pytest.MonkeyPatch, reply: str, face: str, *, updated: bool
) -> None:
    from nonebot_plugin_tetris_stats.utils import templates  # noqa: PLC0415

    async def update(_: str) -> bool:
        return updated

    monkeypatch.setattr(templates, 'init_templates', update)
    monkeypatch.setattr(get_driver().config, 'superusers', {'31001'})
    async with group_query(monkeypatch) as result:
        await result.run('更新模板')
    assert result.replies == [Message(reply)]
    assert sorted(result.reactions) == [(result.message_id, '307', True), (result.message_id, face, True)]


async def test_denied_template_update_reacts_without_running_update(monkeypatch: pytest.MonkeyPatch) -> None:
    from nonebot_plugin_tetris_stats.utils import templates  # noqa: PLC0415

    check_tag = AsyncMock()
    update = AsyncMock()
    monkeypatch.setattr(templates, 'check_tag', check_tag)
    monkeypatch.setattr(templates, 'init_templates', update)
    monkeypatch.setattr(get_driver().config, 'superusers', set())
    async with group_query(monkeypatch) as result:
        await result.run('更新模板 --revision v1')
    check_tag.assert_not_awaited()
    update.assert_not_awaited()
    assert result.replies == []
    assert sorted(result.reactions) == [(result.message_id, '307', True), (result.message_id, '479', True)]


async def test_unrelated_matcher_does_not_react(monkeypatch: pytest.MonkeyPatch) -> None:
    from nonebot import on_fullmatch  # noqa: PLC0415

    matcher = on_fullmatch('其他命令', temp=True)

    @matcher.handle()
    async def _() -> None:
        await matcher.finish('其他命令的回复')

    async with group_query(monkeypatch) as result:
        await result.run('其他命令')
    assert result.replies == [Message('其他命令的回复')]
    assert result.reactions == []


async def test_milky_hourglass_uses_emoji_reaction_type(monkeypatch: pytest.MonkeyPatch) -> None:
    from types import SimpleNamespace  # noqa: PLC0415

    from nonebot.adapters import Event as AdapterEvent  # noqa: PLC0415

    from nonebot_plugin_tetris_stats import reactions  # noqa: PLC0415

    call_api = AsyncMock()
    bot = cast('Bot', SimpleNamespace(type='Milky', call_api=call_api))
    event = cast('AdapterEvent', object())
    monkeypatch.setattr(reactions, 'get_target', lambda *_: SimpleNamespace(id='12345'))
    monkeypatch.setattr(reactions, 'get_message_id', lambda *_: '321@group:12345')

    await reactions._set_query_progress(bot, event)  # noqa: SLF001
    await reactions._set_query_progress(bot, event, delete=True)  # noqa: SLF001

    assert [call.kwargs for call in call_api.await_args_list] == [
        {
            'group_id': 12345,
            'message_seq': 321,
            'reaction': _HOURGLASS,
            'reaction_type': 'emoji',
            'is_add': is_add,
        }
        for is_add in (True, False)
    ]
