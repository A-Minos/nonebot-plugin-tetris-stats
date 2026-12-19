import sys
from asyncio import Lock
from contextlib import AsyncExitStack
from os import environ
from platform import system
from re import sub
from typing import ClassVar

from nonebot import get_driver
from nonebot.log import logger
from playwright.__main__ import main
from playwright.async_api import Browser, BrowserContext, Playwright, async_playwright

from ..config.config import config

driver = get_driver()

global_config = driver.config


@driver.on_startup
async def _():
    await BrowserManager.init_playwright()


@driver.on_shutdown
async def _():
    await BrowserManager.close_browser()


class BrowserManager:
    """浏览器管理类"""

    _playwright: ClassVar[Playwright | None] = None
    _firefox: ClassVar[Browser | None] = None
    _screenshot_context: ClassVar[BrowserContext | None] = None
    _resources = AsyncExitStack()
    _launch_lock = Lock()

    @classmethod
    async def init_playwright(cls) -> None:
        if system() == 'Windows' and getattr(global_config, 'fastapi_reload', False):
            msg = '加载失败, Windows 必须设置 FASTAPI_RELOAD=false 才能正常运行 playwright'
            raise ImportError(msg)
        logger.info('开始 安装/更新 playwright 浏览器')
        environ['PLAYWRIGHT_DOWNLOAD_HOST'] = 'https://npmmirror.com/mirrors/playwright/'
        browsers = ['', 'install', 'chromium', 'firefox']
        if cls._call_playwright(browsers):
            logger.success('安装/更新 playwright 浏览器成功')
        else:
            logger.warning('playwright 浏览器 安装/更新 失败, 尝试使用原始仓库下载')
            del environ['PLAYWRIGHT_DOWNLOAD_HOST']
            if cls._call_playwright(browsers):
                logger.success('安装/更新 playwright 浏览器成功')
            else:
                logger.error('安装/更新 playwright 浏览器失败')
        try:
            await cls.get_screenshot_context()
        except BaseException as e:
            await cls.close_browser()
            msg = 'playwright 启动失败, 请检查上面的报错或运行 playwright install-deps chromium firefox'
            raise ImportError(msg) from e
        else:
            logger.success('playwright 启动成功')

    @classmethod
    def _call_playwright(cls, argv: list[str]) -> bool:
        """等价于调用 playwright 的命令行程序"""
        argv_backup = sys.argv.copy()
        sys.argv[0] = sub(r'(-script\.pyw|\.exe)?$', '', sys.argv[0])
        sys.argv = argv
        try:
            main()
        except SystemExit as e:
            return e.code == 0
        except BaseException:  # noqa: BLE001
            return False
        finally:
            sys.argv = argv_backup
        return True

    @classmethod
    async def _get_playwright(cls) -> Playwright:
        if cls._playwright is None:
            cls._playwright = await cls._resources.enter_async_context(async_playwright())
        return cls._playwright

    @classmethod
    async def get_browser(cls) -> Browser:
        """数据请求沿用独立的 Firefox 实例。"""
        async with cls._launch_lock:
            if cls._firefox is None:
                playwright = await cls._get_playwright()
                cls._firefox = await playwright.firefox.launch(
                    headless=not config.tetris.dev.enabled,
                    firefox_user_prefs={'network.http.max-persistent-connections-per-server': 64},
                )
                cls._resources.push_async_callback(cls._firefox.close)
            return cls._firefox

    @classmethod
    async def get_screenshot_context(cls) -> BrowserContext:
        async with cls._launch_lock:
            if cls._screenshot_context is None:
                playwright = await cls._get_playwright()
                browser = await playwright.chromium.launch(headless=not config.tetris.dev.enabled)
                cls._resources.push_async_callback(browser.close)
                context = await browser.new_context(device_scale_factor=config.tetris.screenshot_quality)
                cls._resources.push_async_callback(context.close)
                cls._screenshot_context = context
            return cls._screenshot_context

    @classmethod
    async def close_browser(cls) -> None:
        async with cls._launch_lock:
            cls._playwright = None
            cls._firefox = None
            cls._screenshot_context = None
            await cls._resources.aclose()
