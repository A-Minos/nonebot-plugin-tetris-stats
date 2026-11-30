from asyncio import get_running_loop
from typing import TYPE_CHECKING

from nonebot.internal.params import DependsInner
from nonebot.matcher import Matcher
from nonebot.params import Depends
from nonebot.typing import T_State
from nonebot_plugin_permission import require_permission  # type: ignore[import-untyped]

from .i18n import Lang

if TYPE_CHECKING:
    from asyncio import Future

COMMAND_ALLOWED_AT = 'tetris_stats.command_allowed_at'


def permission_name(game: str, command: str) -> str:
    return f'tetris.{game.upper()}.{command.lower()}'


def command_permission(game: str, command: str, *, default_available: bool = True) -> tuple[DependsInner]:
    check = require_permission(permission_name(game, command), default_available=default_available)

    async def check_permission(matcher: Matcher, state: T_State, *, allowed: bool = Depends(check)) -> None:
        if not allowed:
            await matcher.finish(Lang.interaction.permission_denied())
        allowed_at: Future[float] | None = state.get(COMMAND_ALLOWED_AT)
        if allowed_at is not None and not allowed_at.done():
            allowed_at.set_result(get_running_loop().time())

    return (Depends(check_permission),)
