from dataclasses import dataclass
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
from . import alc, assign, command, get_player
from .api import Player
from .exception import LeagueSnapshotNotFoundError
from .list import render_league_list
from .mask import display_name, get_masks
from .models import TETRIOPlayerGroup, TETRIOPlayerGroupMember
from .rank.snapshot import LeagueListEntry, get_league_entries

PAGE_SIZE = 25


command.add(
    Subcommand(
        'group',
        Subcommand('list', help_text=Lang.command.tetrio.group.list.description.cast()),
        Subcommand(
            'show',
            Args(Arg('name', str)),
            Option(
                '--page',
                Args['page', Annotated[int, lambda x: x >= 1]],
                help_text=Lang.command.tetrio.group.show.options.page.help.cast(),
            ),
            help_text=Lang.command.tetrio.group.show.description.cast(),
        ),
        Subcommand(
            'create',
            Args(Arg('name', str)),
            help_text=Lang.command.tetrio.group.create.description.cast(),
        ),
        Subcommand(
            'delete',
            Args(Arg('name', str)),
            help_text=Lang.command.tetrio.group.delete.description.cast(),
        ),
        Subcommand(
            'add',
            Args(Arg('name', str), Arg('account', get_player)),
            help_text=Lang.command.tetrio.group.add.description.cast(),
        ),
        Subcommand(
            'remove',
            Args(Arg('name', str), Arg('account', get_player)),
            help_text=Lang.command.tetrio.group.remove.description.cast(),
        ),
        help_text=Lang.command.tetrio.group.description.cast(),
    )
)
alc.shortcut(
    r'(?i:io)\s*(?i:group)',
    command='tstats TETR.IO group',
    humanized=Lang.command.tetrio.group.shortcut.cast(),
)


async def require_group(session: AsyncSession, name: str, *, lock: bool = False) -> None:
    if await session.get(TETRIOPlayerGroup, name, with_for_update=lock) is None:
        raise NeedCatchError(Lang.player_group.not_found, name=name)


@assign('TETRIO.group.list')
async def _():
    async with get_session() as session:
        names = (await session.scalars(select(TETRIOPlayerGroup.name).order_by(TETRIOPlayerGroup.name))).all()
    await UniMessage('\n'.join(names) if names else Lang.player_group.no_groups()).finish()


@dataclass(slots=True)
class GroupMembers:
    ranked: list[LeagueListEntry]
    missing: list[str]


async def group_members(session: AsyncSession, name: str) -> GroupMembers:
    await require_group(session, name)
    unmatched_uids = set(
        await session.scalars(select(TETRIOPlayerGroupMember.uid).where(TETRIOPlayerGroupMember.name == name))
    )
    if not unmatched_uids:
        return GroupMembers(ranked=[], missing=[])
    try:
        entries = await get_league_entries(session)
    except LeagueSnapshotNotFoundError:
        return GroupMembers(ranked=[], missing=sorted(unmatched_uids))

    ranked: list[LeagueListEntry] = []
    for entry in entries:
        if entry.id in unmatched_uids:
            unmatched_uids.remove(entry.id)
            ranked.append(entry)
    ranked.sort(key=lambda entry: entry.tr, reverse=True)
    return GroupMembers(ranked=ranked, missing=sorted(unmatched_uids))


@assign('TETRIO.group.show')
async def _(name: str, page: int = 1):
    async with get_session() as session:
        members = await group_members(session, name)
    total = len(members.ranked) + len(members.missing)
    if not total:
        await UniMessage(Lang.player_group.empty(name=name)).finish()

    pages = (total + PAGE_SIZE - 1) // PAGE_SIZE
    if page > pages:
        raise NeedCatchError(Lang.player_group.page_out_of_range, pages=pages)
    start = (page - 1) * PAGE_SIZE
    result = UniMessage(
        Lang.player_group.roster(name=name, ranked=len(members.ranked), total=total, page=page, pages=pages)
    )
    ranked_page = members.ranked[start : start + PAGE_SIZE]
    if ranked_page:
        result += UniMessage('\n') + UniMessage.image(raw=await render_league_list(ranked_page))

    # 榜单和未上榜成员共用一套页码。
    offset = max(0, start - len(members.ranked))
    if missing_page := members.missing[offset : offset + PAGE_SIZE - len(ranked_page)]:
        masks = await get_masks(missing_page)
        names = '\n'.join(display_name(uid, masks.get(uid, ())) for uid in missing_page)
        result += UniMessage('\n' + Lang.player_group.missing_entries() + '\n' + names)
    await result.finish()


@assign('TETRIO.group.create', default_available=False)
async def _(name: str):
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
    async with get_session() as session:
        await require_group(session, name, lock=True)
        await session.execute(delete(TETRIOPlayerGroupMember).where(TETRIOPlayerGroupMember.name == name))
        await session.execute(delete(TETRIOPlayerGroup).where(TETRIOPlayerGroup.name == name))
        await session.commit()
    await UniMessage(Lang.player_group.deleted(name=name)).finish()


@assign('TETRIO.group.add', default_available=False)
async def _(name: str, account: Player):
    async with get_session() as session:
        await require_group(session, name)
    uid = (await account.user).ID
    async with get_session() as session:
        await require_group(session, name, lock=True)
        session.add(TETRIOPlayerGroupMember(name=name, uid=uid))
        try:
            await session.commit()
        except IntegrityError as error:
            await session.rollback()
            if await session.get(TETRIOPlayerGroupMember, (name, uid)) is None:
                raise
            raise NeedCatchError(Lang.player_group.member_exists, name=name) from error
    await UniMessage(Lang.player_group.member_added(name=name)).finish()


@assign('TETRIO.group.remove', default_available=False)
async def _(name: str, account: Player):
    uid = account.user_id or (await account.user).ID
    async with get_session() as session:
        await require_group(session, name, lock=True)
        member = await session.get(TETRIOPlayerGroupMember, (name, uid))
        if member is None:
            raise NeedCatchError(Lang.player_group.member_not_found, name=name)
        await session.delete(member)
        await session.commit()
    await UniMessage(Lang.player_group.member_removed(name=name)).finish()
