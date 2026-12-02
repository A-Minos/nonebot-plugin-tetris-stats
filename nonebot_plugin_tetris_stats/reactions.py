from asyncio import get_running_loop, shield, wait
from typing import TYPE_CHECKING

from nonebot import get_driver, logger
from nonebot.adapters import Bot, Event
from nonebot.matcher import Matcher
from nonebot.message import run_postprocessor, run_preprocessor
from nonebot.params import Depends
from nonebot.typing import T_State
from nonebot_plugin_alconna.uniseg import message_reaction

if TYPE_CHECKING:
    from asyncio import Future
    from collections.abc import AsyncIterator

_COMPLETED_KEY = 'tetris_stats.command_completed'


def mark_command_failed(state: T_State) -> None:
    completed: Future[bool | None] | None = state.get(_COMPLETED_KEY)
    if completed is not None:
        completed.set_result(False)


@logger.catch
async def _run_reactions(bot: Bot, event: Event, busy_at: float, completed: 'Future[bool | None]') -> None:
    try:
        await message_reaction('307', event=event, bot=bot)
        await wait((completed,), timeout=max(0, busy_at - get_running_loop().time()))
        if not completed.done():
            await message_reaction('373', event=event, bot=bot)
    finally:
        succeeded = await shield(completed)
        if succeeded is not None:
            await message_reaction('478' if succeeded else '479', event=event, bot=bot)


async def _complete_cancelled_command(state: T_State) -> 'AsyncIterator[None]':
    try:
        yield
    finally:
        completed: Future[bool | None] | None = state.get(_COMPLETED_KEY)
        if completed is not None and not completed.done():
            completed.set_result(None)


@run_preprocessor
async def _(
    bot: Bot,
    event: Event,
    matcher: Matcher,
    state: T_State,
    *,
    _cleanup: None = Depends(_complete_cancelled_command, use_cache=False),
) -> None:
    plugin = matcher.plugin
    if plugin is None or plugin.module_name != __package__:
        return
    loop = get_running_loop()
    completed: Future[bool | None] = loop.create_future()
    state[_COMPLETED_KEY] = completed
    get_driver().task_group.start_soon(_run_reactions, bot, event, loop.time() + 1.5, completed)


@run_postprocessor
async def _(state: T_State, exception: Exception | None) -> None:
    completed: Future[bool | None] | None = state.get(_COMPLETED_KEY)
    if completed is not None and not completed.done():
        completed.set_result(exception is None)
