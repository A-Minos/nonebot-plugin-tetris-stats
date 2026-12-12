# ruff: noqa: PLC0415
from asyncio import Event
from datetime import UTC, datetime, timedelta
from http import HTTPStatus
from inspect import unwrap
from pathlib import Path
from unittest.mock import AsyncMock

import pytest
from aiohttp import web
from aiohttp.test_utils import TestServer
from niquests import AsyncSession, exceptions
from yarl import URL


def test_anti_cloudflare_starts_with_an_empty_cache_file(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    from nonebot_plugin_tetris_stats.utils import request as request_module

    monkeypatch.setattr(request_module, 'CACHE_PATH', tmp_path)

    anti_cloudflare = request_module.AntiCloudflare('example.com')

    assert anti_cloudflare.headers is None  # noqa: S101
    assert anti_cloudflare.cookies is None  # noqa: S101
    assert (tmp_path / 'example.com_cloudflare_cache.json').is_file()  # noqa: S101


@pytest.mark.asyncio
async def test_configured_proxy_and_extra_headers_do_not_change_cached_headers(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from nonebot_plugin_tetris_stats.utils import request as request_module

    monkeypatch.setattr(request_module, 'CACHE_PATH', tmp_path)
    monkeypatch.setenv('http_proxy', 'http://127.0.0.1:1')
    sent_headers: dict[str, str] = {}

    async def respond(incoming: web.Request) -> web.Response:
        sent_headers.update(incoming.headers)
        return web.Response(body=b'{}')

    app = web.Application()
    app.router.add_get('/endpoint', respond)
    async with TestServer(app) as proxy:
        request = request_module.Request(proxy=str(proxy.make_url('/')))
        anti_cloudflare = request_module.AntiCloudflare('api.example.test')
        anti_cloudflare.headers = {'X-Cache': '1'}
        request.anti_cloudflares['api.example.test'] = anti_cloudflare
        async with request.client:
            response = await request.request(URL('http://api.example.test/endpoint'), {'X-Extra': '2'})

    assert sent_headers['X-Cache'] == '1'  # noqa: S101
    assert sent_headers['X-Extra'] == '2'  # noqa: S101
    assert sent_headers['User-Agent']  # noqa: S101
    assert anti_cloudflare.headers == {'X-Cache': '1'}  # noqa: S101
    assert response.content == b'{}'  # noqa: S101


def test_avatar_requests_do_not_share_the_api_rate_limit() -> None:
    from nonebot_plugin_tetris_stats.games.tetrio.api.cache import request as api_request
    from nonebot_plugin_tetris_stats.utils.host import resource_request

    assert getattr(api_request.request, '__wrapped__', None) is not None  # noqa: S101  # API 请求被 limit 包了一层
    assert resource_request is not api_request  # noqa: S101
    assert not hasattr(resource_request.request, '__wrapped__')  # noqa: S101


@pytest.mark.asyncio
@pytest.mark.parametrize(
    'original',
    [
        exceptions.ConnectionError(),
        exceptions.ConnectTimeout(),
        exceptions.ReadTimeout(),
        exceptions.ChunkedEncodingError(),
        exceptions.InvalidHeader(),
        exceptions.ProxyError(),
    ],
)
async def test_transport_errors_are_reported_by_kind(
    original: exceptions.RequestException, monkeypatch: pytest.MonkeyPatch
) -> None:
    from nonebot_plugin_tetris_stats.utils.exception import RequestError
    from nonebot_plugin_tetris_stats.utils.request import Request

    request = Request(proxy=None)
    monkeypatch.setattr(request.client, 'get', AsyncMock(side_effect=original))
    async with request.client:
        with pytest.raises(RequestError) as error:
            await request.request(URL('https://example.com'))

    assert error.value.__cause__ is original  # noqa: S101
    if isinstance(original, exceptions.InvalidHeader | exceptions.ProxyError):
        assert error.value.render('en-US') == f'Request error\n{original!r}'  # noqa: S101
    else:
        assert error.value.render('zh-CN') == '暂时连不上数据源，请稍后重试。'  # noqa: RUF001, S101
        assert error.value.render('en-US') == 'Could not reach the data source. Please try again later.'  # noqa: S101


@pytest.mark.asyncio
@pytest.mark.parametrize('failure', ['status', 'headers-timeout', 'body-timeout'])
async def test_failover_uses_backup_on_502_or_timeout(failure: str) -> None:
    from nonebot_plugin_tetris_stats.utils.request import Request

    unblock = Event()
    calls: list[str] = []

    async def primary(incoming: web.Request) -> web.StreamResponse:
        calls.append(incoming.path)
        if failure == 'status':
            return web.Response(status=502, text='Bad Gateway')
        if failure == 'body-timeout':
            response = web.StreamResponse(headers={'Content-Length': '2'})
            await response.prepare(incoming)
            await response.write(b'{')
            await unblock.wait()
            return response
        await unblock.wait()
        return web.Response(body=b'{}')

    async def secondary(incoming: web.Request) -> web.Response:
        calls.append(incoming.path)
        return web.Response(body=b'{}')

    app = web.Application()
    app.router.add_get('/primary', primary)
    app.router.add_get('/backup', secondary)
    request = Request(proxy=None)
    request.client.trust_env = False
    request.client.timeout = 0.3
    async with TestServer(app) as server, request.client:
        try:
            result = await request.failover_request(
                [server.make_url('/primary'), server.make_url('/backup')],
                failover_code=[502],
                failover_exc=(exceptions.Timeout,),
            )
        finally:
            unblock.set()

    assert result.content == b'{}'  # noqa: S101
    assert calls == ['/primary', '/backup']  # noqa: S101


@pytest.mark.asyncio
async def test_failover_honors_disabled_exception_policy(monkeypatch: pytest.MonkeyPatch) -> None:
    from nonebot_plugin_tetris_stats.utils.exception import RequestError
    from nonebot_plugin_tetris_stats.utils.request import Request

    request = Request(proxy=None)
    timeout = exceptions.ConnectTimeout()
    get = AsyncMock(side_effect=timeout)
    monkeypatch.setattr(request.client, 'get', get)
    async with request.client:
        with pytest.raises(RequestError) as error:
            await request.failover_request(
                [URL('https://primary.example'), URL('https://backup.example')], failover_code=[502], failover_exc=()
            )
    assert error.value.__cause__ is timeout  # noqa: S101
    get.assert_awaited_once()


@pytest.mark.asyncio
async def test_tetrio_cache_returns_http_errors_and_only_caches_success(monkeypatch: pytest.MonkeyPatch) -> None:
    from nonebot_plugin_tetris_stats.games.tetrio.api import cache
    from nonebot_plugin_tetris_stats.utils.exception import RequestError

    calls: list[str] = []
    now = datetime.now(UTC)

    async def respond(incoming: web.Request) -> web.Response:
        calls.append(incoming.path)
        if len(calls) == 1:
            return web.Response(status=302, headers={'Location': '/redirect'}, text='Redirect')
        return web.json_response(
            {
                'success': True,
                'cache': {
                    'status': 'hit',
                    'cached_at': now.isoformat(),
                    'cached_until': (now + timedelta(minutes=1)).isoformat(),
                },
                'data': {},
            }
        )

    app = web.Application()
    app.router.add_get('/api', respond)
    monkeypatch.setattr(cache.request, 'request', unwrap(cache.request.request))
    async with TestServer(app) as server, AsyncSession() as client:
        client.trust_env = False
        monkeypatch.setattr(cache.request, 'client', client)
        url = server.make_url('/api')
        error = await cache.Cache.get(url)
        assert error.status_code == HTTPStatus.FOUND  # noqa: S101
        assert error.content == b'Redirect'  # noqa: S101
        with pytest.raises(RequestError) as exc:
            error.raise_for_status()
        assert exc.value.status_code == HTTPStatus.FOUND  # noqa: S101
        result = await cache.Cache.get(url)
        assert result.status_code == HTTPStatus.OK  # noqa: S101
        assert await cache.Cache.get(url) == result  # noqa: S101
        await cache.Cache.cache.delete(url)
    assert calls == ['/api', '/api']  # noqa: S101
