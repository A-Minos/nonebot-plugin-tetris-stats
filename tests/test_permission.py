from collections.abc import AsyncIterator, Iterator
from datetime import UTC, datetime
from itertools import count
from typing import TYPE_CHECKING

import pytest
from arclet.cithun import Permission, User  # type: ignore[import-untyped]
from nonebot import get_adapter
from nonebot.adapters.onebot.v11 import Adapter, Bot, Message, MessageSegment, PrivateMessageEvent
from nonebot.adapters.onebot.v11.event import Sender
from nonebot.message import handle_event
from sqlalchemy import select
from tarina.lang import lang  # type: ignore[import-untyped]

if TYPE_CHECKING:
    from nonebot_plugin_tetris_stats.games.tetrio.api import Player
    from nonebot_plugin_tetris_stats.games.tetrio.api.player import RecordType

pytestmark = pytest.mark.usefixtures('mock_reactions')

USER_IDS = count(1000)
MESSAGE_IDS = count(1000)
DENIED = '你没有执行此命令的权限'


@pytest.fixture(scope='session')
async def permission_database(after_nonebot_init: None) -> AsyncIterator[None]:  # noqa: ARG001
    from nonebot_plugin_orm import Model, get_session  # noqa: PLC0415
    from nonebot_plugin_permission import system  # type: ignore[import-untyped]  # noqa: PLC0415

    async with get_session() as session:
        connection = await session.connection()
        engine = connection.engine
        await connection.run_sync(Model.metadata.create_all)
        await session.commit()
    await system.load()
    yield
    await engine.dispose()


@pytest.fixture
async def permission_user(permission_database: None) -> tuple[int, User]:  # noqa: ARG001
    from nonebot_plugin_permission import system  # noqa: PLC0415
    from nonebot_plugin_uninfo import SupportScope  # noqa: PLC0415
    from nonebot_plugin_user import get_user  # noqa: PLC0415

    platform_id = next(USER_IDS)
    user = await get_user(SupportScope.qq_client, str(platform_id))
    subject = await system.get_or_create_user(f'user:{user.id}', user.name)
    return platform_id, subject


@pytest.fixture(autouse=True)
def chinese_locale() -> Iterator[None]:
    previous = lang.current
    lang.select('zh-CN')
    yield
    lang.select(previous)


@pytest.fixture
def query_images(monkeypatch: pytest.MonkeyPatch) -> list[str]:
    from nonebot_plugin_tetris_stats.games.tetrio import query  # noqa: PLC0415

    calls: list[str] = []

    async def render_query(_player: 'Player') -> bytes:
        calls.append('query')
        return b'query-image'

    monkeypatch.setattr(query, 'make_query_image_v2', render_query)
    return calls


@pytest.fixture
def record_images(monkeypatch: pytest.MonkeyPatch) -> list[str]:
    from nonebot_plugin_tetris_stats.games.tetrio.record import blitz, sprint  # noqa: PLC0415

    calls: list[str] = []

    async def render_blitz(_player: 'Player', _record_type: 'RecordType | None', _index: int | None) -> bytes:
        calls.append('blitz')
        return b'blitz-image'

    async def render_sprint(_player: 'Player', _record_type: 'RecordType | None', _index: int | None) -> bytes:
        calls.append('sprint')
        return b'sprint-image'

    monkeypatch.setattr(blitz, 'make_blitz_image', render_blitz)
    monkeypatch.setattr(sprint, 'make_sprint_image', render_sprint)
    return calls


async def send_command(
    monkeypatch: pytest.MonkeyPatch, platform_id: int, command: str, expected: str | Message
) -> None:
    message = Message(command)
    command_event = PrivateMessageEvent(
        time=0,
        self_id=1,
        post_type='message',
        sub_type='friend',
        user_id=platform_id,
        message_type='private',
        message_id=next(MESSAGE_IDS),
        message=message,
        original_message=message,
        raw_message=command,
        font=0,
        sender=Sender(user_id=platform_id, nickname='permission-test'),
        to_me=True,
    )
    replies: list[Message] = []

    async def send(
        _bot: Bot, event: PrivateMessageEvent, message: str | Message | MessageSegment, **_: object
    ) -> dict[str, int]:
        assert event is command_event  # noqa: S101
        replies.append(Message(message))
        return {'message_id': event.message_id}

    with monkeypatch.context() as patch:
        patch.setattr(Bot, 'send', send)
        await handle_event(Bot(get_adapter(Adapter), '1'), command_event)
    assert replies == [Message(expected)]  # noqa: S101


