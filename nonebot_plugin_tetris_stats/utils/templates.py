from hashlib import sha256
from http import HTTPStatus
from pathlib import Path
from shutil import rmtree
from time import time_ns
from zipfile import ZipFile

from aiofiles import open as aopen
from nonebot import get_driver
from nonebot.adapters import Bot, Event
from nonebot.log import logger
from nonebot.permission import SUPERUSER
from nonebot_plugin_alconna import Alconna, Args, CommandResult, Option, on_alconna
from nonebot_plugin_wait_a_minute import graceful
from rich.progress import Progress

from ..config.config import CACHE_PATH, DATA_PATH, config
from ..i18n import Lang
from .exception import PermissionDeniedError, TemplateUpdateError
from .request import create_session
from .shutdown import accepting_commands, send_output

driver = get_driver()

TEMPLATES_DIR = config.tetris.dev.template_path or DATA_PATH / 'templates'
RELEASES_URL = 'https://github.com/A-Minos/tetris-stats-templates-new/releases'


alc = on_alconna(
    Alconna('更新模板', Option('--revision', Args['revision', str], alias={'-R'})),
    rule=accepting_commands,
    skip_for_unmatch=False,
    auto_send_output=False,
    handlers=[send_output],
)


async def download_templates(tag: str) -> Path:
    logger.info(f'开始下载模板 {tag}')
    url = f'{RELEASES_URL}/latest/download/dist.zip' if tag == 'latest' else f'{RELEASES_URL}/download/{tag}/dist.zip'
    async with (
        create_session(config.tetris.proxy.github or config.tetris.proxy.main, timeout=5.0) as client,
        await client.get(url, stream=True) as response,
    ):
        if response.status_code == HTTPStatus.NOT_FOUND:
            if tag == 'latest':
                raise TemplateUpdateError(Lang.template_ui.update_failed)
            raise TemplateUpdateError(Lang.template_ui.invalid_tag, revision=tag)
        response.raise_for_status()
        path = CACHE_PATH / f'dist_{time_ns()}.zip'
        with Progress() as progress:
            total = int(response.headers.get('content-length', 0)) or None
            task_id = progress.add_task('[red]Downloading...', total=total)
            async with aopen(path, 'wb') as file:
                async for chunk in await response.iter_content(64 * 1024):
                    await file.write(chunk)
                    progress.update(task_id, advance=len(chunk))
    logger.success('模板下载完成')
    return path


def unzip_templates(zip_path: Path) -> Path:
    logger.info('开始解压模板')
    temp_path = TEMPLATES_DIR.parent / f'temp_{time_ns()}'
    with ZipFile(zip_path) as zip_file:
        zip_file.extractall(temp_path)
    zip_path.unlink()
    logger.success('模板解压完成')
    return temp_path


async def check_hash(hash_file_path: Path) -> bool:
    logger.info('开始校验模板哈希值')
    async with aopen(hash_file_path, encoding='utf-8') as f:
        hash_content = await f.read()
    for i in hash_content.splitlines():
        file_sha256, file_relative_path = i.split(maxsplit=1)
        file_path = hash_file_path.parent / file_relative_path
        hasher = sha256()
        if not file_path.is_file():
            logger.error(f'{file_path.name} 不存在或不是文件')
            return False
        async with aopen(file_path, 'rb') as file:
            while True:
                chunk = await file.read(65535)
                if not chunk:
                    break
                hasher.update(chunk)
        if hasher.hexdigest() != file_sha256:
            logger.error(f'{file_path.name} hash 不匹配')
            return False
        logger.debug(f'{file_path.name} hash 匹配成功')
    logger.success('模板哈希值校验成功')
    return True


async def init_templates(tag: str) -> bool:
    logger.info(f'开始初始化模板 {tag}')
    temp_path = unzip_templates(await download_templates(tag))
    if not await check_hash(temp_path / 'hash.sha256'):
        rmtree(temp_path)
        return False
    if TEMPLATES_DIR.exists():
        logger.info('清除旧模板文件')
        rmtree(TEMPLATES_DIR)
    temp_path.rename(TEMPLATES_DIR)
    logger.info('模板初始化完成')
    return True


@alc.handle()
@graceful(block=True)
async def _(bot: Bot, event: Event, result: CommandResult, revision: str | None = None):
    if not result.matched:
        return
    if not await SUPERUSER(bot, event):
        raise PermissionDeniedError
    logger.info('开始更新模板')
    if await init_templates(revision or 'latest'):
        await alc.finish(Lang.template_ui.update_success())
    raise TemplateUpdateError(Lang.template_ui.update_failed)


if config.tetris.dev.enable_template_check:
    # !https://github.com/python/mypy/issues/19516
    # 只能放def后面了(

    @driver.on_startup
    async def _():
        if (path := (TEMPLATES_DIR / 'hash.sha256')).is_file() and await check_hash(path):
            logger.success('模板验证成功')
            return
        if not await init_templates('latest'):
            msg = '模板初始化失败'
            raise RuntimeError(msg)
