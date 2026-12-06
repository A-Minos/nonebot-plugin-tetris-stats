from arclet.alconna import Arg
from nonebot_plugin_alconna import Args, Subcommand
from nonebot_plugin_alconna.uniseg import UniMessage
from nonebot_plugin_orm import Model, get_session
from sqlalchemy import String, Text, delete, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Mapped, MappedAsDataclass, mapped_column

from ...i18n import Lang
from ...utils.exception import MessageFormatError
from . import assign, get_player
from .alias import alias_command
from .api import Player
from .models import TETRIOPlayerAlias

_QUEUE_LIMIT = 8
_PREVIEW_LIMIT = 64


class TETRIOAliasNomination(MappedAsDataclass, Model):
    __tablename__ = 'nb_t_io_alias_nomination'
    # Pending IDs must not be reused: a reviewer can act on an older queue message.
    __table_args__ = {'sqlite_autoincrement': True}  # noqa: RUF012

    id: Mapped[int] = mapped_column(init=False, primary_key=True)
    alias: Mapped[str] = mapped_column(Text, unique=True)
    uid: Mapped[str] = mapped_column(String(24))


alias_command.add(
    Subcommand(
        'nominate',
        Args(Arg('alias', str), Arg('account', get_player)),
        help_text=Lang.alias.nominate_help.cast(),
    )
)
alias_command.add(Subcommand('pending', help_text=Lang.alias.pending_help.cast()))
alias_command.add(
    Subcommand(
        'approve',
        Args(Arg('nomination_id', int), Arg('alias', str)),
        help_text=Lang.alias.approve_help.cast(),
    )
)
alias_command.add(
    Subcommand(
        'reject',
        Args(Arg('nomination_id', int)),
        help_text=Lang.alias.reject_help.cast(),
    )
)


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
            if (
                await session.scalar(select(TETRIOAliasNomination.id).where(TETRIOAliasNomination.alias == alias))
                is None
            ):
                raise
            await UniMessage(Lang.alias.nominate_pending()).finish()
    await UniMessage(Lang.alias.nominated(id=nomination_id)).finish()


@assign('TETRIO.alias.pending', default_available=False)
async def _():
    async with get_session() as session:
        pending = (
            await session.scalars(select(TETRIOAliasNomination).order_by(TETRIOAliasNomination.id).limit(_QUEUE_LIMIT))
        ).all()
    if not pending:
        await UniMessage(Lang.alias.pending_empty()).finish()
    lines = [Lang.alias.pending_help()]
    for nomination in pending:
        # Quote control characters and bound the length of the queue reply. Approval still requires the exact alias.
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
            # Do not replace an active alias and leave the nomination pending for rejection.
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
