from asyncio import Event as AsyncEvent
from asyncio import create_task, timeout
from contextlib import asynccontextmanager
from typing import TYPE_CHECKING

from nonebot import logger
from nonebot_plugin_alconna.uniseg import get_target, message_reaction

if TYPE_CHECKING:
    from collections.abc import AsyncIterator

    from nonebot.adapters import Bot, Event

_DELAY = 1.5
_REACTION_TIMEOUT = 1.0
_WAITING_FACE = '373'
_QQ_ADAPTERS = frozenset({'Milky', 'OneBot V11'})


async def _set_waiting(bot: 'Bot', event: 'Event', *, delete: bool) -> bool:
    try:
        async with timeout(_REACTION_TIMEOUT):
            await message_reaction(_WAITING_FACE, event=event, bot=bot, delete=delete)
    except TimeoutError:
        # An add may have reached the bridge before the RPC timed out. Still try to remove it.
        return not delete
    except Exception as exc:  # noqa: BLE001
        logger.debug(f'TETR.IO query reaction unavailable: {type(exc).__name__}')
        return False
    return True


async def _show_while_pending(bot: 'Bot', event: 'Event', done: AsyncEvent) -> None:
    try:
        async with timeout(_DELAY):
            await done.wait()
    except TimeoutError:
        if not done.is_set() and await _set_waiting(bot, event, delete=False):
            await done.wait()
            await _set_waiting(bot, event, delete=True)


@asynccontextmanager
async def query_progress(bot: 'Bot', event: 'Event') -> 'AsyncIterator[None]':
    supported = False
    if bot.adapter.get_name() in _QQ_ADAPTERS:
        try:
            target = get_target(event, bot)
            supported = not target.private and not target.channel
        except Exception as exc:  # noqa: BLE001
            logger.debug(f'TETR.IO query reaction target unavailable: {type(exc).__name__}')
    if not supported:
        yield
        return

    done = AsyncEvent()
    indicator = create_task(_show_while_pending(bot, event, done))
    try:
        yield
    finally:
        done.set()
        await indicator
