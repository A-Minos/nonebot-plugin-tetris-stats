from asyncio import Lock
from datetime import UTC, datetime, timedelta
from http import HTTPStatus
from typing import ClassVar
from weakref import WeakValueDictionary

from aiocache import Cache as ACache  # type: ignore[import-untyped]
from nonebot.compat import type_validate_json
from nonebot.log import logger
from pydantic import ValidationError
from yarl import URL

from ....config.config import config
from ....i18n import Lang
from ....utils.exception import RequestError
from ....utils.limit import limit
from ....utils.request import Request
from ..constant import BASE_URL
from .schemas.base import FailedModel, SuccessModel

request = Request(config.tetris.proxy.tetrio or config.tetris.proxy.main)
request.request = limit(timedelta(seconds=1))(request.request)  # type: ignore[method-assign]  # pyright: ignore[reportAttributeAccessIssue]


_USERS_URL = BASE_URL / 'users'


def _is_user_not_found(url: URL, error: RequestError) -> bool:
    if (
        error.status_code != HTTPStatus.NOT_FOUND
        or (body := error.response_body) is None
        or not url.is_absolute()
        or url.origin() != _USERS_URL.origin()
        or url.parts[: len(_USERS_URL.parts)] != _USERS_URL.parts
    ):
        return False

    # Query templates fetch player info, summaries and records concurrently.
    match url.parts[len(_USERS_URL.parts) :]:
        case [player] | [player, 'summaries', _] | [player, 'records', _, _] if player:
            try:
                return type_validate_json(FailedModel, body).error.msg == 'No such user!'
            except ValidationError:
                return False
        case _:
            return False


class Cache:
    cache = ACache(ACache.MEMORY)
    task: ClassVar[WeakValueDictionary[URL, Lock]] = WeakValueDictionary()

    @classmethod
    async def get(cls, url: URL, extra_headers: dict | None = None) -> bytes:
        lock = cls.task.setdefault(url, Lock())
        async with lock:
            if (cached_data := await cls.cache.get(url)) is not None:
                logger.debug(f'{url}: Cache hit!')
                return cached_data
            try:
                response_data = await request.request(url, extra_headers, enable_anti_cloudflare=True)
            except RequestError as error:
                if _is_user_not_found(url, error):
                    raise RequestError(
                        Lang.error.RequestError.TETR_IO.user_not_found, status_code=error.status_code
                    ) from error
                raise
            parsed_data: SuccessModel | FailedModel = type_validate_json(SuccessModel | FailedModel, response_data)  # type: ignore[arg-type]  # pyright: ignore[reportArgumentType]
            if isinstance(parsed_data, SuccessModel):
                await cls.cache.add(
                    url,
                    response_data,
                    (parsed_data.cache.cached_until - datetime.now(UTC)).total_seconds(),
                )
            return response_data
