from asyncio import Lock
from datetime import UTC, datetime, timedelta
from http import HTTPStatus
from typing import ClassVar
from weakref import WeakValueDictionary

from aiocache import Cache as ACache  # type: ignore[import-untyped]
from nonebot.compat import type_validate_json
from nonebot.log import logger
from yarl import URL

from ....config.config import config
from ....utils.limit import limit
from ....utils.request import Request, Response
from .schemas.base import FailedModel, SuccessModel

request = Request(config.tetris.proxy.tetrio or config.tetris.proxy.main)
request.request = limit(timedelta(seconds=1))(request.request)  # type: ignore[method-assign]  # pyright: ignore[reportAttributeAccessIssue]


class Cache:
    cache = ACache(ACache.MEMORY)
    task: ClassVar[WeakValueDictionary[URL, Lock]] = WeakValueDictionary()

    @classmethod
    async def get(cls, url: URL, extra_headers: dict[str, str] | None = None) -> Response:
        lock = cls.task.setdefault(url, Lock())
        async with lock:
            if (cached_response := await cls.cache.get(url)) is not None:
                logger.debug(f'{url}: Cache hit!')
                return cached_response
            response = await request.request(url, extra_headers, enable_anti_cloudflare=True)
            if response.status_code != HTTPStatus.OK:
                return response
            parsed_data: SuccessModel | FailedModel = type_validate_json(
                SuccessModel | FailedModel,  # type: ignore[arg-type]  # pyright: ignore[reportArgumentType]
                response.content,
            )
            if isinstance(parsed_data, SuccessModel):
                await cls.cache.add(
                    url,
                    response,
                    (parsed_data.cache.cached_until - datetime.now(UTC)).total_seconds(),
                )
            return response
