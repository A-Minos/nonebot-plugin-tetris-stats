from nonebot.internal.params import DependsInner
from nonebot.matcher import Matcher
from nonebot.params import Depends
from nonebot.typing import T_State
from nonebot_plugin_permission import require_permission  # type: ignore[import-untyped]

from .i18n import Lang
from .reactions import allow_command_reactions


def permission_name(game: str, command: str) -> str:
    return f'tetris.{game.upper()}.{command.lower()}'


def command_permission(game: str, command: str, *, default_available: bool = True) -> tuple[DependsInner]:
    check = require_permission(permission_name(game, command), default_available=default_available)

    async def check_permission(matcher: Matcher, state: T_State, *, allowed: bool = Depends(check)) -> None:
        if not allowed:
            await matcher.finish(Lang.interaction.permission_denied())
        allow_command_reactions(state)

    return (Depends(check_permission),)
