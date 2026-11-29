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


@pytest.mark.parametrize('alias_match', [False, True])
async def test_fast_query_leaves_only_terminal_reactions(
    query_context: tuple[Bot, Event, AsyncMock], *, alias_match: bool
) -> None:
    from nonebot_plugin_tetris_stats.games.tetrio.query import progress  # noqa: PLC0415

    bot, event, reaction = query_context
    async with progress.query_progress(bot, event) as feedback:
        feedback.success = True
        feedback.alias_match = alias_match
    expected = [
        call('307', event=event, bot=bot, delete=False),
        call('307', event=event, bot=bot, delete=True),
        call('478', event=event, bot=bot, delete=False),
    ]
    if alias_match:
        expected.append(call('269', event=event, bot=bot, delete=False))
    assert reaction.await_args_list == expected


async def test_slow_query_clears_progress_and_marks_error(
    query_context: tuple[Bot, Event, AsyncMock], monkeypatch: pytest.MonkeyPatch
) -> None:
    from nonebot_plugin_tetris_stats.games.tetrio.query import progress  # noqa: PLC0415

    bot, event, reaction = query_context
    posted = AsyncEvent()
    monkeypatch.setattr(progress, '_DELAY', 0.0)

    def note_waiting(face: str, *, delete: bool, **_kwargs: object) -> None:
        if face == '373' and not delete:
            posted.set()

    reaction.side_effect = note_waiting
    error = 'query failed'
    with pytest.raises(ValueError, match=error):
        async with progress.query_progress(bot, event):
            await wait_for(posted.wait(), 1)
            raise ValueError(error)
    assert reaction.await_args_list == [
        call('307', event=event, bot=bot, delete=False),
        call('307', event=event, bot=bot, delete=True),
        call('373', event=event, bot=bot, delete=False),
        call('373', event=event, bot=bot, delete=True),
        call('479', event=event, bot=bot, delete=False),
    ]


async def test_reaction_failure_does_not_fail_query(query_context: tuple[Bot, Event, AsyncMock]) -> None:
    from nonebot_plugin_tetris_stats.games.tetrio.query import progress  # noqa: PLC0415

    bot, event, reaction = query_context
    reaction.side_effect = RuntimeError('bridge unavailable')
    async with progress.query_progress(bot, event) as feedback:
        feedback.success = True
    assert reaction.await_args_list == [
        call('307', event=event, bot=bot, delete=False),
        call('478', event=event, bot=bot, delete=False),
    ]


async def test_query_skips_reactions_for_private_chat(
    query_context: tuple[Bot, Event, AsyncMock], monkeypatch: pytest.MonkeyPatch
) -> None:
    from nonebot_plugin_tetris_stats.games.tetrio.query import progress  # noqa: PLC0415

    bot, event, reaction = query_context
    monkeypatch.setattr(progress, 'get_target', MagicMock(return_value=SimpleNamespace(private=True, channel=False)))
    async with progress.query_progress(bot, event) as feedback:
        feedback.success = True
        feedback.alias_match = True
    reaction.assert_not_awaited()
