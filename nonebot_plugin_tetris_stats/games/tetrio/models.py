from datetime import datetime, timedelta
from uuid import UUID

from nonebot_plugin_orm import Model
from sqlalchemy import ForeignKey, Index, Integer, Interval, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, MappedAsDataclass, mapped_column, relationship

from ...db.models import PydanticType
from ...db.types import UTCDateTime
from .api.schemas.leaderboards.by import BySuccessModel, Entry
from .api.typedefs import ValidRank
from .typedefs import DisplayField, Template


class TETRIOPlayerAlias(MappedAsDataclass, Model):
    __tablename__ = 'nb_t_io_player_alias'

    alias: Mapped[str] = mapped_column(Text, primary_key=True)
    uid: Mapped[str] = mapped_column(String(24), index=True)


class TETRIOPlayerGroup(MappedAsDataclass, Model):
    __tablename__ = 'nb_t_io_group'

    name: Mapped[str] = mapped_column(String(64), primary_key=True)


class TETRIOPlayerGroupMember(MappedAsDataclass, Model):
    __tablename__ = 'nb_t_io_group_member'

    name: Mapped[str] = mapped_column(ForeignKey('nb_t_io_group.name', ondelete='CASCADE'), primary_key=True)
    uid: Mapped[str] = mapped_column(String(24), primary_key=True)


class TETRIODisplayMask(MappedAsDataclass, Model):
    __tablename__ = 'nb_t_io_mask'

    uid: Mapped[str] = mapped_column(String(24), primary_key=True)
    field: Mapped[DisplayField] = mapped_column(String(7), primary_key=True)


class TETRIOUserConfig(MappedAsDataclass, Model):
    __tablename__ = 'nb_t_io_u_cfg'

    id: Mapped[int] = mapped_column(primary_key=True)
    query_template: Mapped[Template] = mapped_column(String(2))
    compare_delta: Mapped[timedelta | None] = mapped_column(Interval(native=True), nullable=True)


class TETRIOLeagueStats(MappedAsDataclass, Model):
    __tablename__ = 'nb_t_io_tl_stats'

    id: Mapped[int] = mapped_column(init=False, primary_key=True)
    raw: Mapped[list['TETRIOLeagueHistorical']] = relationship(back_populates='stats', lazy='noload')
    fields: Mapped[list['TETRIOLeagueStatsField']] = relationship(back_populates='stats')
    update_time: Mapped[datetime] = mapped_column(UTCDateTime(), index=True)


class TETRIOLeagueHistorical(MappedAsDataclass, Model):
    __tablename__ = 'nb_t_io_tl_hist'
    __table_args__ = (
        # 最近快照查询逐行回表 35GB 的 hist 取 update_time, 这个覆盖索引让它走 index-only
        Index('ix_nb_t_io_tl_hist_id_update_time', 'id', 'update_time'),
    )

    id: Mapped[int] = mapped_column(init=False, primary_key=True)
    request_id: Mapped[UUID]
    data: Mapped[BySuccessModel] = mapped_column(PydanticType([], {BySuccessModel}))
    update_time: Mapped[datetime] = mapped_column(UTCDateTime(), index=True)
    stats_id: Mapped[int] = mapped_column(ForeignKey('nb_t_io_tl_stats.id'), init=False, index=True)
    stats: Mapped['TETRIOLeagueStats'] = relationship(back_populates='raw')


entry_type = PydanticType([], {Entry})


class TETRIOLeagueStatsField(MappedAsDataclass, Model):
    __tablename__ = 'nb_t_io_tl_stats_field'

    id: Mapped[int] = mapped_column(init=False, primary_key=True)
    rank: Mapped[ValidRank] = mapped_column(String(2))
    tr_line: Mapped[float]
    player_count: Mapped[int]
    low_pps: Mapped[Entry] = mapped_column(entry_type)
    low_apm: Mapped[Entry] = mapped_column(entry_type)
    low_vs: Mapped[Entry] = mapped_column(entry_type)
    avg_pps: Mapped[float]
    avg_apm: Mapped[float]
    avg_vs: Mapped[float]
    high_pps: Mapped[Entry] = mapped_column(entry_type)
    high_apm: Mapped[Entry] = mapped_column(entry_type)
    high_vs: Mapped[Entry] = mapped_column(entry_type)
    stats_id: Mapped[int] = mapped_column(ForeignKey('nb_t_io_tl_stats.id'), init=False, index=True)
    stats: Mapped['TETRIOLeagueStats'] = relationship(back_populates='fields')


class TETRIOUserUniqueIdentifier(MappedAsDataclass, Model):
    __tablename__ = 'nb_t_io_uid'

    id: Mapped[int] = mapped_column(init=False, primary_key=True)
    user_unique_identifier: Mapped[str] = mapped_column(String(24), unique=True, index=True)


class TETRIOLeagueUserMap(MappedAsDataclass, Model):
    __tablename__ = 'nb_t_io_tl_map'
    __table_args__ = (UniqueConstraint('uid_id', 'hist_id', name='uq_nb_t_io_tl_map_uid_hist'),)

    id: Mapped[int] = mapped_column(init=False, primary_key=True)
    stats_id: Mapped[int] = mapped_column(ForeignKey('nb_t_io_tl_stats.id'))
    uid_id: Mapped[int] = mapped_column(ForeignKey('nb_t_io_uid.id'))
    hist_id: Mapped[int] = mapped_column(ForeignKey('nb_t_io_tl_hist.id'))
    entry_index: Mapped[int] = mapped_column(Integer)
