import os
from io import BytesIO
from urllib.parse import quote

import httpx
import nonebot
import pytest
from PIL import Image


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


@pytest.mark.parametrize(('height', 'expected_format'), [(16_383, 'WEBP'), (16_384, 'PNG')])
def test_long_screenshot_keeps_its_resolution(height: int, expected_format: str) -> None:
    from nonebot_plugin_tetris_stats.utils.image import compress_screenshot  # noqa: PLC0415
    from nonebot_plugin_tetris_stats.utils.render import screenshot_message  # noqa: PLC0415

    buf = BytesIO()
    Image.new('RGB', (4, height)).save(buf, 'PNG')
    data = compress_screenshot(buf.getvalue())
    with Image.open(BytesIO(data)) as result:
        assert result.size == (4, height)  # noqa: S101
        assert result.format == expected_format  # noqa: S101
    assert screenshot_message(data)[0].mimetype == f'image/{expected_format.lower()}'  # noqa: S101


@pytest.mark.skipif(os.getenv('TETRIS_TEST_CHROMIUM') != '1', reason='requires Playwright Chromium')
async def test_screenshot_preserves_element_crop_and_device_scale(monkeypatch: pytest.MonkeyPatch) -> None:
    from nonebot_plugin_tetris_stats.config.config import config  # noqa: PLC0415
    from nonebot_plugin_tetris_stats.utils.browser import BrowserManager  # noqa: PLC0415
    from nonebot_plugin_tetris_stats.utils.screenshot import screenshot  # noqa: PLC0415

    monkeypatch.setattr(config.tetris.dev, 'enabled', False)
    monkeypatch.setattr(config.tetris, 'screenshot_quality', 2)
    url = 'data:text/html,' + quote(
        '<style>body{margin:0;background:black}#content{margin:23px 11px;width:64px;height:32.25px;'
        'background:linear-gradient(45deg,red,blue)}</style><div id="content"></div>',
    )
    try:
        context = await BrowserManager.get_screenshot_context()
        async with await context.new_page() as reference:
            await reference.goto(url)
            await reference.set_viewport_size({'width': 64, 'height': 32})
            expected = await reference.locator('#content').screenshot(animations='disabled')
        with Image.open(BytesIO(expected)) as original:
            assert original.size == (128, 66)  # noqa: S101
            for fmt in ('png', 'webp'):
                monkeypatch.setattr(config.tetris, 'screenshot_format', fmt)
                with Image.open(BytesIO(await screenshot(url))) as actual:
                    assert actual.format == fmt.upper()  # noqa: S101
                    assert actual.size == original.size  # noqa: S101
                    if fmt == 'png':
                        assert actual.convert('RGB').tobytes() == original.convert('RGB').tobytes()  # noqa: S101
    finally:
        await BrowserManager.close_browser()