@pytest.mark.parametrize(
    'command',
    [
        'tstats TETR.IO query scdhh --template v2',
        'tstats TETRIO query scdhh --template v2',
        'tstats tetr.io query scdhh --template v2',
        'tstats tetrio query scdhh --template v2',
        'tstats io query scdhh --template v2',
        'tetris-stats io query scdhh --template v2',
        'io查 scdhh --template v2',
    ],
)
async def test_query_aliases_obey_the_same_permission(
    monkeypatch: pytest.MonkeyPatch, permission_user: tuple[int, User], query_images: list[str], command: str
) -> None:
    from nonebot_plugin_permission import system  # noqa: PLC0415

    platform_id, subject = permission_user
    await system.assign(subject, 'tetris.TETRIO.query', Permission.NONE, deny_mask=Permission.AVAILABLE)
    await send_command(monkeypatch, platform_id, command, DENIED)
    assert query_images == []  # noqa: S101

    await system.suset(subject, 'tetris.TETRIO.query', Permission.NONE, deny=True)
    await send_command(monkeypatch, platform_id, command, Message(MessageSegment.image(b'query-image')))
    assert query_images == ['query']  # noqa: S101


async def test_default_permission_allows_query(
    monkeypatch: pytest.MonkeyPatch, permission_user: tuple[int, User], query_images: list[str]
) -> None:
    platform_id, _ = permission_user
    await send_command(
        monkeypatch, platform_id, 'io查 scdhh --template v2', Message(MessageSegment.image(b'query-image'))
    )
    assert query_images == ['query']  # noqa: S101


async def test_permission_denial_uses_selected_language(
    monkeypatch: pytest.MonkeyPatch, permission_user: tuple[int, User], query_images: list[str]
) -> None:
    from nonebot_plugin_permission import system  # noqa: PLC0415

    platform_id, subject = permission_user
    await system.assign(subject, 'tetris.TETRIO.query', Permission.NONE, deny_mask=Permission.AVAILABLE)
    lang.select('en-US')
    await send_command(
        monkeypatch, platform_id, 'io查 scdhh --template v2', 'You do not have permission to execute this command.'
    )
    assert query_images == []  # noqa: S101


@pytest.mark.parametrize('command', ['tstats io record scdhh --40l', 'io记录40l scdhh'])
async def test_sprint_denial_does_not_block_blitz(
    monkeypatch: pytest.MonkeyPatch, permission_user: tuple[int, User], record_images: list[str], command: str
) -> None:
    from nonebot_plugin_permission import system  # noqa: PLC0415

    platform_id, subject = permission_user
    await system.assign(subject, 'tetris.TETRIO.record.sprint', Permission.NONE, deny_mask=Permission.AVAILABLE)
    await send_command(monkeypatch, platform_id, command, DENIED)
    assert record_images == []  # noqa: S101

    await send_command(monkeypatch, platform_id, 'io记录blitz scdhh', Message(MessageSegment.image(b'blitz-image')))
    assert record_images == ['blitz']  # noqa: S101

    await system.suset(subject, 'tetris.TETRIO.record.sprint', Permission.NONE, deny=True)
    await send_command(monkeypatch, platform_id, command, Message(MessageSegment.image(b'sprint-image')))
    assert record_images == ['blitz', 'sprint']  # noqa: S101


