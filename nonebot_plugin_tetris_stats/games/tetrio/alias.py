from json import JSONDecodeError, dumps, loads
from re import compile as re_compile
from typing import Annotated, TypeAlias

from arclet.alconna import AllParam, Arg
from nonebot.adapters import Bot, Event
from nonebot.params import Depends
from nonebot_plugin_alconna import Args, Subcommand
from nonebot_plugin_alconna.uniseg import UniMessage, message_reaction
from nonebot_plugin_orm import get_session
from nonebot_plugin_uninfo import Uninfo
from nonebot_plugin_uninfo.orm import get_session_persist_id
from sqlalchemy import delete, select
from sqlalchemy.exc import IntegrityError

from ...db import trigger
from ...i18n import Lang
from ...permission import command_permission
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
        Subcommand('remove', Args(Arg('alias', str)), help_text=Lang.command.tetrio.alias.remove.description.cast()),
        Subcommand(
            'remove-many',
            Args(Arg('json', AllParam)),
            help_text=Lang.command.tetrio.alias.remove_many.description.cast(),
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


@assign('TETRIO.alias.remove', default_available=False)
async def _(alias: str, event_session: Uninfo):
    async with trigger(
        session_persist_id=await get_session_persist_id(event_session),
        game_platform=GAME_TYPE,
        command_type='alias',
        command_args=['remove'],
    ):
        async with get_session() as session:
            entry = await session.get(TETRIOPlayerAlias, alias)
            if entry is None:
                raise AliasNotFoundError(Lang.alias.not_found, alias=alias)
            await session.delete(entry)
            await session.commit()
        await UniMessage(Lang.alias.removed(alias=alias)).finish()


_BULK_REMOVE = re_compile(
    r'(?i)\s*/?(?:io\s*alias|(?:tstats|tetris-stats)\s+(?:tetr\.?io|io)\s+alias)\s+remove-many\s+'
)
_MAX_BATCH = 100
_MAX_MISSING_PREVIEWS = 5
_MAX_PREVIEW_LENGTH = 32


def _read_bulk_aliases(event: Event) -> list[str]:
    message = event.get_message()
    if not all(segment.is_text() for segment in message):
        raise MessageFormatError(Lang.alias.remove_many_format)
    # Read the original text, not the parser tokens: the latter can remove
    # quotes, fold whitespace, and split a multi-line alias.
    original = message.extract_plain_text()
    match = _BULK_REMOVE.match(original)
    if match is None:
        raise MessageFormatError(Lang.alias.remove_many_format)
    try:
        values = loads(original[match.end() :])
        if (
            not isinstance(values, list)
            or not 1 <= len(values) <= _MAX_BATCH
            or not all(isinstance(value, str) and value and '\x00' not in value for value in values)
        ):
            raise MessageFormatError(Lang.alias.remove_many_format)
        for value in values:
            value.encode('utf-8')
    except (JSONDecodeError, UnicodeEncodeError, RecursionError) as error:
        raise MessageFormatError(Lang.alias.remove_many_format) from error
    return list(dict.fromkeys(values))


def _missing_preview(alias: str) -> str:
    clipped = alias[:_MAX_PREVIEW_LENGTH]
    return dumps(clipped + ('…' if alias != clipped else ''), ensure_ascii=False)


@alc.assign(
    'TETRIO.alias.remove-many', parameterless=command_permission('TETRIO', 'alias.remove', default_available=False)
)
async def _(event: Event, event_session: Uninfo):
    aliases = _read_bulk_aliases(event)
    async with trigger(
        session_persist_id=await get_session_persist_id(event_session),
        game_platform=GAME_TYPE,
        command_type='alias',
        command_args=['remove-many'],
    ):
        async with get_session() as session:
            deleted = set(
                await session.scalars(
                    delete(TETRIOPlayerAlias)
                    .where(TETRIOPlayerAlias.alias.in_(aliases))
                    .returning(TETRIOPlayerAlias.alias)
                )
            )
            await session.commit()
        missing = [alias for alias in aliases if alias not in deleted]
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
