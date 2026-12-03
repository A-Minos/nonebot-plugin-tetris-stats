from asyncio import sleep
from typing import TYPE_CHECKING

from nonebot import get_driver, logger
from nonebot.adapters import Bot, Event
from nonebot.matcher import Matcher
from nonebot.message import run_postprocessor, run_preprocessor
from nonebot.params import Depends
from nonebot_plugin_alconna.uniseg import message_reaction

if TYPE_CHECKING:
    from collections.abc import AsyncIterator

    from anyio import TaskHandle

_pending_busy: 'dict[Matcher, TaskHandle[None]]' = {}


@logger.catch
async def _react(emoji: str, bot: Bot, event: Event) -> None:
    await message_reaction(emoji, event=event, bot=bot)


async def _react_when_busy(bot: Bot, event: Event, matcher: Matcher) -> None:
    await sleep(1.5)
    if _pending_busy.pop(matcher, None) is not None:
        await _react('373', bot, event)


def _cancel_busy(matcher: Matcher) -> None:
    if (task := _pending_busy.pop(matcher, None)) is not None:
        task.cancel()


async def _cancel_busy_on_exit(matcher: Matcher) -> 'AsyncIterator[None]':
    try:
        yield
    finally:
        _cancel_busy(matcher)


@run_preprocessor
async def _(
    bot: Bot,
    event: Event,
    matcher: Matcher,
    *,
    _cleanup: None = Depends(_cancel_busy_on_exit, use_cache=False),
) -> None:
    plugin = matcher.plugin
    if plugin is None or plugin.module_name != __package__:
        return
    tasks = get_driver().task_group
    tasks.start_soon(_react, '307', bot, event)
    _pending_busy[matcher] = tasks.start_soon(_react_when_busy, bot, event, matcher)


@run_postprocessor
async def _(bot: Bot, event: Event, matcher: Matcher, exception: Exception | None) -> None:
    plugin = matcher.plugin
    if plugin is None or plugin.module_name != __package__:
        return
    _cancel_busy(matcher)
    get_driver().task_group.start_soon(_react, '478' if exception is None else '479', bot, event)