@pytest.mark.parametrize(
    ('resource', 'command', 'game'),
    [
        ('tetris.TETRIO.config', 'tstats io config --default-compare 7d', 'IO'),
        ('tetris.TETRIO.config', 'io配置 --default-compare 7d', 'IO'),
        ('tetris.TOP.config', 'tstats TOP config --default-compare 7d', 'TOP'),
        ('tetris.TOP.config', 'top配置 --default-compare 7d', 'TOP'),
        ('tetris.TOS.config', 'tstats TOS config --default-compare 7d', 'TOS'),
        ('tetris.TOS.config', '茶服配置 --default-compare 7d', 'TOS'),
    ],
)
async def test_game_config_permissions_protect_persisted_settings(
    monkeypatch: pytest.MonkeyPatch, permission_user: tuple[int, User], resource: str, command: str, game: str
) -> None:
    from datetime import timedelta  # noqa: PLC0415

    from nonebot_plugin_orm import get_session  # noqa: PLC0415
    from nonebot_plugin_permission import system  # noqa: PLC0415
    from nonebot_plugin_uninfo import SupportScope  # noqa: PLC0415
    from nonebot_plugin_user import get_user  # noqa: PLC0415

    from nonebot_plugin_tetris_stats.games.tetrio.models import TETRIOUserConfig  # noqa: PLC0415
    from nonebot_plugin_tetris_stats.games.top.models import TOPUserConfig  # noqa: PLC0415
    from nonebot_plugin_tetris_stats.games.tos.models import TOSUserConfig  # noqa: PLC0415

    models: dict[str, type[TETRIOUserConfig | TOPUserConfig | TOSUserConfig]] = {
        'IO': TETRIOUserConfig,
        'TOP': TOPUserConfig,
        'TOS': TOSUserConfig,
    }
    model = models[game]
    platform_id, subject = permission_user
    user = await get_user(SupportScope.qq_client, str(platform_id))
    await system.assign(subject, resource, Permission.NONE, deny_mask=Permission.AVAILABLE)
    await send_command(monkeypatch, platform_id, command, DENIED)
    async with get_session() as session:
        assert await session.get(model, user.id) is None  # noqa: S101

    await system.suset(subject, resource, Permission.NONE, deny=True)
    await send_command(monkeypatch, platform_id, command, Message('配置成功'))
    async with get_session() as session:
        compare_delta = await session.scalar(select(model.compare_delta).where(model.id == user.id))
        assert compare_delta == timedelta(days=7)  # noqa: S101


async def test_non_discord_verify_still_requires_permission(
    monkeypatch: pytest.MonkeyPatch, permission_user: tuple[int, User]
) -> None:
    from nonebot_plugin_permission import system  # noqa: PLC0415

    platform_id, subject = permission_user
    await system.assign(subject, 'tetris.TETRIO.verify', Permission.NONE, deny_mask=Permission.AVAILABLE)
    await send_command(monkeypatch, platform_id, 'io验证', DENIED)

    await system.suset(subject, 'tetris.TETRIO.verify', Permission.NONE, deny=True)
    await send_command(monkeypatch, platform_id, 'io验证', Message('目前仅支持 Discord 账号验证'))


async def test_mask_commands_require_explicit_permission(
    monkeypatch: pytest.MonkeyPatch, permission_user: tuple[int, User]
) -> None:
    from nonebot_plugin_permission import system  # noqa: PLC0415

    uid = '0123456789abcdef01234567'
    platform_id, subject = permission_user
    await send_command(monkeypatch, platform_id, f'io屏蔽 {uid}', DENIED)

    await system.assign(subject, 'tetris.TETRIO.mask.*', Permission.VISIT | Permission.AVAILABLE)
    await send_command(monkeypatch, platform_id, f'io屏蔽 {uid} 头像 bio', Message(f'{uid} 当前屏蔽字段: 头像, 简介'))
    await send_command(monkeypatch, platform_id, 'io屏蔽列表', Message(f'{uid}: 头像, 简介'))
    await send_command(monkeypatch, platform_id, f'io解屏蔽 {uid} avatar', Message(f'{uid} 当前屏蔽字段: 简介'))
    await send_command(
        monkeypatch,
        platform_id,
        f'io屏蔽 {uid} 脚',
        Message('未知字段: 脚\n可用字段: name (名字), avatar (头像), banner (横幅), bio (简介), country (国旗)'),
    )
    await send_command(monkeypatch, platform_id, f'io解屏蔽 {uid}', Message(f'{uid} 当前屏蔽字段: 无'))
    await send_command(monkeypatch, platform_id, 'io屏蔽列表', Message('暂无被屏蔽的玩家'))


@pytest.mark.parametrize(
    'operation',
    ['create pending', 'delete pending', 'add pending user_1', 'remove pending user_1'],
)
async def test_group_management_denied_by_default(
    monkeypatch: pytest.MonkeyPatch, permission_user: tuple[int, User], operation: str
) -> None:
    platform_id, _ = permission_user
    await send_command(monkeypatch, platform_id, f'iogroup {operation}', DENIED)


