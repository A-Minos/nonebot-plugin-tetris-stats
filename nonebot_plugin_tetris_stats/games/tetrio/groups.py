from typing import Annotated

from arclet.alconna import Arg
from nepattern import BasePattern, MatchMode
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
MAX_NAME_LENGTH = 64


def normalize_group_name(name: str) -> str:
    name = name.strip()
    if not 1 <= len(name) <= MAX_NAME_LENGTH or not name.isprintable():
        raise ValueError(Lang.player_group.invalid_name())
    return name


group_name = BasePattern(mode=MatchMode.VALUE_OPERATE, origin=str, converter=lambda _, name: normalize_group_name(name))


def group_account(account: str) -> Player:
    return get_player(account.lower())


command.add(
    Subcommand(
        'group',
        Subcommand('list', help_text=Lang.command.tetrio.group.list.description.cast()),
        Subcommand(
            'show',
            Args(Arg('name', group_name)),
            Option(
                '--page',
                Args['page', Annotated[int, lambda x: x >= 1]],
                help_text=Lang.command.tetrio.group.show.options.page.help.cast(),
            ),
            help_text=Lang.command.tetrio.group.show.description.cast(),
        ),
        Subcommand(
            'create',
            Args(Arg('name', group_name)),
            help_text=Lang.command.tetrio.group.create.description.cast(),
        ),
        Subcommand(
            'delete',
            Args(Arg('name', group_name)),
            help_text=Lang.command.tetrio.group.delete.description.cast(),
        ),
        Subcommand(
            'add',
            Args(Arg('name', group_name), Arg('account', group_account)),
            help_text=Lang.command.tetrio.group.add.description.cast(),
        ),
        Subcommand(
            'remove',
            Args(Arg('name', group_name), Arg('account', group_account)),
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


async def group_members(session: AsyncSession, name: str) -> tuple[list[LeagueListEntry], list[str]]:
    await require_group(session, name)
    missing = set(
        await session.scalars(select(TETRIOPlayerGroupMember.uid).where(TETRIOPlayerGroupMember.name == name))
    )
    if not missing:
        return [], []
    try:
        entries = await get_league_entries(session)
    except LeagueSnapshotNotFoundError:
        return [], sorted(missing)

    ranked: list[LeagueListEntry] = []
    for entry in entries:
        if entry.id in missing:
            missing.remove(entry.id)
            ranked.append(entry)
    ranked.sort(key=lambda entry: entry.tr, reverse=True)
    return ranked, sorted(missing)


@assign('TETRIO.group.show')
async def _(name: str, page: int = 1):
    async with get_session() as session:
        ranked, missing = await group_members(session, name)
    total = len(ranked) + len(missing)
    if not total:
        await UniMessage(Lang.player_group.empty(name=name)).finish()

    pages = (total + PAGE_SIZE - 1) // PAGE_SIZE
    if page > pages:
        raise NeedCatchError(Lang.player_group.page_out_of_range, pages=pages)
    start = (page - 1) * PAGE_SIZE
    result = UniMessage(Lang.player_group.roster(name=name, ranked=len(ranked), total=total, page=page, pages=pages))
    ranked_page = ranked[start : start + PAGE_SIZE]
    if ranked_page:
        result += UniMessage('\n') + UniMessage.image(raw=await render_league_list(ranked_page))

    # 榜单和未上榜成员共用一套页码。
    offset = max(0, start - len(ranked))
    if missing_page := missing[offset : offset + PAGE_SIZE - len(ranked_page)]:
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
