from collections.abc import Callable, Coroutine
from typing import Any

from nonebot.adapters import Bot, Event
from nonebot_plugin_alconna import AlconnaMatcher, CommandResult
from nonebot_plugin_wait_a_minute import Hook, Status, graceful

AsyncHandler = Callable[..., Coroutine[Any, Any, Any]]


async def accepting_commands() -> bool:
    return Hook.status == Status.NOT_RUNNING_YET


@graceful(block=True)
async def send_output(bot: Bot, event: Event, matcher: AlconnaMatcher, result: CommandResult) -> None:
    # Alconna 默认在规则阶段直接发帮助, 移到 handler 里等截图和发送完成。
    if result.output:
        await matcher._rule.send(result.output, bot, event, result.result)  # noqa: SLF001
        await matcher.finish()
