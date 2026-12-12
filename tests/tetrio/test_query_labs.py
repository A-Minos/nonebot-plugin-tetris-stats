# ruff: noqa: PLC0415, S101
from http import HTTPStatus
from itertools import count
from typing import TYPE_CHECKING

import pytest
from fastapi.responses import JSONResponse, Response
from nonebot.adapters.onebot.v11 import Bot, Message, MessageSegment

from tests.tetrio.test_alias import UID, success
from tests.tetrio.test_alias import tetrio_http as tetrio_http  # noqa: PLC0414
from tests.tetrio.test_query_progress import GroupQuery

if TYPE_CHECKING:
    from nonebot_plugin_tetris_stats.utils.render.schemas.v2.tetrio.user.info import Info
    from tests.tetrio.test_alias import Responses

pytestmark = pytest.mark.asyncio(loop_scope='session')
MESSAGES = count(24000)
LEAGUEFLOW = f'/api/labs/leagueflow/{UID}'
CACHE = {'status': 'hit', 'cached_at': '2026-01-01T00:00:00Z', 'cached_until': '2026-01-01T00:00:00Z'}


async def test_leagueflow_distinguishes_forbidden_from_empty(tetrio_http: 'Responses') -> None:
    from nonebot_plugin_tetris_stats.games.tetrio.api import Player
    from nonebot_plugin_tetris_stats.games.tetrio.api.schemas.labs.leagueflow import Empty, LeagueFlowSuccess

    player = Player(user_id=UID)
    tetrio_http[LEAGUEFLOW] = Response('Forbidden', status_code=403)
    assert await player.get_leagueflow() is None

    tetrio_http[LEAGUEFLOW] = JSONResponse(
        {'success': True, 'cache': CACHE, 'data': {'startTime': 9007199254740991, 'points': []}}
    )
    assert await player.get_leagueflow() is None
    flow = await Player(user_id=UID).get_leagueflow()
    assert isinstance(flow, LeagueFlowSuccess)
    assert isinstance(flow.data, Empty)


@pytest.mark.parametrize('status', [HTTPStatus.NOT_FOUND, HTTPStatus.SERVICE_UNAVAILABLE])
async def test_leagueflow_propagates_other_errors(tetrio_http: 'Responses', status: HTTPStatus) -> None:
    from nonebot_plugin_tetris_stats.games.tetrio.api import Player
    from nonebot_plugin_tetris_stats.utils.exception import RequestError

    tetrio_http[LEAGUEFLOW] = Response(status_code=status)
    with pytest.raises(RequestError) as error:
        await Player(user_id=UID).get_leagueflow()
    assert error.value.status_code == status


async def test_league_summary_still_reports_forbidden(tetrio_http: 'Responses') -> None:
    from nonebot_plugin_tetris_stats.games.tetrio.api import Player
    from nonebot_plugin_tetris_stats.utils.exception import RequestError

    tetrio_http[f'/api/users/{UID}/summaries/league'] = Response(status_code=403)
    with pytest.raises(RequestError) as error:
        await Player(user_id=UID).league
    assert error.value.status_code == HTTPStatus.FORBIDDEN


@pytest.mark.usefixtures('tetrio_command_database', 'mock_reactions')
@pytest.mark.parametrize('option', ['', ' --template v2'])
async def test_iostats_without_labs_history(
    monkeypatch: pytest.MonkeyPatch, tetrio_http: 'Responses', option: str
) -> None:
    from nonebot_plugin_tetris_stats.games.tetrio.query import v2

    league = {
        'gamesplayed': 50,
        'gameswon': 30,
        'tr': 12345,
        'glicko': 1500,
        'rd': 50,
        'gxe': 50,
        'rank': 'a',
        'bestrank': 'a',
        'standing': 999,
        'standing_local': 99,
        'apm': 45,
        'pps': 2,
        'vs': 90,
        'prev_at': 100,
        'next_at': 90,
        'percentile': 0.5,
        'percentile_rank': 'a',
        'decaying': False,
        'past': {},
    }
    solo = {'record': None, 'rank': -1, 'rank_local': -1}
    tower = {**solo, 'best': {'record': None, 'rank': -1}}
    summaries = {
        'league': league,
        '40l': solo,
        'blitz': solo,
        'zen': {'level': 2, 'score': 123},
        'zenith': tower,
        'zenithex': tower,
        'achievements': [],
    }
    tetrio_http[f'/api/users/{UID}'] = success('history-test', UID)
    for mode, data in summaries.items():
        tetrio_http[f'/api/users/{UID}/summaries/{mode}'] = JSONResponse(
            {'success': True, 'cache': CACHE, 'data': data}
        )
    tetrio_http[LEAGUEFLOW] = JSONResponse(
        {'success': False, 'error': {'msg': 'This user is not eligible for Labs features.'}}, status_code=403
    )
    rendered: list[Info] = []

    async def capture_render(info: 'Info') -> bytes:
        rendered.append(info)
        return b'card'

    query = GroupQuery(message_id=next(MESSAGES))
    monkeypatch.setattr(Bot, 'call_api', query.call_api)
    monkeypatch.setattr(v2, 'render_image', capture_render)
    await query.run(f'iostats {UID}{option}', user_id=5724)

    assert query.replies == [Message(MessageSegment.image(b'card'))]
    (info,) = rendered
    assert info.user.name == 'HISTORY-TEST'
    assert info.tetra_league is not None
    assert info.tetra_league.tr == league['tr']
    assert info.tetra_league.history is None
