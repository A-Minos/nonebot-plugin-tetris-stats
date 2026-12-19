from nonebot_plugin_alconna.uniseg import UniMessage
from nonebot_plugin_orm import get_session
from sqlalchemy import delete, select
from sqlalchemy.exc import IntegrityError

from ...i18n import Lang
from ...utils.exception import MessageFormatError
from . import assign
from .api import Player
from .models import TETRIOAliasNomination, TETRIOPlayerAlias

_QUEUE_LIMIT = 8
_PREVIEW_LIMIT = 64


@assign('TETRIO.alias.nominate', default_available=False)
async def _(alias: str, account: Player):
    if '~' in alias:
        raise MessageFormatError(Lang.alias.reserved_character)
    uid = (await account.user).ID
    async with get_session() as session:
        if await session.get(TETRIOPlayerAlias, alias) is not None:
            await UniMessage(Lang.alias.nominate_exists()).finish()
        nomination = TETRIOAliasNomination(alias=alias, uid=uid)
        try:
            session.add(nomination)
            await session.flush()
            nomination_id = nomination.id
            await session.commit()
        except IntegrityError:
            await session.rollback()
            existing = await session.scalar(
                select(TETRIOAliasNomination.id).where(TETRIOAliasNomination.alias == alias)
            )
            if existing is None:
                raise
            await UniMessage(Lang.alias.nominate_pending()).finish()
    await UniMessage(Lang.alias.nominated(id=nomination_id)).finish()


@assign('TETRIO.alias.pending', default_available=False)
async def _():
    async with get_session() as session:
        statement = select(TETRIOAliasNomination).order_by(TETRIOAliasNomination.id).limit(_QUEUE_LIMIT)
        pending = (await session.scalars(statement)).all()
    if not pending:
        await UniMessage(Lang.alias.pending_empty()).finish()
    lines = [Lang.command.tetrio.alias.pending.description()]
    for nomination in pending:
        preview = repr(nomination.alias[:_PREVIEW_LIMIT]) + ('…' if len(nomination.alias) > _PREVIEW_LIMIT else '')
        lines.append(f'#{nomination.id} {preview} → {nomination.uid}')
    await UniMessage('\n'.join(lines)).finish()


@assign('TETRIO.alias.approve', default_available=False)
async def _(nomination_id: int, alias: str):
    async with get_session() as session:
        uid = await session.scalar(
            delete(TETRIOAliasNomination)
            .where(TETRIOAliasNomination.id == nomination_id, TETRIOAliasNomination.alias == alias)
            .returning(TETRIOAliasNomination.uid)
        )
        if uid is None:
            await UniMessage(Lang.alias.approve_missing()).finish()
        session.add(TETRIOPlayerAlias(alias=alias, uid=uid))
        try:
            await session.commit()
        except IntegrityError:
            await session.rollback()
            if await session.get(TETRIOPlayerAlias, alias) is None:
                raise
            await UniMessage(Lang.alias.nominate_exists()).finish()
    await UniMessage(Lang.alias.nomination_approved(id=nomination_id)).finish()


@assign('TETRIO.alias.reject', default_available=False)
async def _(nomination_id: int):
    async with get_session() as session:
        removed = await session.scalar(
            delete(TETRIOAliasNomination)
            .where(TETRIOAliasNomination.id == nomination_id)
            .returning(TETRIOAliasNomination.id)
        )
        if removed is None:
            await UniMessage(Lang.alias.nomination_missing()).finish()
        await session.commit()
    await UniMessage(Lang.alias.nomination_rejected(id=nomination_id)).finish()
