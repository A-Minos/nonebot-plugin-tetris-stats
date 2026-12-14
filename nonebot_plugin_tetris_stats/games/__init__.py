from collections.abc import Callable

from nonebot.adapters import Bot
from nonebot.matcher import Matcher
from nonebot.message import run_postprocessor
from nonebot.typing import T_Handler
from nonebot.utils import flatten_exception_group
from nonebot_plugin_alconna import AlcMatches, Alconna, At, CommandMeta, on_alconna
from nonebot_plugin_wait_a_minute import graceful

from .. import ns
from ..i18n import Lang
from ..permission import command_permission
from ..utils.exception import NeedCatchError
from ..utils.help import HelpImageExtension, StructuredHelpFormatter
from ..utils.shutdown import AsyncHandler, accepting_commands, send_output

command: Alconna = Alconna(
    ['tetris-stats', 'tstats'],
    namespace=ns,
    meta=CommandMeta(
        description=Lang.command.root.description.cast(),
        usage=Lang.command.root.usage.cast(),
        fuzzy_match=True,
    ),
    formatter_type=StructuredHelpFormatter,
)
# Alconna.__init__ 会对 meta.example 调用 str.replace 替换 `$` 前缀, LangItem 只能在构造后赋值。
command.meta.example = Lang.command.root.examples.cast()

alc = on_alconna(
    command=command,
    rule=accepting_commands,
    skip_for_unmatch=False,
    auto_send_output=False,
    handlers=[send_output],
    use_origin=True,
    extensions=[HelpImageExtension()],
)


def assign(path: str, *, default_available: bool = True) -> Callable[[AsyncHandler], T_Handler]:
    game, command_name = path.split('.', maxsplit=1)
    register = alc.assign(
        path, parameterless=command_permission(game, command_name, default_available=default_available)
    )

    def decorator(handler: AsyncHandler) -> T_Handler:
        return register(graceful(block=True)(handler))

    return decorator


def add_block_handlers(handler: Callable[[AsyncHandler], T_Handler]) -> None:
    @handler
    async def _(bot: Bot, matcher: Matcher, target: At):
        if isinstance(target, At) and target.target == bot.self_id:
            await matcher.finish(Lang.interaction.wrong.query_bot())


from . import tetrio, top, tos  # noqa: F401, E402


@alc.handle()
@graceful(block=True)
async def _(matcher: Matcher, matches: AlcMatches):
    if (matches.head_matched and matches.options != {}) or matches.main_args == {}:
        await matcher.finish(
            (f'{matches.error_info!r}\n' if matches.error_info is not None else '')
            + Lang.help.usage(command=matches.header_result)
        )


@run_postprocessor
async def _(matcher: Matcher, exception: Exception | None) -> None:
    if exception is None:
        return
    for error in flatten_exception_group(exception) if isinstance(exception, ExceptionGroup) else (exception,):
        if isinstance(error, NeedCatchError):
            await matcher.send(error.render())
