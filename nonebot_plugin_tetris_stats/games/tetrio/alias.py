from contextlib import suppress
from typing import Annotated, NoReturn, TypeAlias

from arclet.alconna import Arg, Field, MultiVar
from nonebot.adapters import Bot
from nonebot.exception import ApiNotAvailable
from nonebot.params import Depends
from nonebot_plugin_alconna import Args, Subcommand
from nonebot_plugin_alconna.uniseg import At, CustomNode, SerializeFailed, UniMessage, message_reaction
from nonebot_plugin_orm import get_session
from nonebot_plugin_uninfo import SupportAdapter, Uninfo
from nonebot_plugin_uninfo.orm import get_session_persist_id
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError

from ...db import trigger
from ...i18n import Lang
from ...reactions import reaction_faces
from ...utils.exception import MessageFormatError
from . import alc, assign, command, get_player
from .api import Player
from .constant import GAME_TYPE
from .exception import AliasConflictError
from .models import TETRIOPlayerAlias


async def resolve_player(who: str, bot: Bot) -> Player:
    if not who.startswith('~'):
        async with get_session() as session:
            entry = await session.get(TETRIOPlayerAlias, who)
        if entry is not None:
            if (faces := reaction_faces(bot)) is not None:
                await message_reaction(faces.alias_hit)
            who = entry.uid
    else:
        who = who.removeprefix('~')
    return get_player(who)


PlayerDep: TypeAlias = Annotated[Player, Depends(resolve_player)]


command.add(
    Subcommand(
        'alias',
        Subcommand(
            'add',
            Args(
                Arg('alias', str),
                Arg(
                    'account',
                    get_player,
                    Field(unmatch_tips=lambda value: Lang.alias.add_account_usage() if isinstance(value, At) else ''),
                ),
            ),
            help_text=Lang.command.tetrio.alias.add.description.cast(),
        ),
        Subcommand(
            'remove',
            Args(Arg('aliases', MultiVar(str, '+'))),
            help_text=Lang.command.tetrio.alias.remove.description.cast(),
        ),
        Subcommand(
            'list',
            Args(Arg('who', str, Field(missing_tips=Lang.alias.list_usage))),
            help_text=Lang.command.tetrio.alias.list.description.cast(),
        ),
        Subcommand(
            'nominate',
            Args(Arg('alias', str), Arg('account', get_player)),
            help_text=Lang.command.tetrio.alias.nominate.description.cast(),
        ),
        Subcommand('pending', help_text=Lang.command.tetrio.alias.pending.description.cast()),
        Subcommand(
            'approve',
            Args(Arg('nomination_id', int), Arg('alias', str)),
            help_text=Lang.command.tetrio.alias.approve.description.cast(),
        ),
        Subcommand(
            'reject',
            Args(Arg('nomination_id', int)),
            help_text=Lang.command.tetrio.alias.reject.description.cast(),
        ),
        help_text=Lang.command.tetrio.alias.description.cast(),
    ),
)

alc.shortcut(
    r'(?i:io)\s*(?i:alias)',
    command='tstats TETR.IO alias',
    humanized=Lang.command.tetrio.alias.shortcut.cast(),
)


@assign('TETRIO.alias.add')
async def _(alias: str, account: Player, event_session: Uninfo):
    if '~' in alias:
        raise MessageFormatError(Lang.alias.reserved_character)
    async with trigger(
        session_persist_id=await get_session_persist_id(event_session),
        game_platform=GAME_TYPE,
        command_type='alias',
        command_args=['add'],
    ):
        uid = (await account.user).ID
        async with get_session() as session:
            session.add(TETRIOPlayerAlias(alias=alias, uid=uid))
            try:
                await session.commit()
            except IntegrityError as error:
                await session.rollback()
                selected = await session.get(TETRIOPlayerAlias, alias)
                if selected is None:
                    raise
                if selected.uid != uid:
                    raise AliasConflictError(Lang.alias.conflict, alias=alias) from error
        await UniMessage(Lang.alias.saved()).finish()


@assign('TETRIO.alias.remove', default_available=False)
async def _(aliases: tuple[str, ...], event_session: Uninfo):
    async with trigger(
        session_persist_id=await get_session_persist_id(event_session),
        game_platform=GAME_TYPE,
        command_type='alias',
        command_args=['remove'],
    ):
        async with get_session() as session:
            entries = await session.scalars(select(TETRIOPlayerAlias).where(TETRIOPlayerAlias.alias.in_(aliases)))
            deleted = set()
            for entry in entries:
                deleted.add(entry.alias)
                await session.delete(entry)
            await session.commit()
        names = dict.fromkeys(aliases)
        removed = [alias for alias in names if alias in deleted]
        missing = [alias for alias in names if alias not in deleted]
        parts = []
        if removed:
            parts.append(Lang.alias.remove_many_deleted(deleted=len(removed), aliases=alias_bullets(removed)))
        if missing:
            parts.append(Lang.alias.remove_many_missing(aliases=alias_bullets(missing)))
        await finish_alias_reply(event_session, len(names), '\n'.join(parts))


def alias_bullets(aliases: list[str]) -> str:
    return '\n'.join(f'- {alias}' for alias in aliases)


async def finish_alias_reply(event_session: Uninfo, item_count: int, text: str) -> NoReturn:
    if (
        event_session.scene.is_group
        and event_session.adapter in (SupportAdapter.onebot11, SupportAdapter.milky)
        and (item_count > 10 or len(text) > 500)  # noqa: PLR2004
    ):
        with suppress(ApiNotAvailable, SerializeFailed):
            await UniMessage.reference(CustomNode(event_session.self_id, 'Tetris Stats', UniMessage.text(text))).finish(
                fallback=False
            )
    await UniMessage.text(text).finish()


@assign('TETRIO.alias.list')
async def _(player: PlayerDep, event_session: Uninfo):
    async with trigger(
        session_persist_id=await get_session_persist_id(event_session),
        game_platform=GAME_TYPE,
        command_type='alias',
        command_args=['list'],
    ):
        uid = player.user_id or (await player.user).ID
        async with get_session() as session:
            aliases = (await session.scalars(select(TETRIOPlayerAlias.alias).where(TETRIOPlayerAlias.uid == uid))).all()
        text = '\n'.join(aliases) if aliases else Lang.alias.empty()
        await finish_alias_reply(event_session, len(aliases), text)
