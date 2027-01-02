from typing import Literal, overload
from uuid import UUID

from nonebot import __version__ as __nonebot_version__
from nonebot.compat import type_validate_json
from yarl import URL

from ....i18n import Lang
from ....utils.exception import RequestError
from ....version import __version__
from ..constant import BASE_URL
from .cache import Cache
from .schemas.base import FailedModel
from .schemas.leaderboards import Parameter
from .schemas.leaderboards.by import By, BySuccessModel
from .schemas.leaderboards.solo import Solo, SoloSuccessModel
from .schemas.leaderboards.zenith import Zenith, ZenithSuccessModel


async def by(
    by_type: Literal['league', 'xp', 'ar'], parameter: Parameter, x_session_id: UUID | None = None
) -> BySuccessModel:
    model: By = type_validate_json(
        By,  # type: ignore[arg-type]  # pyright: ignore[reportArgumentType]
        await get(
            BASE_URL / f'users/by/{by_type}',
            parameter,
            {
                'X-Session-ID': str(x_session_id),
                # TETRA CHANNEL 会拦截含 tetris 的 UA。插件名和仓库地址都含这个词。
                'User-Agent': (
                    f'NoneBot-RankStats/{__version__} (+https://github.com/shoucandanghehe) NoneBot2/{__nonebot_version__}'
                ),
            }
            if x_session_id is not None
            else None,
        ),
    )
    if isinstance(model, FailedModel):
        raise RequestError(Lang.error.RequestError.TETR_IO.leaderboard, detail=model.error)
    return model


@overload
async def records(
    records_type: Literal['40l', 'blitz'],
    scope: str = '_global',
    revolution_id: str | None = None,
    *,
    parameter: Parameter,
) -> SoloSuccessModel: ...


@overload
async def records(
    records_type: Literal['zenith', 'zenithex'],
    scope: str = '_global',
    revolution_id: str | None = None,
    *,
    parameter: Parameter,
) -> ZenithSuccessModel: ...


async def records(
    records_type: Literal['40l', 'blitz', 'zenith', 'zenithex'],
    scope: str = '_global',
    revolution_id: str | None = None,
    *,
    parameter: Parameter,
) -> SoloSuccessModel | ZenithSuccessModel:
    model: Solo | Zenith
    match records_type:
        case '40l' | 'blitz':
            model = type_validate_json(
                Solo,  # type: ignore[arg-type]  # pyright: ignore[reportArgumentType]
                await get(
                    BASE_URL / 'records' / f'{records_type}{scope}{revolution_id if revolution_id is not None else ""}',
                    parameter,
                ),
            )
        case 'zenith' | 'zenithex':
            model = type_validate_json(
                Zenith,  # type: ignore[arg-type]  # pyright: ignore[reportArgumentType]
                await get(
                    BASE_URL / 'records' / f'{records_type}{scope}{revolution_id if revolution_id is not None else ""}',
                    parameter,
                ),
            )
    if isinstance(model, FailedModel):
        raise RequestError(Lang.error.RequestError.TETR_IO.leaderboard, detail=model.error)
    return model


async def get(url: URL, parameter: Parameter, extra_headers: dict[str, str] | None = None) -> bytes:
    response = await Cache.get(url % parameter.to_params(), extra_headers)
    response.raise_for_status()
    return response.content
