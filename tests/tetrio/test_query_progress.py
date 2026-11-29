# ruff: noqa: S101

from asyncio import Event as AsyncEvent
from asyncio import wait_for
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, call

import pytest
from nonebot.adapters import Bot, Event

pytestmark = pytest.mark.asyncio(loop_scope='session')


@pytest.fixture
def query_context(monkeypatch: pytest.MonkeyPatch) -> tuple[Bot, Event, AsyncMock]:
    from nonebot_plugin_tetris_stats.games.tetrio.query import progress  # noqa: PLC0415

    bot = MagicMock(spec=Bot)
    bot.adapter = MagicMock()
    bot.adapter.get_name.return_value = 'Milky'
    event = MagicMock(spec=Event)
    target = SimpleNamespace(private=False, channel=False)
    reaction = AsyncMock()
    monkeypatch.setattr(progress, 'get_target', MagicMock(return_value=target))
    monkeypatch.setattr(progress, 'message_reaction', reaction)
    return bot, event, reaction


async def test_fast_query_does_not_react(query_context: tuple[Bot, Event, AsyncMock]) -> None:
    from nonebot_plugin_tetris_stats.games.tetrio.query import progress  # noqa: PLC0415

    bot, event, reaction = query_context
    async with progress.query_progress(bot, event):
        pass
    reaction.assert_not_awaited()


async def test_slow_query_clears_reaction_on_error(
    query_context: tuple[Bot, Event, AsyncMock], monkeypatch: pytest.MonkeyPatch
) -> None:
    from nonebot_plugin_tetris_stats.games.tetrio.query import progress  # noqa: PLC0415

    bot, event, reaction = query_context
    posted = AsyncEvent()
    monkeypatch.setattr(progress, '_DELAY', 0.0)
    reaction.side_effect = lambda *_args, **_kwargs: posted.set()
    error = 'query failed'
    with pytest.raises(ValueError, match=error):
        async with progress.query_progress(bot, event):
            await wait_for(posted.wait(), 1)
            raise ValueError(error)
    assert reaction.await_args_list == [
        call('373', event=event, bot=bot, delete=False),
        call('373', event=event, bot=bot, delete=True),
    ]


async def test_reaction_failure_does_not_fail_query(
    query_context: tuple[Bot, Event, AsyncMock], monkeypatch: pytest.MonkeyPatch
) -> None:
    from nonebot_plugin_tetris_stats.games.tetrio.query import progress  # noqa: PLC0415

    bot, event, reaction = query_context
    attempted = AsyncEvent()
    error = 'bridge unavailable'

    def fail(*_args: object, **_kwargs: object) -> None:
        attempted.set()
        raise RuntimeError(error)

    monkeypatch.setattr(progress, '_DELAY', 0.0)
    reaction.side_effect = fail
    async with progress.query_progress(bot, event):
        await wait_for(attempted.wait(), 1)
    reaction.assert_awaited_once_with('373', event=event, bot=bot, delete=False)


async def test_alias_match_leaves_handshake_on_original_message(
    query_context: tuple[Bot, Event, AsyncMock],
) -> None:
    from nonebot_plugin_tetris_stats.games.tetrio.query import progress  # noqa: PLC0415

    bot, event, reaction = query_context
    await progress.mark_alias_match(bot, event)
    reaction.assert_awaited_once_with('78', event=event, bot=bot, delete=False)


async def test_alias_match_skips_private(
    query_context: tuple[Bot, Event, AsyncMock], monkeypatch: pytest.MonkeyPatch
) -> None:
    from nonebot_plugin_tetris_stats.games.tetrio.query import progress  # noqa: PLC0415

    bot, event, reaction = query_context
    monkeypatch.setattr(progress, 'get_target', MagicMock(return_value=SimpleNamespace(private=True, channel=False)))
    await progress.mark_alias_match(bot, event)
    reaction.assert_not_awaited()
