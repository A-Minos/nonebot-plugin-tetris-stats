from typing import TYPE_CHECKING, Literal, get_args

from nonebot_plugin_alconna import At
from nonebot_plugin_alconna.uniseg import UniMessage
from nonebot_plugin_orm import get_session
from nonebot_plugin_user import get_user

from ...db import query_bind_info
from ...i18n import Lang
from ...utils.typedefs import Me
from . import get_player
from .api import Player
from .constant import GAME_TYPE
from .models import TETRIOPlayerAlias

if TYPE_CHECKING:
    from nonebot.matcher import Matcher
    from nonebot.typing import T_State
    from nonebot_plugin_uninfo import Session

_TARGET_STATUS = 'tetris_stats.tetrio.target_status'


def query_target_status(state: 'T_State') -> Literal['alias', 'unbound'] | None:
    return state.get(_TARGET_STATUS)


async def resolve_player(who: str, matcher: 'Matcher') -> Player:
    if not who.startswith('~'):
        async with get_session() as session:
            entry = await session.get(TETRIOPlayerAlias, who)
        if entry is not None:
            matcher.state[_TARGET_STATUS] = 'alias'
            return get_player(entry.uid)
    return get_player(who.removeprefix('~'))


async def resolve_query_target(
    who: At | str, event_session: 'Session', matcher: 'Matcher'
) -> tuple[Player, UniMessage]:
    if isinstance(who, str) and who not in get_args(Me):
        return await resolve_player(who, matcher), UniMessage()

    user = await get_user(event_session.scope, who.target if isinstance(who, At) else event_session.user.id)
    async with get_session() as session:
        bind = await query_bind_info(session=session, user=user, game_platform=GAME_TYPE)
    if bind is None:
        matcher.state[_TARGET_STATUS] = 'unbound'
        await matcher.finish(Lang.bind.not_found())
    warning = UniMessage() if bind.verify else UniMessage.i18n(Lang.interaction.warning.unverified)
    return Player(user_id=bind.game_account, trust=True), warning
