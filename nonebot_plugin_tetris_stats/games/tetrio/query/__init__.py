from datetime import timedelta

from arclet.alconna import Arg
from nonebot_plugin_alconna import Args, At, Option, Subcommand
from nonebot_plugin_alconna.uniseg import UniMessage
from nonebot_plugin_orm import get_session
from nonebot_plugin_uninfo import Uninfo
from nonebot_plugin_uninfo.orm import get_session_persist_id
from nonebot_plugin_user import User as NBUser
from nonebot_plugin_user import get_user
from sqlalchemy import select

from ....db import query_bind_info, resolve_compare_delta, trigger
from ....i18n import Lang
from ....utils.duration import parse_duration
from ....utils.exception import CommandFailedError, FallbackError
from ....utils.render import screenshot_message
from ....utils.typedefs import Me
from ... import add_block_handlers, alc, assign
from .. import command
from ..alias import PlayerDep
from ..api import Player
from ..constant import GAME_TYPE
from ..models import TETRIOUserConfig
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


async def make_query_result(player: Player, template: Template | None, compare_delta: timedelta) -> UniMessage:
    if template == 'v2':
        return screenshot_message(await make_query_image_v2(player))

    try:
        return screenshot_message(await make_query_image_v1(player, compare_delta))
    except FallbackError:
        result = screenshot_message(await make_query_image_v2(player))
        if template == 'v1':
            return result + UniMessage.i18n(Lang.interaction.warning.tetrio_v1_fallback)
        return result


@assign('TETRIO.query')
async def _(
    user: NBUser,
    who: At | Me,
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
        async with get_session() as session:
            bind = await query_bind_info(
                session=session,
                user=await get_user(event_session.scope, who.target) if isinstance(who, At) else user,
                game_platform=GAME_TYPE,
            )
            if bind is None:
                await UniMessage.i18n(Lang.bind.not_found).send()
                raise CommandFailedError
            player = Player(user_id=bind.game_account, trust=True)
            if template is None:
                template = await session.scalar(
                    select(TETRIOUserConfig.query_template).where(TETRIOUserConfig.id == user.id)
                )
            compare_delta = await resolve_compare_delta(TETRIOUserConfig, session, user.id, compare)
        result = await make_query_result(player, template, compare_delta)
        await (
            (UniMessage.i18n(Lang.interaction.warning.unverified) if not bind.verify else UniMessage()) + result
        ).finish()


@assign('TETRIO.query')
async def _(
    user: NBUser,
    player: PlayerDep,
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
        async with get_session() as session:
            if template is None:
                template = await session.scalar(
                    select(TETRIOUserConfig.query_template).where(TETRIOUserConfig.id == user.id)
                )
            compare_delta = await resolve_compare_delta(TETRIOUserConfig, session, user.id, compare)
        await (await make_query_result(player, template, compare_delta)).finish()
