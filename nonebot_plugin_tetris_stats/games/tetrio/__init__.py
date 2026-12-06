from nonebot_plugin_alconna import Subcommand

from ...i18n import Lang
from ...utils.exception import MessageFormatError
from .. import alc, assign
from .. import command as main_command
from .api import Player
from .constant import USER_ID, USER_NAME


def get_player(user_id_or_name: str) -> Player:
    if USER_ID.match(user_id_or_name):
        return Player(user_id=user_id_or_name, trust=True)
    if USER_NAME.match(user_id_or_name):
        return Player(user_name=user_id_or_name, trust=True)
    raise MessageFormatError(Lang.error.MessageFormatError.TETR_IO)


command = Subcommand(
    'TETR.IO',
    alias=['TETRIO', 'tetr.io', 'tetrio', 'io'],
    dest='TETRIO',
    help_text=Lang.command.tetrio.description.cast(),
)


from . import (  # noqa: E402
    alias,
    bind,
    config,
    list,  # noqa: A004
    mask,
    nomination,
    query,
    rank,
    record,
    unbind,
    verify,
)

main_command.add(command)

__all__ = [
    'alc',
    'alias',
    'assign',
    'bind',
    'config',
    'list',
    'mask',
    'nomination',
    'query',
    'rank',
    'record',
    'unbind',
    'verify',
]
