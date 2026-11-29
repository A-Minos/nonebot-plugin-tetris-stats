from asyncio import get_running_loop, timeout, wait
from typing import TYPE_CHECKING, Annotated, TypeAlias

from nonebot import get_driver, logger
from nonebot.adapters import Bot, Event
from nonebot.message import run_postprocessor
from nonebot.params import Depends
from nonebot.typing import T_State
from nonebot_plugin_alconna.uniseg import get_target, message_reaction

if TYPE_CHECKING:
    from asyncio import Future
    from collections.abc import AsyncGenerator

_DELAY = 1.5
_REACTION_TIMEOUT = 1.0
_RECEIVED_FACE = '307'
_WAITING_FACE = '373'
_SUCCESS_FACE = '478'
_FAILURE_FACE = '479'
_ALIAS_MATCH_FACE = '269'
_QQ_ADAPTERS = frozenset({'Milky', 'OneBot V11'})
_STATE_KEY = 'tetris_stats.query_progress'


class _QueryProgress:
    def __init__(self) -> None:
        self.completed: Future[tuple[str, ...]] = get_running_loop().create_future()
        self.result: tuple[str, ...] = ()

    def mark_sent(self, *, alias_match: bool) -> None:
        self.result = (_SUCCESS_FACE, _ALIAS_MATCH_FACE) if alias_match else (_SUCCESS_FACE,)


async def _set_reaction(bot: Bot, event: Event, face: str, *, delete: bool) -> bool:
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


async def _run_reactions(bot: Bot, event: Event, completed: 'Future[tuple[str, ...]]') -> None:
    waiting = False
    if not completed.done():
        loop = get_running_loop()
        deadline = loop.time() + _DELAY
        received = await _set_reaction(bot, event, _RECEIVED_FACE, delete=False)
        await wait((completed,), timeout=max(0, deadline - loop.time()))
        if received:
            await _set_reaction(bot, event, _RECEIVED_FACE, delete=True)
        if not completed.done():
            waiting = await _set_reaction(bot, event, _WAITING_FACE, delete=False)

    faces = await completed
    if waiting:
        await _set_reaction(bot, event, _WAITING_FACE, delete=True)
    for face in faces:
        await _set_reaction(bot, event, face, delete=False)


def _can_react(bot: Bot, event: Event) -> bool:
    if bot.adapter.get_name() not in _QQ_ADAPTERS:
        return False
    try:
        target = get_target(event, bot)
    except Exception as exc:  # noqa: BLE001
        logger.debug(f'TETR.IO query reaction target unavailable: {type(exc).__name__}')
        return False
    return not target.private and not target.channel


async def _start_query_progress(bot: Bot, event: Event, state: T_State) -> 'AsyncGenerator[_QueryProgress | None]':
    if not _can_react(bot, event):
        yield None
        return

    progress = _QueryProgress()
    state[_STATE_KEY] = progress
    get_driver().task_group.start_soon(_run_reactions, bot, event, progress.completed)
    try:
        yield progress
    finally:
        # If dispatch was cancelled before postprocessing, clear progress without leaving a final face.
        if not progress.completed.done():
            progress.completed.set_result(())


QueryProgressDep: TypeAlias = Annotated[_QueryProgress | None, Depends(_start_query_progress)]


@run_postprocessor
async def _(state: T_State) -> None:
    progress: _QueryProgress | None = state.get(_STATE_KEY)
    if progress is not None and not progress.completed.done():
        progress.completed.set_result(progress.result or (_FAILURE_FACE,))
