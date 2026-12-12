from collections.abc import Sequence
from dataclasses import dataclass
from http import HTTPStatus
from http.client import responses

from fake_useragent import UserAgent
from msgspec import DecodeError, Struct, json
from niquests import AsyncSession, exceptions
from niquests.packages import urllib3
from nonebot import get_driver
from nonebot.log import logger
from yarl import URL

from ..config.config import CACHE_PATH, config
from ..i18n import Lang
from .browser import BrowserManager
from .exception import RequestError

driver = get_driver()
decoder = json.Decoder()


def create_session(proxy: str | None, timeout: float) -> AsyncSession:
    client = AsyncSession(timeout=timeout)
    if proxy is not None:
        client.trust_env = False
        client.proxies = {'http': proxy, 'https': proxy}
    return client


@dataclass(frozen=True)
class Response:
    status_code: int
    content: bytes

    def raise_for_status(self) -> None:
        if self.status_code != HTTPStatus.OK:
            raise RequestError(
                Lang.error.RequestError.request.response,
                status_code=self.status_code,
                reason=responses.get(self.status_code, ''),
                body=self.content.decode(errors='replace'),
            )


class CloudflareCache(Struct):
    headers: dict[str, str] | None = None
    cookies: dict[str, str] | None = None


class AntiCloudflare:
    cache_decoder = json.Decoder(type=CloudflareCache)

    def __init__(self, domain_suffix: str) -> None:
        self.domain_suffix = domain_suffix
        self.cache_path = CACHE_PATH / f'{self.domain_suffix}_cloudflare_cache.json'
        self._headers: dict[str, str] | None = None
        self._cookies: dict[str, str] | None = None
        self.read_cache()

    def read_cache(self) -> None:
        """读取缓存文件"""
        try:
            cache: CloudflareCache = self.cache_decoder.decode(self.cache_path.read_text(encoding='UTF-8'))
            self._headers = cache.headers
            self._cookies = cache.cookies
        except (OSError, DecodeError):
            self.cache_path.unlink(missing_ok=True)
            self.write_cache()

    def write_cache(self) -> None:
        """写入缓存文件"""
        self.cache_path.write_bytes(json.encode(CloudflareCache(headers=self.headers, cookies=self.cookies)))

    @property
    def headers(self) -> dict[str, str] | None:
        return self._headers

    @headers.setter
    def headers(self, value: dict[str, str] | None) -> None:
        self._headers = value
        self.write_cache()

    @property
    def cookies(self) -> dict[str, str] | None:
        return self._cookies

    @cookies.setter
    def cookies(self, value: dict[str, str] | None) -> None:
        self._cookies = value
        self.write_cache()

    async def __call__(self, url: str, proxy: str | None = None) -> Response:
        """用firefox硬穿五秒盾"""
        browser = await BrowserManager.get_browser()
        async with (
            await browser.new_context(proxy={'server': proxy} if proxy is not None else None) as context,
            await context.new_page() as page,
        ):
            response = await page.goto(url)
            attempts = 0
            while attempts < 60:  # noqa: PLR2004
                attempts += 1
                text = await page.locator('body').text_content()
                if text is None:
                    await page.wait_for_timeout(1000)
                    continue
                if await page.title() == 'Please Wait... | Cloudflare':
                    logger.warning('疑似触发了 Cloudflare 的验证码')
                    break
                try:
                    decoder.decode(text)
                except DecodeError:
                    await page.wait_for_timeout(1000)
                else:
                    if response is None:
                        raise RequestError(Lang.error.RequestError.request.api)
                    self.headers = await response.request.all_headers()
                    try:
                        self.cookies = {
                            name: value
                            for i in await context.cookies()
                            if (name := i.get('name')) is not None and (value := i.get('value')) is not None
                        }
                    except KeyError:
                        self.cookies = None
                    return Response(response.status, await response.body())
        raise RequestError(Lang.error.RequestError.request.cloudflare)


class Request:
    """网络请求相关类"""

    def __init__(self, proxy: str | None) -> None:
        self.proxy = proxy
        self.anti_cloudflares: dict[str, AntiCloudflare] = {}
        self.client = create_session(proxy, config.tetris.request_timeout)
        driver.on_shutdown(self.client.close)
        self.ua = UserAgent()

    async def request(
        self,
        url: URL,
        extra_headers: dict[str, str] | None = None,
        *,
        is_json: bool = True,
        enable_anti_cloudflare: bool = False,
    ) -> Response:
        """请求api"""
        anti_cloudflare = self.anti_cloudflares.get(url.host or '')
        cookies = anti_cloudflare.cookies if anti_cloudflare is not None else None
        # 复制一份再改, 避免 extra_headers 累积到缓存的 Cloudflare headers 上
        headers = dict(anti_cloudflare.headers or {}) if anti_cloudflare is not None else {}
        if extra_headers:
            headers.update(extra_headers)
        headers.setdefault('User-Agent', self.ua.random)
        try:
            response = await self.client.get(str(url), cookies=cookies, headers=headers, allow_redirects=False)
        except exceptions.RequestException as error:
            if isinstance(error, exceptions.ProxyError) or not isinstance(
                error, (exceptions.ConnectionError, exceptions.Timeout, exceptions.ChunkedEncodingError)
            ):
                raise RequestError(Lang.error.RequestError.request.transport, detail=repr(error)) from error
            logger.opt(exception=True).debug('数据源连接失败、超时或远端断连')
            # Niquests 将收到响应头之后的读取超时包装为 ConnectionError。
            if isinstance(error, exceptions.ConnectionError) and isinstance(
                error.__context__, urllib3.exceptions.ReadTimeoutError
            ):
                error = exceptions.ReadTimeout(error)
            raise RequestError(Lang.error.RequestError.request.unavailable) from error

        if response.status_code is None or response.content is None:
            raise RequestError(Lang.error.RequestError.request.api)
        if is_json and response.status_code == HTTPStatus.OK:
            try:
                decoder.decode(response.content)
            except DecodeError:
                if not enable_anti_cloudflare or url.host is None:
                    raise
                if anti_cloudflare is None:
                    anti_cloudflare = AntiCloudflare(url.host)
                    self.anti_cloudflares[url.host] = anti_cloudflare
                return await anti_cloudflare(str(url), self.proxy)
        return Response(response.status_code, response.content)

    async def failover_request(
        self,
        urls: Sequence[URL],
        *,
        failover_code: Sequence[int],
        failover_exc: tuple[type[BaseException], ...],
        is_json: bool = True,
    ) -> Response:
        error_list: list[RequestError] = []
        for url in urls:
            logger.debug(f'尝试请求 {url}')
            try:
                response = await self.request(url, is_json=is_json)
                response.raise_for_status()
            except RequestError as error:
                if error.status_code not in failover_code and not isinstance(error.__cause__, failover_exc):
                    raise
                error_list.append(error)
            else:
                return response
        raise RequestError(Lang.error.RequestError.request.failover, errors=error_list)
