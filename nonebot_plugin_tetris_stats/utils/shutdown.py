import asyncio
from collections.abc import Callable, Coroutine
from typing import Any

from nonebot.adapters import Bot, Event, Message
from nonebot_plugin_alconna import AlconnaMatcher, CommandResult
from nonebot_plugin_wait_a_minute import Hook, Status, graceful, on_shutdown_before
from nonebot_plugin_waiter import suggest as waiter_suggest  # type: ignore[import-untyped]

AsyncHandler = Callable[..., Coroutine[Any, Any, Any]]
_confirmations: set[asyncio.Task[Message | None]] = set()


async def accepting_commands() -> bool:
    return Hook.status == Status.NOT_RUNNING_YET


@on_shutdown_before
async def cancel_pending_confirmations() -> None:
    for task in _confirmations:
        task.cancel()


async def suggest(message: str, options: list[str]) -> Message | None:
    if not await accepting_commands():
        return None

    task: asyncio.Task[Message | None] = asyncio.create_task(waiter_suggest(message, options))
    _confirmations.add(task)
    try:
        return await task
    except asyncio.CancelledError:
        if await accepting_commands() or ((parent := asyncio.current_task()) and parent.cancelling()):
            raise
        return None
    finally:
        _confirmations.discard(task)


@graceful(block=True)
async def send_output(bot: Bot, event: Event, matcher: AlconnaMatcher, result: CommandResult) -> None:
    # Alconna 默认在规则阶段直接发帮助, 移到 handler 里等截图和发送完成。
    if result.output:
        await matcher._rule.send(result.output, bot, event, result.result)  # noqa: SLF001
        await matcher.finish()
