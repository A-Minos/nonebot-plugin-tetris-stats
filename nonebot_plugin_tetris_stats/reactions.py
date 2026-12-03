from asyncio import Task, create_task, sleep
from collections.abc import AsyncIterator
from dataclasses import dataclass

from nonebot.adapters import Bot
from nonebot.matcher import Matcher
from nonebot.message import run_postprocessor, run_preprocessor
from nonebot.params import Depends
from nonebot_plugin_alconna.uniseg import message_reaction
from nonebot_plugin_uninfo import SupportAdapter, SupportScope, get_interface


@dataclass(frozen=True)
class ReactionFaces:
    received: str
    busy: str
    success: str
    failure: str
    alias_hit: str


_QQ_FACES = ReactionFaces(received='307', busy='373', success='478', failure='479', alias_hit='269')
_PLATFORM_FACES = {
    (SupportAdapter.onebot11, SupportScope.qq_client): _QQ_FACES,
    (SupportAdapter.milky, SupportScope.qq_client): _QQ_FACES,
    (SupportAdapter.kritor, SupportScope.qq_client): _QQ_FACES,
    (SupportAdapter.qq, SupportScope.qq_api): _QQ_FACES,
    (SupportAdapter.satori, SupportScope.qq_client): _QQ_FACES,
    (SupportAdapter.satori, SupportScope.qq_api): _QQ_FACES,
}


busy: dict[Matcher, Task[None]] = {}
tasks: set[Task[None]] = set()


def reaction_faces(bot: Bot) -> ReactionFaces | None:
    if (interface := get_interface(bot)) is None:
        return None
    info = interface.basic_info()
    return _PLATFORM_FACES.get((info['adapter'], info['scope']))


async def reaction_busy(emoji_id: str) -> None:
    await sleep(1.5)
    await message_reaction(emoji_id)


def cancel_busy(matcher: Matcher) -> None:
    if (task := busy.get(matcher)) is not None and not task.cancelling():
        task.cancel()


async def cleanup(matcher: Matcher) -> AsyncIterator[None]:
    try:
        yield
    finally:
        cancel_busy(matcher)


@run_preprocessor
async def _(
    bot: Bot,
    matcher: Matcher,
    *,
    _cleanup: None = Depends(cleanup, use_cache=False),
) -> None:
    if matcher.plugin is None or matcher.plugin.module_name != __package__:
        return
    if (faces := reaction_faces(bot)) is None:
        return
    tasks.add(task := create_task(message_reaction(faces.received)))
    task.add_done_callback(tasks.discard)
    busy[matcher] = task = create_task(reaction_busy(faces.busy))
    task.add_done_callback(lambda _: busy.pop(matcher, None))


@run_postprocessor
async def _(bot: Bot, matcher: Matcher, exception: Exception | None) -> None:
    if matcher.plugin is None or matcher.plugin.module_name != __package__:
        return
    cancel_busy(matcher)
    if (faces := reaction_faces(bot)) is not None:
        tasks.add(task := create_task(message_reaction(faces.success if exception is None else faces.failure)))
        task.add_done_callback(tasks.discard)
