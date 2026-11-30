from asyncio import Event as AsyncEvent
from asyncio import get_running_loop, timeout, wait
from typing import TYPE_CHECKING

from nonebot import get_driver, logger
from nonebot.adapters import Bot, Event
from nonebot.matcher import Matcher
from nonebot.message import run_postprocessor, run_preprocessor
from nonebot.params import Depends
from nonebot.typing import T_State
from nonebot_plugin_alconna import ALCONNA_RESULT
from nonebot_plugin_alconna.uniseg import get_target, message_reaction

from .. import alc

if TYPE_CHECKING:
    from asyncio import Future
    from collections.abc import AsyncGenerator

_DELAY = 1.5
_REACTION_TIMEOUT = 1.0
_RECEIVED_FACE = '307'
_WAITING_FACE = '373'
_SUCCESS_FACE = '478'
_FAILURE_FACE = '479'
_ALIAS_MATCH_FACE = '269'
_QQ_ADAPTERS = frozenset({'Milky', 'OneBot V11'})
_QUERY_PATHS = ('TETRIO.query', 'TETRIO.record.sprint', 'TETRIO.record.blitz', 'TETRIO.alias.list')
_RECEIVED_KEY = 'tetris_stats.tetrio.query_received'
_STATE_KEY = 'tetris_stats.tetrio.query_reactions'
_FAILED_KEY = 'tetris_stats.tetrio.query_failed'
_ALIAS_MATCHED_KEY = 'tetris_stats.tetrio.alias_matched'


def mark_alias_matched(state: T_State) -> None:
    state[_ALIAS_MATCHED_KEY] = True


def mark_query_failed(state: T_State) -> None:
    state[_FAILED_KEY] = True


async def _add_reaction(bot: Bot, event: Event, face: str) -> None:
    try:
        async with timeout(_REACTION_TIMEOUT):
            await message_reaction(face, event=event, bot=bot)
    except Exception as exc:  # noqa: BLE001
        logger.debug(f'TETR.IO query reaction unavailable: {type(exc).__name__}')


async def _acknowledge(bot: Bot, event: Event, received: AsyncEvent) -> None:
    try:
        await _add_reaction(bot, event, _RECEIVED_FACE)
    finally:
        received.set()


async def _run_reactions(
    bot: Bot, event: Event, received: AsyncEvent, completed: 'Future[tuple[str, ...]]', deadline: float
) -> None:
    await received.wait()
    await wait((completed,), timeout=max(0, deadline - get_running_loop().time()))
    if not completed.done():
        await _add_reaction(bot, event, _WAITING_FACE)
    for face in await completed:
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


@run_preprocessor
async def _(bot: Bot, event: Event, matcher: Matcher, state: T_State) -> None:
    if not isinstance(matcher, alc):
        return
    matches = state[ALCONNA_RESULT].result
    if matches.matched and any(matches.query(path) is not None for path in _QUERY_PATHS) and _can_react(bot, event):
        received = AsyncEvent()
        state[_RECEIVED_KEY] = received
        get_driver().task_group.start_soon(_acknowledge, bot, event, received)


async def _start_query_reactions(bot: Bot, event: Event, state: T_State) -> 'AsyncGenerator[None]':
    received: AsyncEvent | None = state.get(_RECEIVED_KEY)
    if received is None:
        yield
        return

    loop = get_running_loop()
    completed: Future[tuple[str, ...]] = loop.create_future()
    state[_STATE_KEY] = completed
    get_driver().task_group.start_soon(_run_reactions, bot, event, received, completed, loop.time() + _DELAY)
    try:
        yield
    finally:
        # A cancelled query has no terminal reaction.
        if not completed.done():
            completed.set_result(())


query_reactions = (Depends(_start_query_reactions),)


@run_postprocessor
async def _(state: T_State, exception: Exception | None) -> None:
    completed: Future[tuple[str, ...]] | None = state.get(_STATE_KEY)
    if completed is None:
        return
    faces: tuple[str, ...]
    if exception is not None or state.get(_FAILED_KEY):
        faces = (_FAILURE_FACE,)
    else:
        faces = (_SUCCESS_FACE, _ALIAS_MATCH_FACE) if state.get(_ALIAS_MATCHED_KEY) else (_SUCCESS_FACE,)
    completed.set_result(faces)
