from typing import TYPE_CHECKING

from nonebot_plugin_orm import get_session

from . import get_player
from .api import Player
from .models import TETRIOPlayerAlias

if TYPE_CHECKING:
    from nonebot.matcher import Matcher
    from nonebot.typing import T_State

_ALIAS_MATCHED = 'tetris_stats.tetrio.alias_matched'


def alias_matched(state: 'T_State') -> bool:
    return state.get(_ALIAS_MATCHED, False)


async def resolve_player(who: str, matcher: 'Matcher') -> Player:
    if not who.startswith('~'):
        async with get_session() as session:
            entry = await session.get(TETRIOPlayerAlias, who)
        if entry is not None:
            matcher.state[_ALIAS_MATCHED] = True
            return get_player(entry.uid)
    return get_player(who.removeprefix('~'))
