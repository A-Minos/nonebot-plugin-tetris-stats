# ruff: noqa: PLC0415, S101

import httpx
import pytest
from yarl import URL

_NOT_FOUND = '{"success":false,"error":{"msg":"No such user!"}}'


@pytest.mark.parametrize(
    ('path', 'status', 'body', 'localized'),
    [
        ('users/example', 404, _NOT_FOUND, True),
        ('users/example/summaries/league', 404, _NOT_FOUND, True),
        ('users/example/records/40l/top', 404, _NOT_FOUND, True),
        ('users/example', 404, '{"success":false,"error":{"msg":"No such route!"}}', False),
        ('users/example', 404, '<html>No such user!</html>', False),
        ('users/example', 503, _NOT_FOUND, False),
        ('users/example/unknown', 404, _NOT_FOUND, False),
        ('users', 404, _NOT_FOUND, False),
        ('labs/leagueflow/example', 404, _NOT_FOUND, False),
        ('users/example', 404, '{"success":true,"error":{"msg":"No such user!"}}', False),
    ],
)
async def test_only_explicit_player_not_found_404_is_localized(
    monkeypatch: pytest.MonkeyPatch, path: str, status: int, body: str, *, localized: bool
) -> None:
    from nonebot_plugin_tetris_stats.games.tetrio.api import cache
    from nonebot_plugin_tetris_stats.utils.exception import RequestError
    from nonebot_plugin_tetris_stats.utils.request import Request

    url = URL(f'https://ch.tetr.io/api/{path}')

    def respond(incoming: httpx.Request) -> httpx.Response:
        assert str(incoming.url) == str(url)
        return httpx.Response(status, text=body)

    request = Request(proxy=None)
    await request.client.aclose()
    async with httpx.AsyncClient(transport=httpx.MockTransport(respond)) as client:
        request.client = client
        monkeypatch.setattr(cache, 'request', request)
        with pytest.raises(RequestError) as exc:
            await cache.Cache.get(url)

    assert exc.value.status_code == status
    if localized:
        assert exc.value.render('zh-CN') == '未找到该 TETR.IO 玩家，请检查用户名。'  # noqa: RUF001
        assert exc.value.render('en-US') == 'TETR.IO player not found. Check the username and try again.'
        assert isinstance(exc.value.__cause__, RequestError)
        assert exc.value.__cause__.response_body == body
    else:
        assert exc.value.response_body == body
        assert body in exc.value.render('en-US')
