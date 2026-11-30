from asyncio import FIRST_COMPLETED, get_running_loop, shield, wait
from typing import TYPE_CHECKING

from nonebot import get_driver, logger
from nonebot.adapters import Bot, Event
from nonebot.matcher import Matcher
from nonebot.message import run_postprocessor, run_preprocessor
from nonebot.params import Depends
from nonebot.typing import T_State
from nonebot_plugin_alconna import ALCONNA_RESULT
from nonebot_plugin_alconna.uniseg import message_reaction

from ...permission import COMMAND_ALLOWED_AT
from .. import alc

if TYPE_CHECKING:
    from asyncio import Future
    from collections.abc import AsyncIterator

_QUERY_PATHS = ('TETRIO.query', 'TETRIO.record.sprint', 'TETRIO.record.blitz', 'TETRIO.alias.list')
_COMPLETED_KEY = 'tetris_stats.tetrio.query_completed'


@logger.catch
async def _run_reactions(bot: Bot, event: Event, allowed_at: 'Future[float]', completed: 'Future[str | None]') -> None:
    try:
        await message_reaction('307', event=event, bot=bot)
        await wait((allowed_at, completed), return_when=FIRST_COMPLETED)
        if not completed.done():
            remaining = allowed_at.result() + 1.5 - get_running_loop().time()
            await wait((completed,), timeout=max(0, remaining))
            if not completed.done():
                await message_reaction('373', event=event, bot=bot)
    finally:
        if face := await shield(completed):
            await message_reaction(face, event=event, bot=bot)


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
    if matches.matched and any(matches.query(path) is not None for path in _QUERY_PATHS):
        loop = get_running_loop()
        allowed_at: Future[float] = loop.create_future()
        completed: Future[str | None] = loop.create_future()
        state[COMMAND_ALLOWED_AT] = allowed_at
        state[_COMPLETED_KEY] = completed
        get_driver().task_group.start_soon(_run_reactions, bot, event, allowed_at, completed)


@run_postprocessor
async def _(state: T_State, exception: Exception | None) -> None:
    completed: Future[str | None] | None = state.get(_COMPLETED_KEY)
    if completed is None:
        return
    allowed_at: Future[float] = state[COMMAND_ALLOWED_AT]
    if not allowed_at.done():
        completed.set_result(None)
    elif exception is not None:
        completed.set_result('479')
    else:
        completed.set_result('478')
