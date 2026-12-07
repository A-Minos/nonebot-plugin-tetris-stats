from json import dumps
from shlex import split
from typing import Annotated, TypeAlias

from arclet.alconna import Arg, MultiVar
from nonebot.adapters import Bot
from nonebot.params import Depends
from nonebot_plugin_alconna import Args, Subcommand
from nonebot_plugin_alconna.uniseg import Text, UniMessage, UniMsg, message_reaction
from nonebot_plugin_orm import get_session
from nonebot_plugin_uninfo import Uninfo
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
            Args(Arg('alias', str), Arg('account', get_player)),
            help_text=Lang.command.tetrio.alias.add.description.cast(),
        ),
        Subcommand(
            'remove',
            Args(Arg('aliases', MultiVar(str, '+'))),
            help_text=Lang.command.tetrio.alias.remove.description.cast(),
        ),
        Subcommand('list', Args(Arg('who', str)), help_text=Lang.command.tetrio.alias.list.description.cast()),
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
        await UniMessage(Lang.alias.saved(alias=alias)).finish()


_MAX_BATCH = 100
_MAX_MISSING_PREVIEWS = 5
_MAX_PREVIEW_LENGTH = 32


def _validate_bulk_aliases(message: UniMessage, aliases: tuple[str, ...]) -> None:
    # MultiVar supplies the values. Reject malformed quoting or ambiguous
    # tokens rather than letting a destructive command delete a different alias.
    if not all(isinstance(segment, Text) for segment in message):
        raise MessageFormatError(Lang.alias.remove_many_format)
    try:
        tokens = split(message.extract_plain_text())
        start = tokens.index('remove') + 1
        for alias in aliases:
            alias.encode('utf-8')
    except ValueError as error:
        raise MessageFormatError(Lang.alias.remove_many_format) from error

    if (
        not 1 <= len(aliases) <= _MAX_BATCH
        or tuple(tokens[start:]) != aliases
        or not all(alias and '\x00' not in alias for alias in aliases)
    ):
        raise MessageFormatError(Lang.alias.remove_many_format)


def _missing_preview(alias: str) -> str:
    clipped = alias[:_MAX_PREVIEW_LENGTH]
    return dumps(clipped + ('…' if alias != clipped else ''), ensure_ascii=False)


@assign('TETRIO.alias.remove', default_available=False)
async def _(aliases: tuple[str, ...], message: UniMsg, event_session: Uninfo):
    _validate_bulk_aliases(message, aliases)
    unique_aliases = tuple(dict.fromkeys(aliases))
    async with trigger(
        session_persist_id=await get_session_persist_id(event_session),
        game_platform=GAME_TYPE,
        command_type='alias',
        command_args=['remove'],
    ):
        async with get_session() as session:
            deleted = set(
                await session.scalars(
                    delete(TETRIOPlayerAlias)
                    .where(TETRIOPlayerAlias.alias.in_(unique_aliases))
                    .returning(TETRIOPlayerAlias.alias)
                )
            )
            await session.commit()
        if len(aliases) == 1:
            alias = aliases[0]
            if alias not in deleted:
                raise AliasNotFoundError(Lang.alias.not_found, alias=alias)
            await UniMessage(Lang.alias.removed(alias=alias)).finish()
        missing = [alias for alias in unique_aliases if alias not in deleted]
        summary = Lang.alias.remove_many_summary(deleted=len(deleted), missing=len(missing))
        if missing:
            previews = ', '.join(_missing_preview(alias) for alias in missing[:_MAX_MISSING_PREVIEWS])
            if len(missing) > _MAX_MISSING_PREVIEWS:
                previews += ', …'
            summary += Lang.alias.remove_many_missing(aliases=previews)
        await UniMessage(summary).finish()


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
        await UniMessage('\n'.join(aliases) if aliases else Lang.alias.empty()).finish()
