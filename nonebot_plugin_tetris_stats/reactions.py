from asyncio import FIRST_COMPLETED, get_running_loop, shield, wait
from dataclasses import dataclass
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

_STATE_KEY = 'tetris_stats.command_reactions'


@dataclass
class _CommandReactions:
    allowed_at: 'Future[float]'
    completed: 'Future[bool | None]'


def allow_command_reactions(state: T_State) -> None:
    reactions: _CommandReactions | None = state.get(_STATE_KEY)
    if reactions is not None and not reactions.allowed_at.done():
        reactions.allowed_at.set_result(get_running_loop().time())


@logger.catch
async def _run_reactions(bot: Bot, event: Event, reactions: _CommandReactions) -> None:
    try:
        await message_reaction('307', event=event, bot=bot)
        await wait((reactions.allowed_at, reactions.completed), return_when=FIRST_COMPLETED)
        if not reactions.completed.done():
            remaining = reactions.allowed_at.result() + 1.5 - get_running_loop().time()
            await wait((reactions.completed,), timeout=max(0, remaining))
            if not reactions.completed.done():
                await message_reaction('373', event=event, bot=bot)
    finally:
        succeeded = await shield(reactions.completed)
        if succeeded is not None:
            await message_reaction('478' if succeeded else '479', event=event, bot=bot)


async def _complete_cancelled_command(state: T_State) -> 'AsyncIterator[None]':
    try:
        yield
    finally:
        reactions: _CommandReactions | None = state.get(_STATE_KEY)
        if reactions is not None and not reactions.completed.done():
            reactions.completed.set_result(None)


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
    reactions = _CommandReactions(allowed_at=loop.create_future(), completed=loop.create_future())
    state[_STATE_KEY] = reactions
    get_driver().task_group.start_soon(_run_reactions, bot, event, reactions)


@run_postprocessor
async def _(state: T_State, exception: Exception | None) -> None:
    reactions: _CommandReactions | None = state.get(_STATE_KEY)
    if reactions is not None:
        reactions.completed.set_result(exception is None if reactions.allowed_at.done() else None)
