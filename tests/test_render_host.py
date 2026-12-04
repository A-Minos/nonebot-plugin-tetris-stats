import httpx
import nonebot
import pytest


@pytest.mark.asyncio
async def test_render_data_lives_until_both_screenshots_finish(monkeypatch: pytest.MonkeyPatch) -> None:
    from nonebot_plugin_tetris_stats.config.config import config  # noqa: PLC0415
    from nonebot_plugin_tetris_stats.utils.host import host_content  # noqa: PLC0415

    monkeypatch.setattr(config.tetris.dev, 'enabled', False)
    payload = '{"name":"玩家<一>"}'
    transport = httpx.ASGITransport(app=nonebot.get_app())
    async with httpx.AsyncClient(transport=transport, base_url='http://test') as client:
        with host_content(payload, 'json') as digest:
            url = f'/host/data/{digest}.json'
            with host_content(payload, 'json') as other:
                assert other == digest  # noqa: S101
            response = await client.get(url)
            assert response.headers['content-type'] == 'application/json'  # noqa: S101
            assert response.json() == {'name': '玩家<一>'}  # noqa: S101
            assert (await client.get(f'/host/{digest}.html')).status_code == httpx.codes.NOT_FOUND  # noqa: S101
        assert (await client.get(url)).status_code == httpx.codes.NOT_FOUND  # noqa: S101
