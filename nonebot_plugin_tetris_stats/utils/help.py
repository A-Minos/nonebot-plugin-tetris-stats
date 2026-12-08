from collections.abc import Iterable
from contextvars import ContextVar
from itertools import takewhile
from re import IGNORECASE
from re import compile as re_compile
from typing import Self

from arclet.alconna import Alconna, Subcommand, TextFormatter, command_manager
from arclet.alconna.typing import InnerShortcutArgs
from nonebot.adapters import Bot, Event
from nonebot.compat import PYDANTIC_V2, type_validate_json
from nonebot_plugin_alconna import Extension, UniMessage
from nonebot_plugin_alconna.extension import OutputType
from nonebot_plugin_alconna.uniseg import At, Text
from tarina import split_once
from typing_extensions import override

from ..i18n import Lang
from .lang import get_lang
from .render import render_image
from .render.schemas.help import HelpCommand, HelpData, HelpShortcut


def resolve_target(root: Alconna, args: Iterable[str]) -> tuple[Subcommand, list[str], list[str]]:
    node: Subcommand = root
    path = [root.name]
    remaining: list[str] = []
    for arg in args:
        sub = next(
            (option for option in node.options if isinstance(option, Subcommand) and arg in option.aliases), None
        )
        if sub is not None:
            node = sub
            path.append(sub.name)
            remaining.clear()
        else:
            remaining.append(arg)
    return node, path, remaining


class StructuredHelpFormatter(TextFormatter):
    root: Alconna

    @override
    def add(self, base: Alconna) -> Self:
        self.root = base
        return super().add(base)

    @override
    def format_node(self, parts: list | None = None) -> str:
        _, breadcrumb, _ = resolve_target(self.root, map(str, parts or []))
        command = HelpCommand.from_node(self.root)
        for humanized, short in command_manager.get_shortcut(self.root).items():
            label = str(humanized)
            if '[hidden]' in label:
                continue
            expanded = str(short.command if isinstance(short, InnerShortcutArgs) else short.origin).split()
            fixed = takewhile(lambda token: '{' not in token, expanded[1:])
            node, target, bindings = resolve_target(self.root, fixed)
            if isinstance(short, InnerShortcutArgs):
                bindings.extend(map(str, short.args))
            owner = command
            for name in target[1:]:
                owner = next(child for child in owner.subcommands if child.name == name)
            owner.shortcuts.append(HelpShortcut.from_binding(label, node, bindings))
        for name in breadcrumb[1:]:
            command = next(child for child in command.subcommands if child.name == name)
        meta = self.root.meta
        is_root = len(breadcrumb) == 1
        data = HelpData(
            lang=get_lang(),
            command=command,
            breadcrumb=breadcrumb,
            usage=str(meta.usage) if is_root and meta.usage is not None else None,
            examples=[] if not is_root else [line for line in str(meta.example or '').splitlines() if line.strip()],
        )
        return data.model_dump_json(by_alias=True) if PYDANTIC_V2 else data.json(by_alias=True)


_ALIAS_LIST_COMMAND = re_compile(
    r'^/?(?:io\s*alias|(?:tstats|tetris-stats)\s+(?:tetr\.io|tetrio|io)\s+alias)\s+(?:list|alist|lsit)(?:\s|$)',
    flags=IGNORECASE,
)
_ALIAS_ADD_COMMAND = re_compile(
    r'^/?(?:io\s*alias|(?:tstats|tetris-stats)\s+(?:tetr\.io|tetrio|io)\s+alias)\s+add\s+',
    flags=IGNORECASE,
)
_alias_usage = ContextVar[str | None]('_alias_usage', default=None)


class HelpImageExtension(Extension):
    @property
    @override
    def priority(self) -> int:
        return 10

    @property
    @override
    def id(self) -> str:
        return 'tetris-stats:help-image'

    @override
    async def receive_wrapper(self, bot: Bot, event: Event, command: Alconna, receive: UniMessage) -> UniMessage:
        _alias_usage.set(None)
        if _ALIAS_LIST_COMMAND.match(event.get_plaintext().lstrip()):
            _alias_usage.set('list')
        elif (
            len(receive) > 1
            and isinstance(receive[0], Text)
            and isinstance(receive[1], At)
            and receive[1].flag == 'user'
            and all(isinstance(segment, Text) and not segment.text.strip() for segment in receive[2:])
            and (match := _ALIAS_ADD_COMMAND.match(receive[0].text.lstrip()))
        ):
            alias, rest = split_once(receive[0].text.lstrip()[match.end() :], ' ')
            if alias and not rest:
                _alias_usage.set('add')
        return receive

    @override
    async def output_converter(self, output_type: OutputType, content: str) -> UniMessage:
        if output_type == 'error':
            match _alias_usage.get():
                case 'list':
                    return UniMessage.text(Lang.alias.list_usage())
                case 'add':
                    return UniMessage.text(Lang.alias.add_account_usage())
        if output_type != 'help':
            return UniMessage()

        return UniMessage.image(raw=await render_image(type_validate_json(HelpData, content)))
