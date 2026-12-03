from asyncio import Task, create_task, sleep
from collections.abc import AsyncIterator

from nonebot.matcher import Matcher
from nonebot.message import run_postprocessor, run_preprocessor
from nonebot.params import Depends
from nonebot_plugin_alconna.uniseg import message_reaction

busy: dict[Matcher, Task[None]] = {}
tasks: set[Task[None]] = set()


async def reaction_busy(matcher: Matcher) -> None:
    await sleep(1.5)
    if busy.pop(matcher, None) is not None:
        await message_reaction('373')


def cancel_busy(matcher: Matcher) -> None:
    if (task := busy.pop(matcher, None)) is not None:
        task.cancel()


async def cleanup(matcher: Matcher) -> AsyncIterator[None]:
    try:
        yield
    finally:
        cancel_busy(matcher)


@run_preprocessor
async def _(
    matcher: Matcher,
    *,
    _cleanup: None = Depends(cleanup, use_cache=False),
) -> None:
    if matcher.plugin is None or matcher.plugin.module_name != __package__:
        return
    tasks.add(task := create_task(message_reaction('307')))
    task.add_done_callback(tasks.discard)
    tasks.add(task := create_task(reaction_busy(matcher)))
    busy[matcher] = task
    task.add_done_callback(tasks.discard)
    task.add_done_callback(lambda _: cancel_busy(matcher))


@run_postprocessor
async def _(matcher: Matcher, exception: Exception | None) -> None:
    if matcher.plugin is None or matcher.plugin.module_name != __package__:
        return
    cancel_busy(matcher)
    tasks.add(task := create_task(message_reaction('478' if exception is None else '479')))
    task.add_done_callback(tasks.discard)
