from asyncio import Event as AsyncEvent
from asyncio import Task, create_task, sleep
from collections.abc import AsyncIterator
from dataclasses import dataclass

from nonebot.adapters import Bot, Event
from nonebot.log import logger
from nonebot.matcher import Matcher
from nonebot.message import run_postprocessor, run_preprocessor
from nonebot.params import Depends
from nonebot.typing import T_State
from nonebot_plugin_alconna import CommandResult, get_message_id, get_target
from nonebot_plugin_alconna.consts import ALCONNA_RESULT
from nonebot_plugin_alconna.uniseg import message_reaction
from nonebot_plugin_uninfo import SupportAdapter, SupportScope, get_interface


@dataclass(frozen=True)
class ReactionFaces:
    received: str
    busy: str
    success: str
    failure: str
    alias_hit: str


QQ = ReactionFaces(received='307', busy='373', success='478', failure='479', alias_hit='269')
PLATFORM = {
    (SupportAdapter.onebot11, SupportScope.qq_client): QQ,
    (SupportAdapter.milky, SupportScope.qq_client): QQ,
    (SupportAdapter.kritor, SupportScope.qq_client): QQ,
    (SupportAdapter.qq, SupportScope.qq_api): QQ,
    (SupportAdapter.satori, SupportScope.qq_client): QQ,
    (SupportAdapter.satori, SupportScope.qq_api): QQ,
}


# QQ represents Unicode reactions by their decimal code point.
_QUERY_PROGRESS = str(ord('⏳'))
_QUERY_PATHS = (
    'TETRIO.query',
    'TETRIO.record',
    'TETRIO.rank',
    'TETRIO.list',
    'TETRIO.alias.list',
    'TOP.query',
    'TOS.query',
)
_group_queries: dict[Matcher, AsyncEvent] = {}


busy: dict[Matcher, Task[None]] = {}
tasks: set[Task[None]] = set()


def reaction_faces(bot: Bot) -> ReactionFaces | None:
    if (interface := get_interface(bot)) is None:
        return None
    info = interface.basic_info()
    return PLATFORM.get((info['adapter'], info['scope']))


async def reaction_busy(emoji_id: str) -> None:
    await sleep(1.5)
    await message_reaction(emoji_id)


def cancel_busy(matcher: Matcher) -> None:
    if (task := busy.get(matcher)) is not None and not task.cancelling():
        task.cancel()


def _group_query(state: T_State, bot: Bot, event: Event) -> bool:
    result = state.get(ALCONNA_RESULT)
    if not isinstance(result, CommandResult) or not result.matched:
        return False
    if not any(result.result.query(path) is not None for path in _QUERY_PATHS):
        return False
    try:
        return not get_target(event, bot).private
    except Exception as error:  # noqa: BLE001 - optional adapter feedback must not interrupt the command
        logger.opt(exception=error).debug('Could not determine the query reaction target')
        return False


async def _set_query_progress(bot: Bot, event: Event, *, delete: bool = False) -> None:
    if bot.type == SupportAdapter.milky:
        # Alconna does not pass Milky's reaction_type and the protocol defaults to face.
        await bot.call_api(
            'send_group_message_reaction',
            group_id=int(get_target(event, bot).id),
            message_seq=int(get_message_id(event, bot).partition('@')[0]),
            reaction=_QUERY_PROGRESS,
            reaction_type='emoji',
            is_add=not delete,
        )
    else:
        await message_reaction(_QUERY_PROGRESS, bot=bot, event=event, delete=delete)


async def _show_query_progress(bot: Bot, event: Event, finished: AsyncEvent) -> None:
    try:
        await _set_query_progress(bot, event)
    except Exception as error:  # noqa: BLE001 - optional adapter feedback must not interrupt the command
        logger.opt(exception=error).debug('Could not add the query progress reaction')
        return

    # Removing only after the add has completed avoids leaving a reaction behind if the
    # command replies before the bridge acknowledges the original request.
    try:
        await finished.wait()
    finally:
        try:
            await _set_query_progress(bot, event, delete=True)
        except Exception as error:  # noqa: BLE001 - optional adapter feedback must not interrupt the command
            logger.opt(exception=error).debug('Could not remove the query progress reaction')


def _finish_group_query(matcher: Matcher) -> bool:
    if (finished := _group_queries.pop(matcher, None)) is None:
        return False
    finished.set()
    return True


async def cleanup(matcher: Matcher) -> AsyncIterator[None]:
    try:
        yield
    finally:
        cancel_busy(matcher)
        _finish_group_query(matcher)


@run_preprocessor
async def _(
    bot: Bot,
    event: Event,
    matcher: Matcher,
    state: T_State,
    *,
    _cleanup: None = Depends(cleanup, use_cache=False),
) -> None:
    if matcher.plugin is None or matcher.plugin.module_name != __package__:
        return
    if (faces := reaction_faces(bot)) is None:
        return
    if _group_query(state, bot, event):
        _group_queries[matcher] = finished = AsyncEvent()
        tasks.add(task := create_task(_show_query_progress(bot, event, finished)))
        task.add_done_callback(tasks.discard)
        return
    tasks.add(task := create_task(message_reaction(faces.received)))
    task.add_done_callback(tasks.discard)
    busy[matcher] = task = create_task(reaction_busy(faces.busy))
    task.add_done_callback(lambda _: busy.pop(matcher, None))


@run_postprocessor
async def _(bot: Bot, matcher: Matcher, exception: Exception | None) -> None:
    if matcher.plugin is None or matcher.plugin.module_name != __package__:
        return
    if _finish_group_query(matcher):
        return
    cancel_busy(matcher)
    if (faces := reaction_faces(bot)) is not None:
        tasks.add(task := create_task(message_reaction(faces.success if exception is None else faces.failure)))
        task.add_done_callback(tasks.discard)
