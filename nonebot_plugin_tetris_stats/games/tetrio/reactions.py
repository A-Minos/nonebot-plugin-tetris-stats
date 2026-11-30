from asyncio import FIRST_COMPLETED, get_running_loop, timeout, wait
from typing import TYPE_CHECKING

from nonebot import get_driver, logger
from nonebot.adapters import Bot, Event
from nonebot.matcher import Matcher
from nonebot.message import run_postprocessor, run_preprocessor
from nonebot.params import Depends
from nonebot.typing import T_State
from nonebot_plugin_alconna import ALCONNA_RESULT
from nonebot_plugin_alconna.uniseg import get_target, message_reaction

from ...permission import COMMAND_ALLOWED_AT
from .. import alc

if TYPE_CHECKING:
    from asyncio import Future
    from collections.abc import AsyncIterator

_DELAY = 1.5
_REACTION_TIMEOUT = 1.0
_RECEIVED_FACE = '307'
_WAITING_FACE = '373'
_SUCCESS_FACE = '478'
_FAILURE_FACE = '479'
_ALIAS_MATCH_FACE = '269'
_QQ_ADAPTERS = frozenset({'Milky', 'OneBot V11'})
_QUERY_PATHS = ('TETRIO.query', 'TETRIO.record.sprint', 'TETRIO.record.blitz', 'TETRIO.alias.list')
_COMPLETED_KEY = 'tetris_stats.tetrio.query_completed'
_FAILED_KEY = 'tetris_stats.tetrio.query_failed'
ALIAS_MATCHED_KEY = 'tetris_stats.tetrio.alias_matched'


def mark_query_failed(state: T_State) -> None:
    state[_FAILED_KEY] = True


async def _add_reaction(bot: Bot, event: Event, face: str) -> None:
    try:
        async with timeout(_REACTION_TIMEOUT):
            await message_reaction(face, event=event, bot=bot)
    except Exception as exc:  # noqa: BLE001
        logger.debug(f'TETR.IO query reaction unavailable: {type(exc).__name__}')


async def _run_reactions(
    bot: Bot, event: Event, allowed_at: 'Future[float]', alias_matched: 'Future[None]', completed: 'Future[str | None]'
) -> None:
    await _add_reaction(bot, event, _RECEIVED_FACE)
    await wait((allowed_at, completed), return_when=FIRST_COMPLETED)
    if allowed_at.done():
        loop = get_running_loop()
        deadline: float | None = allowed_at.result() + _DELAY
        pending: set[Future[None] | Future[str | None]] = {alias_matched, completed}
        while True:
            remaining = None if deadline is None else max(0, deadline - loop.time())
            done, pending = await wait(pending, timeout=remaining, return_when=FIRST_COMPLETED)
            if alias_matched in done:
                await _add_reaction(bot, event, _ALIAS_MATCH_FACE)
            if completed.done():
                break
            if not done:
                deadline = None
                await _add_reaction(bot, event, _WAITING_FACE)
    if face := await completed:
        await _add_reaction(bot, event, face)


def _can_react(bot: Bot, event: Event) -> bool:
    if bot.adapter.get_name() not in _QQ_ADAPTERS:
        return False
    try:
        target = get_target(event, bot)
    except Exception as exc:  # noqa: BLE001
        logger.debug(f'TETR.IO query reaction target unavailable: {type(exc).__name__}')
        return False
    return not target.private and not target.channel


async def _complete_cancelled_query(state: T_State) -> 'AsyncIterator[None]':
    try:
        yield
    finally:
        completed: Future[str | None] | None = state.get(_COMPLETED_KEY)
        if completed is not None and not completed.done():
            completed.set_result(None)


@run_preprocessor
async def _(
    bot: Bot,
    event: Event,
    matcher: Matcher,
    state: T_State,
    *,
    _cleanup: None = Depends(_complete_cancelled_query, use_cache=False),
) -> None:
    if not isinstance(matcher, alc):
        return
    matches = state[ALCONNA_RESULT].result
    if matches.matched and any(matches.query(path) is not None for path in _QUERY_PATHS) and _can_react(bot, event):
        loop = get_running_loop()
        allowed_at: Future[float] = loop.create_future()
        alias_matched: Future[None] = loop.create_future()
        completed: Future[str | None] = loop.create_future()
        state[COMMAND_ALLOWED_AT] = allowed_at
        state[ALIAS_MATCHED_KEY] = alias_matched
        state[_COMPLETED_KEY] = completed
        get_driver().task_group.start_soon(_run_reactions, bot, event, allowed_at, alias_matched, completed)


@run_postprocessor
async def _(state: T_State, exception: Exception | None) -> None:
    completed: Future[str | None] | None = state.get(_COMPLETED_KEY)
    if completed is None:
        return
    allowed_at: Future[float] = state[COMMAND_ALLOWED_AT]
    if not allowed_at.done():
        completed.set_result(None)
    elif exception is not None or state.get(_FAILED_KEY):
        completed.set_result(_FAILURE_FACE)
    else:
        completed.set_result(_SUCCESS_FACE)