async def test_group_commands_manage_users_by_uid_and_render_snapshot(
    monkeypatch: pytest.MonkeyPatch, permission_user: tuple[int, User]
) -> None:
    from types import SimpleNamespace  # noqa: PLC0415
    from unittest.mock import AsyncMock  # noqa: PLC0415

    from nonebot_plugin_orm import get_session  # noqa: PLC0415
    from nonebot_plugin_permission import system  # noqa: PLC0415

    from nonebot_plugin_tetris_stats.games.tetrio import groups  # noqa: PLC0415
    from nonebot_plugin_tetris_stats.games.tetrio.models import (  # noqa: PLC0415
        TETRIODisplayMask,
        TETRIOPlayerGroupMember,
    )
    from tests.tetrio.test_list import make_entry, make_snapshot  # noqa: PLC0415

    platform_id, subject = permission_user
    for operation in ('create', 'delete', 'add', 'remove'):
        await system.assign(subject, f'tetris.TETRIO.group.{operation}', Permission.AVAILABLE)

    uid_a, uid_b, uid_c, outsider = (f'{i:024x}' for i in range(1, 5))

    class MockPlayer:
        def __init__(self, uid: str) -> None:
            self.uid = uid

        @property
        async def user(self) -> SimpleNamespace:
            return SimpleNamespace(ID=self.uid)

    def lookup(name: str) -> MockPlayer:
        return MockPlayer({'first_name': uid_a, 'renamed_a': uid_a, 'second_name': uid_b, 'no_rank': uid_c}[name])

    monkeypatch.setattr(groups, 'get_player', lookup)
    render = AsyncMock(return_value=b'group-image')
    monkeypatch.setattr(groups, 'render_league_list', render)

    name = '示例 小组'
    target = f'"{name}"'
    await send_command(monkeypatch, platform_id, f'iogroup create {target}', f'已创建玩家分组 {name}。')
    await send_command(monkeypatch, platform_id, f'iogroup create {target}', f'玩家分组 {name} 已存在。')
    await send_command(monkeypatch, platform_id, 'iogroup list', name)
    await send_command(monkeypatch, platform_id, f'iogroup show {target}', f'玩家分组 {name} 暂无成员。')

    for account in ('first_name', 'second_name', 'no_rank'):
        await send_command(
            monkeypatch, platform_id, f'iogroup add {target} {account}', f'已将该玩家添加到分组 {name}。'
        )
    await send_command(monkeypatch, platform_id, f'iogroup add {target} renamed_a', f'该玩家已在分组 {name} 中。')

    async with get_session() as session:
        session.add(
            make_snapshot(
                [make_entry(uid_a, tr=14000), make_entry(uid_b, tr=15000), make_entry(outsider, tr=16000)],
                when=datetime(2026, 8, 30, tzinfo=UTC),
                request_id=912,
            )
        )
        await session.commit()

    await send_command(
        monkeypatch,
        platform_id,
        f'iogroup show {target}',
        Message(f'{name} · 联赛快照含 2/3 名成员 · 第 1/1 页\n')
        + MessageSegment.image(b'group-image')
        + MessageSegment.text(f'\n以下成员不在联赛快照中（UID）：\n{uid_c}'),  # noqa: RUF001
    )
    ranked = render.await_args.args[0]
    assert [entry.id for entry in ranked] == [uid_b, uid_a]  # noqa: S101
    await send_command(monkeypatch, platform_id, f'iogroup show {target} --page 2', '请输入 1 到 1 之间的页码。')
    async with get_session() as session:
        session.add(TETRIODisplayMask(uid=uid_c, field='name'))
        await session.commit()
    monkeypatch.setattr(groups, '_PAGE_SIZE', 2)
    from nonebot_plugin_tetris_stats.i18n import Lang  # noqa: PLC0415

    await send_command(
        monkeypatch,
        platform_id,
        f'iogroup show {target} --page 2',
        f'{name} · 联赛快照含 2/3 名成员 · 第 2/2 页\n\n{Lang.player_group.missing_entries()}\n{Lang.mask.name()}',
    )
    render.assert_awaited_once()

    await send_command(monkeypatch, platform_id, f'iogroup remove {target} {uid_a}', f'已将该玩家移出分组 {name}。')
    await send_command(monkeypatch, platform_id, f'iogroup remove {target} {uid_a}', f'该玩家不在分组 {name} 中。')
    await send_command(monkeypatch, platform_id, f'iogroup delete {target}', f'已删除玩家分组 {name}。')
    await send_command(monkeypatch, platform_id, f'iogroup show {target}', f'没有名为 {name} 的玩家分组。')
    async with get_session() as session:
        assert not (  # noqa: S101
            await session.scalars(select(TETRIOPlayerGroupMember).where(TETRIOPlayerGroupMember.name == name))
        ).all()
