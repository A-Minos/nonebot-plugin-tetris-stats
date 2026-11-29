from asyncio import CancelledError, create_task, get_running_loop, timeout, timeout_at
from asyncio import Event as AsyncEvent
from contextlib import asynccontextmanager, suppress
from dataclasses import dataclass
from typing import TYPE_CHECKING

from nonebot import logger
from nonebot_plugin_alconna.uniseg import get_target, message_reaction

if TYPE_CHECKING:
    from collections.abc import AsyncIterator

    from nonebot.adapters import Bot, Event

_DELAY = 1.5
_REACTION_TIMEOUT = 1.0
_RECEIVED_FACE = '307'
_WAITING_FACE = '373'
_SUCCESS_FACE = '478'
_FAILURE_FACE = '479'
_ALIAS_MATCH_FACE = '269'
_QQ_ADAPTERS = frozenset({'Milky', 'OneBot V11'})


@dataclass
class QueryFeedback:
    success: bool = False
    alias_match: bool = False


async def _set_reaction(bot: 'Bot', event: 'Event', face: str, *, delete: bool) -> bool:
    try:
        async with timeout(_REACTION_TIMEOUT):
            await message_reaction(face, event=event, bot=bot, delete=delete)
    except TimeoutError:
        # An add may have reached the bridge before the RPC timed out. Still try to remove it.
        return not delete
    except Exception as exc:  # noqa: BLE001
        logger.debug(f'TETR.IO query reaction unavailable: {type(exc).__name__}')
        return False
    return True


async def _show_while_pending(bot: 'Bot', event: 'Event', done: AsyncEvent) -> None:
    deadline = get_running_loop().time() + _DELAY
    received = await _set_reaction(bot, event, _RECEIVED_FACE, delete=False)
    try:
        with suppress(TimeoutError):
            async with timeout_at(deadline):
                await done.wait()
    finally:
        if received:
            await _set_reaction(bot, event, _RECEIVED_FACE, delete=True)

    if not done.is_set() and await _set_reaction(bot, event, _WAITING_FACE, delete=False):
        await done.wait()
        await _set_reaction(bot, event, _WAITING_FACE, delete=True)


def _can_react(bot: 'Bot', event: 'Event') -> bool:
    if bot.adapter.get_name() not in _QQ_ADAPTERS:
        return False
    try:
        target = get_target(event, bot)
    except Exception as exc:  # noqa: BLE001
        logger.debug(f'TETR.IO query reaction target unavailable: {type(exc).__name__}')
        return False
    return not target.private and not target.channel


@asynccontextmanager
async def query_progress(bot: 'Bot', event: 'Event') -> 'AsyncIterator[QueryFeedback]':
    feedback = QueryFeedback()
    if not _can_react(bot, event):
        yield feedback
        return

    done = AsyncEvent()
    indicator = create_task(_show_while_pending(bot, event, done))
    cancelled = False
    try:
        yield feedback
    except CancelledError:
        cancelled = True
        raise
    finally:
        done.set()
        await indicator
        if not cancelled:
            await _set_reaction(bot, event, _SUCCESS_FACE if feedback.success else _FAILURE_FACE, delete=False)
            if feedback.success and feedback.alias_match:
                await _set_reaction(bot, event, _ALIAS_MATCH_FACE, delete=False)
