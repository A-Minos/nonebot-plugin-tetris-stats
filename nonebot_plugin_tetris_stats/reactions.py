from asyncio import Task, create_task, sleep
from collections.abc import AsyncIterator, Coroutine

from nonebot.matcher import Matcher
from nonebot.message import run_postprocessor, run_preprocessor
from nonebot.params import Depends
from nonebot_plugin_alconna.uniseg import message_reaction

busy: dict[Matcher, Task[object]] = {}
_reaction_tasks: set[Task[object]] = set()


def _start_reaction(coro: Coroutine[object, object, object]) -> Task[object]:
    task = create_task(coro)
    _reaction_tasks.add(task)
    task.add_done_callback(_reaction_tasks.discard)
    return task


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
    _start_reaction(message_reaction('307'))
    busy[matcher] = _start_reaction(reaction_busy(matcher))


@run_postprocessor
async def _(matcher: Matcher, exception: Exception | None) -> None:
    if matcher.plugin is None or matcher.plugin.module_name != __package__:
        return
    cancel_busy(matcher)
    _start_reaction(message_reaction('478' if exception is None else '479'))
