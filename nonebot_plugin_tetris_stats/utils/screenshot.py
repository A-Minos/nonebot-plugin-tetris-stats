from asyncio import Condition, timeout, to_thread
from base64 import b64decode
from contextlib import suppress

from playwright.async_api import BrowserContext, Page
from playwright.async_api import TimeoutError as PlaywrightTimeoutError

from ..config.config import config
from ..i18n import Lang
from .browser import BrowserManager
from .image import compress_screenshot
from .retry import retry
from .time_it import time_it


class PagePool:
    """固定的渲染页池: 每个页面同时只渲染一张图。"""

    def __init__(self, size: int) -> None:
        self._size = size
        self._pages: list[Page] = []
        self._idle: list[Page] = []
        self._condition = Condition()

    async def acquire(self, context: BrowserContext) -> Page:
        async with self._condition:
            while True:
                while self._idle:
                    page = self._idle.pop()
                    if page.is_closed():
                        self._pages.remove(page)
                        continue
                    return page
                if len(self._pages) < self._size:
                    page = await context.new_page()
                    self._pages.append(page)
                    return page
                await self._condition.wait()

    async def release(self, page: Page) -> None:
        async with self._condition:
            if page.is_closed():
                if page in self._pages:
                    self._pages.remove(page)
            else:
                self._idle.append(page)
            self._condition.notify_all()

    async def discard(self, page: Page) -> None:
        with suppress(Exception):
            await page.close()
        await self.release(page)


pool = PagePool(config.tetris.screenshot_pool_size)


async def _load_content(page: Page, url: str, ready_selector: str) -> None:
    # 从默认视口开始, 和新建 page 时的初始状态一致
    await page.set_viewport_size({'width': 1280, 'height': 720})
    if page.url != url:
        await page.goto(url)
    # 按帧检查就绪标记。元素等待的退避轮询会额外等几十毫秒。
    await page.wait_for_function(
        'selector => document.querySelector(selector)?.checkVisibility()',
        arg=ready_selector,
    )
    # 字体和图片没就绪时字形和度量都不是最终状态
    for expression in (
        "document.fonts.status === 'loaded'",
        '() => [...document.images].every((image) => image.complete)',
    ):
        with suppress(PlaywrightTimeoutError):
            await page.wait_for_function(expression, timeout=3000)
    await page.set_viewport_size(
        await page.evaluate(
            """
            () => {
                const element = document.querySelector('#content');
                return {width: element.offsetWidth, height: element.offsetHeight};
            }
            """
        )
    )
    # 改视口会重新布局, 等两帧绘制落地再截; 用带超时的 wait_for_function, evaluate 没有超时
    with suppress(PlaywrightTimeoutError):
        await page.wait_for_function(
            '() => new Promise((resolve) => requestAnimationFrame(() => requestAnimationFrame(resolve)))',
            timeout=3000,
        )


async def _capture_png(page: Page) -> bytes:
    content = page.locator('#content')
    clip = await content.evaluate(
        """element => {
            if (document.getAnimations().some(a => a.playState === 'running' || a.pending)) return null;
            const r = element.getBoundingClientRect();
            const x = Math.floor(r.left + scrollX), y = Math.floor(r.top + scrollY);
            return { x, y, width: Math.ceil(r.right + scrollX) - x, height: Math.ceil(r.bottom + scrollY) - y,
                     scale: devicePixelRatio };
        }"""
    )
    if clip is None:
        return await content.screenshot(animations='disabled', timeout=5000, type='png')
    # 独立 CDP 会话需要显式指定倍率才能截取设备像素。
    session = await page.context.new_cdp_session(page)
    try:
        async with timeout(5):
            result = await session.send(
                'Page.captureScreenshot',
                {'format': 'png', 'optimizeForSpeed': True, 'clip': clip, 'captureBeyondViewport': True},
            )
    finally:
        await session.detach()
    return b64decode(result['data'])


@retry(exception_type=(PlaywrightTimeoutError, TimeoutError), reply=Lang.retry.screenshot)
@time_it
async def screenshot(url: str, ready_selector: str = '#content') -> bytes:
    context = await BrowserManager.get_screenshot_context()
    page = await pool.acquire(context)
    try:
        await _load_content(page, url, ready_selector)
        image = await _capture_png(page)
    except BaseException:
        await pool.discard(page)
        raise
    await pool.release(page)
    if config.tetris.screenshot_format == 'webp':
        return await to_thread(compress_screenshot, image)
    return image
