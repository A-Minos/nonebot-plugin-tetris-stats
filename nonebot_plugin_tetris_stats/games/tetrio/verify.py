from asyncio import gather
from hashlib import md5
from secrets import choice

from nonebot_plugin_alconna import Subcommand
from nonebot_plugin_alconna.uniseg import UniMessage
from nonebot_plugin_orm import get_session
from nonebot_plugin_uninfo import QryItrface, Uninfo
from nonebot_plugin_uninfo import User as UninfoUser
from nonebot_plugin_uninfo.orm import get_session_persist_id
from nonebot_plugin_user import User
from yarl import URL

from ...config.config import global_config
from ...db import create_or_update_bind, query_bind_info, trigger
from ...i18n import Lang
from ...utils.host import get_self_netloc
from ...utils.image import get_avatar
from ...utils.lang import get_lang
from ...utils.render import render_image, screenshot_message
from ...utils.render.schemas.base import Avatar, People, TETRIOPeople
from ...utils.render.schemas.bind import Bind
from . import alc, assign, command
from .api import Player
from .constant import GAME_TYPE

command.add(Subcommand('verify', help_text=Lang.command.tetrio.verify.description.cast()))

alc.shortcut(
    '(?i:io)(?i:验证|verify)',
    command='tstats TETR.IO verify',
    humanized=Lang.command.tetrio.verify.shortcut.cast(),
)

try:
    from nonebot.adapters.discord import MessageCreateEvent

    @assign('TETRIO.verify')
    async def _(_: MessageCreateEvent, nb_user: User, event_session: Uninfo, interface: QryItrface):
        async with (
            trigger(
                session_persist_id=await get_session_persist_id(event_session),
                game_platform=GAME_TYPE,
                command_type='verify',
                command_args=[],
            ),
            get_session() as session,
        ):
            if (bind := await query_bind_info(session=session, user=nb_user, game_platform=GAME_TYPE)) is None:
                await UniMessage(Lang.bind.no_account(game='TETR.IO')).finish()
            if bind.verify is True:
                await UniMessage(Lang.bind.verify_already()).finish()
            player = Player(user_id=bind.game_account, trust=True)
            user_info = await player.get_info()
            verify = (
                user_info.data.connections.discord is not None
                and user_info.data.connections.discord.id == event_session.user.id
            )
            if verify is False:
                await UniMessage(Lang.bind.verify_failed(game='TETR.IO')).finish()
            await create_or_update_bind(
                session=session,
                user=nb_user,
                game_platform=GAME_TYPE,
                game_account=bind.game_account,
                verify=verify,
            )
            user, avatar_revision = await gather(player.user, player.avatar_revision)
            await screenshot_message(
                await render_image(
                    Bind(
                        platform='TETR.IO',
                        type='success',
                        user=TETRIOPeople(
                            avatar=str(
                                URL(f'http://{get_self_netloc()}/host/resource/tetrio/avatars/{user.ID}')
                                % {'revision': avatar_revision}
                            )
                            if avatar_revision is not None and avatar_revision != 0
                            else Avatar(type='identicon', hash=md5(user.ID.encode()).hexdigest()),  # noqa: S324
                            name=user.name.upper(),
                            id=user.ID,
                        ),
                        bot=People(
                            avatar=await get_avatar(
                                (
                                    bot_user := await interface.get_user(event_session.self_id)
                                    or UninfoUser(id=event_session.self_id)
                                ),
                                'Data URI',
                                '../../static/logo/logo.svg',
                            ),
                            name=bot_user.nick or bot_user.name or choice(list(global_config.nickname) or ['bot']),
                        ),
                        prompt=Lang.prompt.io_check(),
                        lang=get_lang(),
                    ),
                )
            ).finish()
except ImportError:
    pass


@assign('TETRIO.verify')
async def _(event_session: Uninfo):
    async with trigger(
        session_persist_id=await get_session_persist_id(event_session),
        game_platform=GAME_TYPE,
        command_type='verify',
        command_args=[],
    ):
        await UniMessage(Lang.bind.only_discord()).finish()
