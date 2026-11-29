from datetime import timedelta

from arclet.alconna import Arg
from nonebot.matcher import Matcher
from nonebot_plugin_alconna import Args, At, Option, Subcommand
from nonebot_plugin_alconna.uniseg import Image, UniMessage
from nonebot_plugin_orm import get_session
from nonebot_plugin_uninfo import Uninfo
from nonebot_plugin_uninfo.orm import get_session_persist_id
from nonebot_plugin_user import User as NBUser
from sqlalchemy import select

from ....db import resolve_compare_delta, trigger
from ....i18n import Lang
from ....utils.duration import parse_duration
from ....utils.exception import FallbackError
from ....utils.typedefs import Me
from ... import add_block_handlers, alc, assign
from .. import command
from ..api import Player
from ..constant import GAME_TYPE
from ..models import TETRIOUserConfig
from ..reactions import query_reactions
from ..target import resolve_query_target
from ..typedefs import Template
from .v1 import make_query_image_v1
from .v2 import make_query_image_v2

command.add(
    Subcommand(
        'query',
        Args(
            Arg(
                'who',
                At | Me | str,
                notice=Lang.command.tetrio.query.args.who.notice.cast(),
            ),
        ),
        Option(
            '--template',
            Arg('template', Template, notice=Lang.command.tetrio.query.options.template.args.template.notice.cast()),
            alias=['-T'],
            help_text=Lang.command.tetrio.query.options.template.help.cast(),
        ),
        Option(
            '--compare',
            Arg('compare', parse_duration, notice=Lang.command.tetrio.query.options.compare.args.compare.notice.cast()),
            alias=['-C'],
            help_text=Lang.command.tetrio.query.options.compare.help.cast(),
        ),
        help_text=Lang.command.tetrio.query.description.cast(),
    ),
)

alc.shortcut(
    '(?i:io)(?i:查询|查|query|stats)',
    command='tstats TETR.IO query',
    humanized=Lang.command.tetrio.query.shortcut.cast(),
)
alc.shortcut(
    'fkosk',
    command='tstats TETR.IO query',
    arguments=['我'],
    fuzzy=False,
    humanized='[hidden] An Easter egg!',
)

add_block_handlers(assign('TETRIO.query'))


async def make_query_result(player: Player, template: Template, compare_delta: timedelta) -> UniMessage:
    if template == 'v1':
        try:
            return UniMessage.image(raw=await make_query_image_v1(player, compare_delta))
        except FallbackError:
            template = 'v2'
    if template == 'v2':
        return UniMessage.image(raw=await make_query_image_v2(player))
    return None


@assign('TETRIO.query', parameterless=query_reactions)
async def _(  # noqa: PLR0913, PLR0917
    user: NBUser,
    matcher: Matcher,
    who: At | str,
    event_session: Uninfo,
    template: Template | None = None,
    compare: timedelta | None = None,
):
    command_args: list[str] = []
    if template is not None:
        command_args.append(f'--template {template}')
    if compare is not None:
        command_args.append(f'--compare {compare}')
    async with trigger(
        session_persist_id=await get_session_persist_id(event_session),
        game_platform=GAME_TYPE,
        command_type='query',
        command_args=command_args,
    ):
        player, warning = await resolve_query_target(who, event_session, matcher)
        async with get_session() as session:
            if template is None:
                template = await session.scalar(
                    select(TETRIOUserConfig.query_template).where(TETRIOUserConfig.id == user.id)
                )
            compare_delta = await resolve_compare_delta(TETRIOUserConfig, session, user.id, compare)
        result = await make_query_result(player, template or 'v1', compare_delta)
        if warning and not result.has(Image):
            warning += '\n'
        await (warning + result).finish()
