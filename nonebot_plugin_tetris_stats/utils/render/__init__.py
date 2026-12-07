from collections.abc import Awaitable, Callable

from jinja2 import Environment, FileSystemLoader
from nonebot.compat import PYDANTIC_V2
from nonebot_plugin_alconna import Image, UniMessage

from ..host import get_self_netloc, host_content
from ..screenshot import screenshot
from ..templates import TEMPLATES_DIR
from .schemas.base import Base

env = Environment(
    loader=FileSystemLoader(TEMPLATES_DIR),
    autoescape=False,  # noqa: S701
    trim_blocks=True,
    lstrip_blocks=True,
    enable_async=True,
)

PreRenderHook = Callable[[Base], Awaitable[None]]
pre_render_hooks: list[PreRenderHook] = []


def pre_render(hook: PreRenderHook) -> PreRenderHook:
    """注册渲染前钩子, 可以原地修改即将渲染的数据"""
    pre_render_hooks.append(hook)
    return hook


async def _serialize(data: Base) -> str:
    for hook in pre_render_hooks:
        await hook(data)
    if PYDANTIC_V2:
        return data.model_dump_json(by_alias=True)
    return data.json(by_alias=True)


async def render(data: Base) -> str:
    payload = await _serialize(data)
    return await env.get_template('index.html').render_async(data=payload)


async def render_image(data: Base) -> bytes:
    base_url = f'http://{get_self_netloc()}/host'
    try:
        revision = (TEMPLATES_DIR / 'render.html').stat().st_mtime_ns
    except FileNotFoundError:
        with host_content(await render(data), 'html') as digest:
            return await screenshot(f'{base_url}/{digest}.html#/{data.path}')

    with host_content(await _serialize(data), 'json') as digest:
        fragment = f'#/{data.path}?data={digest}'
        return await screenshot(
            f'{base_url}/render.html?v={revision}{fragment}',
            f'html[data-rendered="{fragment}"] #content',
        )


def screenshot_message(raw: bytes) -> UniMessage[Image]:
    image_format = 'png' if raw.startswith(b'\x89PNG\r\n\x1a\n') else 'webp'
    return UniMessage.image(raw=raw, mimetype=f'image/{image_format}', name=f'tetris-stats.{image_format}')


__all__ = ['pre_render', 'render', 'render_image', 'screenshot_message']
