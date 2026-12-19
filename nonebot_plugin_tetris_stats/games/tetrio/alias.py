from contextlib import suppress
from shlex import split
from typing import Annotated, TypeAlias

from arclet.alconna import Arg, Field, MultiVar
from nonebot.adapters import Bot
from nonebot.exception import ApiNotAvailable
from nonebot.params import Depends
from nonebot_plugin_alconna import Args, Subcommand
from nonebot_plugin_alconna.uniseg import At, CustomNode, SerializeFailed, Text, UniMessage, UniMsg, message_reaction
from nonebot_plugin_orm import get_session
from nonebot_plugin_uninfo import SupportAdapter, Uninfo
from nonebot_plugin_uninfo.orm import get_session_persist_id
from sqlalchemy import delete, select
from sqlalchemy.exc import IntegrityError

from ...db import trigger
from ...i18n import Lang
from ...reactions import reaction_faces
from ...utils.exception import MessageFormatError
from . import alc, assign, command, get_player
from .api import Player
from .constant import GAME_TYPE
from .exception import AliasConflictError, AliasNotFoundError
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


def _validate_bulk_aliases(message: UniMessage, aliases: tuple[str, ...]) -> None:
    # MultiVar 会丢掉部分引号和空白。有歧义时整批都不删。
    if not all(isinstance(segment, Text) for segment in message):
        raise MessageFormatError(Lang.alias.remove_many_format)
    try:
        tokens = split(message.extract_plain_text())
        start = tokens.index('remove') + 1
        for alias in aliases:
            alias.encode('utf-8')
    except ValueError as error:
        raise MessageFormatError(Lang.alias.remove_many_format) from error
    if not aliases or tuple(tokens[start:]) != aliases or any(not alias or '\x00' in alias for alias in aliases):
        raise MessageFormatError(Lang.alias.remove_many_format)


@assign('TETRIO.alias.remove', default_available=False)
async def _(aliases: tuple[str, ...], message: UniMsg, event_session: Uninfo):
    _validate_bulk_aliases(message, aliases)
    unique = set(aliases)
    async with trigger(
        session_persist_id=await get_session_persist_id(event_session),
        game_platform=GAME_TYPE,
        command_type='alias',
        command_args=['remove'],
    ):
        async with get_session() as session:
            connection = await session.connection(bind_arguments={'mapper': TETRIOPlayerAlias})
            result = await connection.execute(delete(TETRIOPlayerAlias).where(TETRIOPlayerAlias.alias.in_(unique)))
            deleted = result.rowcount
            await session.commit()
        if len(aliases) == 1:
            (alias,) = aliases
            if not deleted:
                raise AliasNotFoundError(Lang.alias.not_found, alias=alias)
            await UniMessage(Lang.alias.removed(alias=alias)).finish()
        await UniMessage(Lang.alias.remove_many_summary(deleted=deleted, missing=len(unique) - deleted)).finish()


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
        if (
            event_session.scene.is_group
            and event_session.adapter in (SupportAdapter.onebot11, SupportAdapter.milky)
            and (len(aliases) > 10 or len(text) > 500)  # noqa: PLR2004
        ):
            with suppress(ApiNotAvailable, SerializeFailed):
                await UniMessage.reference(
                    CustomNode(event_session.self_id, 'Tetris Stats', UniMessage.text(text))
                ).finish(fallback=False)
        await UniMessage.text(text).finish()
