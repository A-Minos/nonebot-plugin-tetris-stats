from functools import cache
from hashlib import sha256
from ipaddress import IPv4Address, IPv6Address
from pathlib import Path as FilePath
from typing import TYPE_CHECKING, Annotated, ClassVar, Literal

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


class HostPage:
    """把渲染用的 HTML 挂在进程里, 交给浏览器按 hash 取

    同一份数据可能被并发渲染多次, 用引用计数保证最后一个退出时才删
    """

    pages: ClassVar[dict[str, str]] = {}
    _refs: ClassVar[dict[str, int]] = {}

    def __init__(self, page: str) -> None:
        self.page_hash = sha256(page.encode()).hexdigest()
        self.pages[self.page_hash] = page
        self._refs[self.page_hash] = self._refs.get(self.page_hash, 0) + 1

    async def __aenter__(self) -> str:
        return self.page_hash

    if not config.tetris.dev.enabled:

        async def __aexit__(self, exc_type, exc, tb) -> None:  # noqa: ANN001
            remaining = self._refs.pop(self.page_hash, 1) - 1
            if remaining > 0:
                self._refs[self.page_hash] = remaining
                return
            self.pages.pop(self.page_hash, None)
    else:

        async def __aexit__(self, exc_type, exc, tb) -> None:  # noqa: ANN001
            pass


@driver.on_startup
def _():
    app.mount(
        '/host/_nuxt',
        StaticFiles(directory=TEMPLATES_DIR / '_nuxt'),
        name='assets',
    )
    logger.success('assets mounted')


@app.get('/host/{page_hash}.html', status_code=status.HTTP_200_OK)
def _(page_hash: str) -> HTMLResponse:
    if page_hash in HostPage.pages:
        return HTMLResponse(HostPage.pages[page_hash])
    return NOT_FOUND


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
