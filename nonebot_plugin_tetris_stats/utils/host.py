from collections import Counter
from collections.abc import Iterator
from contextlib import contextmanager
from functools import cache
from hashlib import sha256
from ipaddress import IPv4Address, IPv6Address
from pathlib import Path as FilePath
from typing import TYPE_CHECKING, Annotated, Literal

from aiofiles import open as aopen
from fastapi import BackgroundTasks, FastAPI, Path, status
from fastapi.responses import FileResponse, HTMLResponse, Response
from fastapi.staticfiles import StaticFiles
from nonebot import get_app, get_driver
from nonebot.log import logger
from yarl import URL

from ..config.config import CACHE_PATH, config
from .image import img_to_png
from .request import Request
from .templates import TEMPLATES_DIR

if TYPE_CHECKING:
    from pydantic import IPvAnyAddress

app = get_app()

if not isinstance(app, FastAPI):
    msg = '本插件需要 FastAPI 驱动器才能运行'
    raise RuntimeError(msg)  # noqa: TRY004

driver = get_driver()

global_config = driver.config

BASE_URL = URL('https://tetr.io/user-content/')

# 头像和横幅是静态资源, 不占用 ch.tetr.io 的 1 req/s 限速
resource_request = Request(config.tetris.proxy.tetrio or config.tetris.proxy.main)

NOT_FOUND = HTMLResponse('404 Not Found', status_code=status.HTTP_404_NOT_FOUND)


_content: dict[str, Response] = {}
_references: Counter[str] = Counter()


@contextmanager
def host_content(content: str, extension: Literal['html', 'json']) -> Iterator[str]:
    body = content.encode()
    digest = sha256(body).hexdigest()
    name = f'{digest}.{extension}'
    if name not in _content:
        media_type = 'application/json' if extension == 'json' else 'text/html'
        _content[name] = Response(body, media_type=media_type)
    _references[name] += 1
    try:
        yield digest
    finally:
        # 最后一张截图完成后释放内容。开发模式保留内容供浏览器预览。
        _references[name] -= 1
        if not _references[name]:
            del _references[name]
            if not config.tetris.dev.enabled:
                del _content[name]


@driver.on_startup
def _():
    app.mount(
        '/host/_nuxt',
        StaticFiles(directory=TEMPLATES_DIR / '_nuxt'),
        name='assets',
    )
    logger.success('assets mounted')


@app.get('/host/render.html')
def render_shell() -> Response:
    path = TEMPLATES_DIR / 'render.html'
    return FileResponse(path) if path.is_file() else NOT_FOUND


@app.get('/host/data/{digest}.json')
def render_data(digest: str) -> Response:
    return _content.get(f'{digest}.json', NOT_FOUND)


@app.get('/host/{page_hash}.html', status_code=status.HTTP_200_OK)
def render_html(page_hash: str) -> Response:
    return _content.get(f'{page_hash}.html', NOT_FOUND)


@app.get('/host/resource/tetrio/{resource_type}/{user_id}', status_code=status.HTTP_200_OK)
async def _(
    resource_type: Literal['avatars', 'banners'],
    user_id: Annotated[str, Path(regex=r'^[a-f0-9]{24}$')],
    revision: int,
    background_tasks: BackgroundTasks,
) -> Response:
    if not (path := CACHE_PATH / 'tetrio' / resource_type / f'{user_id}_{revision}.png').exists():
        response = await resource_request.request(
            BASE_URL / resource_type / f'{user_id}.jpg' % {'rv': revision},
            is_json=False,
        )
        response.raise_for_status()
        image = img_to_png(response.content)
        background_tasks.add_task(write_cache, path=path, data=image)
        return Response(content=image, media_type='image/png')
    return FileResponse(path)


async def write_cache(path: FilePath, data: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    async with aopen(path, 'wb') as file:
        await file.write(data)


@cache
def get_self_netloc() -> str:
    host: IPv4Address | IPv6Address | IPvAnyAddress = global_config.host
    if isinstance(host, IPv4Address):
        if host == IPv4Address('0.0.0.0'):  # noqa: S104
            host = IPv4Address('127.0.0.1')
        netloc = f'{host}:{global_config.port}'
    else:
        if host == IPv6Address('::'):
            host = IPv6Address('::1')
        netloc = f'[{host}]:{global_config.port}'
    return netloc
