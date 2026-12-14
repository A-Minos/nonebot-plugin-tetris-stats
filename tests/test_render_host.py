# ruff: noqa: S101, PLC0415

import os
from hashlib import sha256
from http import HTTPStatus
from io import BytesIO
from pathlib import Path
from unittest.mock import AsyncMock
from urllib.parse import quote

import pytest
from jinja2 import DictLoader
from PIL import Image


def test_render_data_lives_until_both_screenshots_finish(monkeypatch: pytest.MonkeyPatch) -> None:
    from nonebot_plugin_tetris_stats.config.config import config
    from nonebot_plugin_tetris_stats.utils.host import host_content, render_data, render_html

    monkeypatch.setattr(config.tetris.dev, 'enabled', False)
    payload = '{"name":"玩家<一>"}'
    with host_content(payload, 'json') as digest:
        with host_content(payload, 'json') as other:
            assert other == digest
        response = render_data(digest)
        assert response.media_type == 'application/json'
        assert response.body == payload.encode()
        assert render_html(digest).status_code == HTTPStatus.NOT_FOUND
    assert render_data(digest).status_code == HTTPStatus.NOT_FOUND


async def test_template_switch_uses_current_data(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    from nonebot_plugin_tetris_stats.utils import render
    from nonebot_plugin_tetris_stats.utils.render.schemas.base import People
    from nonebot_plugin_tetris_stats.utils.render.schemas.bind import Bind

    person = People(name='test', avatar='avatar')
    data = Bind(platform='TOP', type='success', user=person, bot=person, prompt='ok', lang='zh-CN')
    capture = AsyncMock(return_value=b'image')
    monkeypatch.setattr(render, 'TEMPLATES_DIR', tmp_path)
    monkeypatch.setattr(render.env, 'loader', DictLoader({'index.html': '<html>{{ data }}</html>'}))
    monkeypatch.setattr(render, 'screenshot', capture)
    url = f'http://{render.get_self_netloc()}/host'
    html = f'<html>{data.model_dump_json(by_alias=True)}</html>'
    await render.render_image(data)
    capture.assert_awaited_once_with(f'{url}/{sha256(html.encode()).hexdigest()}.html#/{data.path}')

    shell = tmp_path / 'render.html'
    shell.touch()
    for name in ('first', 'second'):
        data.user.name = name
        digest = sha256(data.model_dump_json(by_alias=True).encode()).hexdigest()
        fragment = f'#/{data.path}?data={digest}'
        await render.render_image(data)
        capture.assert_awaited_with(
            f'{url}/render.html?v={shell.stat().st_mtime_ns}{fragment}', f'html[data-rendered="{fragment}"] #content'
        )


@pytest.mark.parametrize(('height', 'expected_format'), [(16_383, 'WEBP'), (16_384, 'PNG')])
def test_long_screenshot_keeps_its_resolution(height: int, expected_format: str) -> None:
    from nonebot_plugin_tetris_stats.utils.image import compress_screenshot
    from nonebot_plugin_tetris_stats.utils.render import screenshot_message

    buf = BytesIO()
    Image.new('RGB', (4, height)).save(buf, 'PNG')
    data = compress_screenshot(buf.getvalue())
    with Image.open(BytesIO(data)) as result:
        assert result.size == (4, height)
        assert result.format == expected_format
    assert screenshot_message(data)[0].mimetype == f'image/{expected_format.lower()}'


@pytest.mark.skipif(os.getenv('TETRIS_TEST_CHROMIUM') != '1', reason='requires Playwright Chromium')
async def test_screenshot_preserves_element_crop_and_device_scale(monkeypatch: pytest.MonkeyPatch) -> None:
    from nonebot_plugin_tetris_stats.config.config import config
    from nonebot_plugin_tetris_stats.utils.browser import BrowserManager
    from nonebot_plugin_tetris_stats.utils.screenshot import screenshot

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
            assert original.size == (128, 66)
            for fmt in ('png', 'webp'):
                monkeypatch.setattr(config.tetris, 'screenshot_format', fmt)
                with Image.open(BytesIO(await screenshot(url))) as actual:
                    assert actual.format == fmt.upper()
                    assert actual.size == original.size
                    if fmt == 'png':
                        assert actual.convert('RGB').tobytes() == original.convert('RGB').tobytes()
    finally:
        await BrowserManager.close_browser()
