from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest
from nonebot.exception import FinishedException


@pytest.mark.asyncio
@pytest.mark.parametrize('discord_id', [None, '98765', '12345'])
async def test_tetrio_discord_verification_requires_sender_id(
    monkeypatch: pytest.MonkeyPatch, discord_id: str | None
) -> None:
    from nonebot_plugin_alconna import UniMessage  # noqa: PLC0415
    from nonebot_plugin_user.models import User  # noqa: PLC0415

    from nonebot_plugin_tetris_stats.db.models import Bind  # noqa: PLC0415
    from nonebot_plugin_tetris_stats.games import alc  # noqa: PLC0415
    from nonebot_plugin_tetris_stats.games.tetrio import verify  # noqa: PLC0415

    user = User()
    user.id = 1
    uid = '123456789abcdef012345678'
    bind = Bind(user_id=user.id, game_platform='IO', game_account=uid, verify=False)
    connection = SimpleNamespace(id=discord_id) if discord_id is not None else None
    profile = SimpleNamespace(data=SimpleNamespace(connections=SimpleNamespace(discord=connection)))
    event_session = SimpleNamespace(user=SimpleNamespace(id='12345'))
    query = AsyncMock(return_value=bind)
    update = AsyncMock(side_effect=FinishedException)
    session = object()
    reply = AsyncMock(side_effect=FinishedException)
    fetch = AsyncMock(return_value=profile)

    @asynccontextmanager
    async def fake_session() -> AsyncIterator[object]:
        yield session

    @asynccontextmanager
    async def fake_trigger(**_: object) -> AsyncIterator[None]:
        yield

    monkeypatch.setattr(verify, 'trigger', fake_trigger)
    monkeypatch.setattr(verify, 'get_session', fake_session)
    monkeypatch.setattr(verify, 'get_session_persist_id', AsyncMock(return_value=1))
    monkeypatch.setattr(verify, 'query_bind_info', query)
    monkeypatch.setattr(verify, 'create_or_update_bind', update)
    monkeypatch.setattr(verify.Player, 'get_info', fetch)
    monkeypatch.setattr(UniMessage, 'finish', reply)
    handler = next(
        entry.call
        for entry in alc.handlers
        if entry.call.__module__ == verify.__name__ and 'nb_user' in entry.call.__annotations__
    )

    with pytest.raises(FinishedException):
        await handler(None, user, event_session, None)

    fetch.assert_awaited_once_with()
    if discord_id == '12345':
        update.assert_awaited_once_with(session=session, user=user, game_platform='IO', game_account=uid, verify=True)
        reply.assert_not_awaited()
    else:
        update.assert_not_awaited()
        reply.assert_awaited_once()
