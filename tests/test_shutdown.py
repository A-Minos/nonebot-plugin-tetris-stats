# ruff: noqa: S101, PLC0415

import signal
from asyncio import CancelledError, Event, TaskGroup, create_task, sleep, timeout
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock

import pytest
from nonebot import get_driver
from nonebot.adapters.onebot.v11 import Bot

from .tetrio.test_query_progress import group_query

pytestmark = [pytest.mark.asyncio(loop_scope='session'), pytest.mark.usefixtures('tetrio_command_database')]


@pytest.fixture
def forwarded(monkeypatch: pytest.MonkeyPatch) -> Mock:
    from nonebot_plugin_wait_a_minute import Hook, Status

    monkeypatch.setattr(Hook, 'status', Status.NOT_RUNNING_YET)
    monkeypatch.setattr(Hook, 'tasks', [])
    monkeypatch.setattr(Hook, 'callback', None)
    send = Mock()
    monkeypatch.setattr(signal, 'raise_signal', send)
    return send


@pytest.mark.parametrize(
    'command', ['io查 scdhh --template v2', 'io记录blitz scdhh', 'tstats --help', '更新模板', '更新模板 --revision']
)
async def test_shutdown_waits_for_last_reply(monkeypatch: pytest.MonkeyPatch, forwarded: Mock, command: str) -> None:
    from nonebot_plugin_wait_a_minute import Hook, Status

    from nonebot_plugin_tetris_stats.utils import help as help_module
    from nonebot_plugin_tetris_stats.utils import templates

    monkeypatch.setattr(get_driver().config, 'superusers', {'31001'})
    update = AsyncMock(return_value=True)
    monkeypatch.setattr(templates, 'init_templates', update)
    monkeypatch.setattr(help_module, 'render_image', AsyncMock(return_value=b'help'))
    entered, release = Event(), Event()

    async with group_query(monkeypatch) as result, TaskGroup() as group:

        async def call_api(api: str, **data: object) -> object:
            if api == 'send_msg':
                entered.set()
                await release.wait()
            return await result.call_api(api, **data)

        monkeypatch.setattr(Bot, 'call_api', staticmethod(call_api))
        group.create_task(result.run(command))
        await entered.wait()
        Hook.sig_handle(Mock())(signal.SIGTERM, None)
        assert Hook.callback is not None
        await sleep(0)
        forwarded.assert_not_called()
        await result.run('io查 another --template v2')
        assert len(result.reactions) == 1
        release.set()
        await Hook.callback
        assert len(result.replies) == 1
        assert Hook.status == Status.FINISHED
        forwarded.assert_called_once_with(signal.SIGTERM)
        await result.run('更新模板')
        assert len(result.replies) == 1
        assert update.await_count == int(command == '更新模板')


@pytest.mark.parametrize('answered', [False, True])
async def test_shutdown_cancels_only_pending_unbind(
    monkeypatch: pytest.MonkeyPatch, forwarded: Mock, *, answered: bool
) -> None:
    from nonebot_plugin_wait_a_minute import Hook

    from nonebot_plugin_tetris_stats.games.top import unbind

    prompt, entered, release = Event(), Event(), Event()

    async def render(_data: object) -> bytes:
        entered.set()
        await release.wait()
        return b'unbind-image'

    remove = AsyncMock()
    monkeypatch.setattr(unbind, 'query_bind_info', AsyncMock(return_value=SimpleNamespace(game_account='test')))
    monkeypatch.setattr(
        unbind, 'Player', lambda **_: SimpleNamespace(user=AsyncMock(return_value=SimpleNamespace(user_name='test'))())
    )
    monkeypatch.setattr(unbind, 'get_avatar', AsyncMock(return_value='avatar'))
    monkeypatch.setattr(unbind, 'render_image', render)
    monkeypatch.setattr(unbind, 'remove_bind', remove)
    async with group_query(monkeypatch) as result, TaskGroup() as group:

        async def call_api(api: str, **data: object) -> object:
            if api == 'get_login_info':
                return {'user_id': 1, 'nickname': 'bot'}
            if api == 'send_msg':
                prompt.set()
            return await result.call_api(api, **data)

        monkeypatch.setattr(Bot, 'call_api', staticmethod(call_api))
        group.create_task(result.run('top解绑'))
        await prompt.wait()
        if answered:
            await result.run('是')
            await entered.wait()
        Hook.sig_handle(Mock())(signal.SIGTERM, None)
        assert Hook.callback is not None
        if answered:
            await sleep(0)
            forwarded.assert_not_called()
            release.set()
        await Hook.callback
        forwarded.assert_called_once_with(signal.SIGTERM)
        assert len(result.replies) == 1 + int(answered)
        assert remove.await_count == int(answered)


async def test_unbind_propagates_parent_cancellation(monkeypatch: pytest.MonkeyPatch) -> None:
    from nonebot_plugin_tetris_stats.utils import shutdown

    waiting = Event()

    async def confirm(_message: str, _options: list[str]) -> None:
        waiting.set()
        await Event().wait()

    monkeypatch.setattr(shutdown, 'waiter_suggest', confirm)
    async with timeout(3):
        task = create_task(shutdown.suggest('?', ['yes']))
        await waiting.wait()
        task.cancel()
        with pytest.raises(CancelledError):
            await task
