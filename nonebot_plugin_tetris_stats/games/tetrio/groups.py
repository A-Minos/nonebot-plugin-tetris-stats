from typing import Annotated

from arclet.alconna import Arg
from nonebot_plugin_alconna import Args, Option, Subcommand
from nonebot_plugin_alconna.uniseg import UniMessage
from nonebot_plugin_orm import get_session
from sqlalchemy import delete, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from ...i18n import Lang
from ...utils.exception import NeedCatchError
from .. import assign
from . import alc, command, get_player
from .constant import USER_ID
from .exception import LeagueSnapshotNotFoundError
from .list import render_league_list
from .mask import display_name, get_masks
from .models import TETRIOPlayerGroup, TETRIOPlayerGroupMember
from .rank.snapshot import LeagueListQuery, query_league_list

_PAGE_SIZE = 25

command.add(
    Subcommand(
        'group',
        Subcommand('list', help_text=Lang.player_group.list_help.cast()),
        Subcommand(
            'show',
            Args(Arg('name', str)),
            Option(
                '--page', Args['page', Annotated[int, lambda x: x >= 1]], help_text=Lang.player_group.page_help.cast()
            ),
            help_text=Lang.player_group.show_help.cast(),
        ),
        Subcommand('create', Args(Arg('name', str)), help_text=Lang.player_group.create_help.cast()),
        Subcommand('delete', Args(Arg('name', str)), help_text=Lang.player_group.delete_help.cast()),
        Subcommand('add', Args(Arg('name', str), Arg('account', str)), help_text=Lang.player_group.add_help.cast()),
        Subcommand(
            'remove', Args(Arg('name', str), Arg('account', str)), help_text=Lang.player_group.remove_help.cast()
        ),
        help_text=Lang.player_group.help.cast(),
    )
)
alc.shortcut(
    r'(?i:io)\s*(?i:group)',
    command='tstats TETR.IO group',
    humanized=Lang.player_group.shortcut.cast(),
)


def normalize_group_name(name: str) -> str:
    name = name.strip()
    max_name_length = 64
    if not 1 <= len(name) <= max_name_length or not name.isprintable():
        raise NeedCatchError(Lang.player_group.invalid_name)
    return name


async def require_group(session: AsyncSession, name: str, *, lock: bool = False) -> None:
    if await session.get(TETRIOPlayerGroup, name, with_for_update=lock) is None:
        raise NeedCatchError(Lang.player_group.not_found, name=name)


@assign('TETRIO.group.list')
async def _():
    async with get_session() as session:
        names = (await session.scalars(select(TETRIOPlayerGroup.name).order_by(TETRIOPlayerGroup.name))).all()
    await UniMessage('\n'.join(names) if names else Lang.player_group.no_groups()).finish()


@assign('TETRIO.group.show')
async def _(name: str, page: int = 1):
    name = normalize_group_name(name)
    async with get_session() as session:
        await require_group(session, name)
        uids = frozenset(
            await session.scalars(select(TETRIOPlayerGroupMember.uid).where(TETRIOPlayerGroupMember.name == name))
        )
        if not uids:
            await UniMessage(Lang.player_group.empty(name=name)).finish()
        try:
            entries = await query_league_list(session, LeagueListQuery(uids=uids, limit=len(uids)))
        except LeagueSnapshotNotFoundError:
            entries = []

    missing = sorted(uids.difference(entry.id for entry in entries))
    pages = (len(uids) + _PAGE_SIZE - 1) // _PAGE_SIZE
    if page > pages:
        raise NeedCatchError(Lang.player_group.page_out_of_range, pages=pages)
    start = (page - 1) * _PAGE_SIZE
    stop = start + _PAGE_SIZE
    heading = Lang.player_group.roster(name=name, ranked=len(entries), total=len(uids), page=page, pages=pages)
    result = UniMessage(heading + '\n')
    if ranked_page := entries[start:stop]:
        result += UniMessage.image(raw=await render_league_list(ranked_page))
    if missing_page := missing[max(0, start - len(entries)) : max(0, stop - len(entries))]:
        masks = await get_masks(missing_page)
        names = '\n'.join(display_name(uid, masks.get(uid, ())) for uid in missing_page)
        result += UniMessage('\n' + Lang.player_group.missing_entries() + '\n' + names)
    await result.finish()


@assign('TETRIO.group.create', default_available=False)
async def _(name: str):
    name = normalize_group_name(name)
    async with get_session() as session:
        session.add(TETRIOPlayerGroup(name=name))
        try:
            await session.commit()
        except IntegrityError as error:
            await session.rollback()
            if await session.get(TETRIOPlayerGroup, name) is None:
                raise
            raise NeedCatchError(Lang.player_group.exists, name=name) from error
    await UniMessage(Lang.player_group.created(name=name)).finish()


@assign('TETRIO.group.delete', default_available=False)
async def _(name: str):
    name = normalize_group_name(name)
    async with get_session() as session:
        await require_group(session, name, lock=True)
        await session.execute(delete(TETRIOPlayerGroupMember).where(TETRIOPlayerGroupMember.name == name))
        await session.execute(delete(TETRIOPlayerGroup).where(TETRIOPlayerGroup.name == name))
        await session.commit()
    await UniMessage(Lang.player_group.deleted(name=name)).finish()


@assign('TETRIO.group.add', default_available=False)
async def _(name: str, account: str):
    name = normalize_group_name(name)
    async with get_session() as session:
        await require_group(session, name)
    player = await get_player(account.lower()).user
    async with get_session() as session:
        await require_group(session, name, lock=True)
        session.add(TETRIOPlayerGroupMember(name=name, uid=player.ID))
        try:
            await session.commit()
        except IntegrityError as error:
            await session.rollback()
            if await session.get(TETRIOPlayerGroupMember, (name, player.ID)) is None:
                raise
            raise NeedCatchError(Lang.player_group.member_exists, name=name) from error
    await UniMessage(Lang.player_group.member_added(name=name)).finish()


@assign('TETRIO.group.remove', default_available=False)
async def _(name: str, account: str):
    name = normalize_group_name(name)
    uid = account.lower() if USER_ID.fullmatch(account.lower()) else (await get_player(account).user).ID
    async with get_session() as session:
        await require_group(session, name, lock=True)
        member = await session.get(TETRIOPlayerGroupMember, (name, uid))
        if member is None:
            raise NeedCatchError(Lang.player_group.member_not_found, name=name)
        await session.delete(member)
        await session.commit()
    await UniMessage(Lang.player_group.member_removed(name=name)).finish()
