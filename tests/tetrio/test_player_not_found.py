# ruff: noqa: PLC0415, S101
from http import HTTPStatus
from typing import TYPE_CHECKING

import pytest
from fastapi.responses import JSONResponse, Response
from nonebot.adapters.onebot.v11 import Bot, Message

from tests.tetrio.test_alias import UID
from tests.tetrio.test_alias import tetrio_http as tetrio_http  # noqa: PLC0414
from tests.tetrio.test_query_progress import GroupQuery

if TYPE_CHECKING:
    from tests.tetrio.test_alias import Responses

pytestmark = pytest.mark.asyncio(loop_scope='session')
MISSING = {'success': False, 'error': {'msg': 'No such user!'}}


@pytest.mark.parametrize('suffix', ['', '/summaries/league', '/records/40l/top'])
async def test_player_not_found(tetrio_http: 'Responses', suffix: str) -> None:
    from nonebot_plugin_tetris_stats.games.tetrio.api.player import Player, RecordModeType, RecordType
    from nonebot_plugin_tetris_stats.utils.exception import RequestError

    tetrio_http[f'/api/users/{UID}{suffix}'] = JSONResponse(MISSING, status_code=404)
    player = Player(user_id=UID)
    with pytest.raises(RequestError) as error:
        if not suffix:
            await player.get_info()
        elif suffix == '/summaries/league':
            await player.league
        else:
            await player.get_records(RecordModeType.Sprint, RecordType.Top)
    assert error.value.status_code == HTTPStatus.NOT_FOUND
    assert error.value.render('zh-CN') == '未找到该 TETR.IO 玩家，请检查用户名。'  # noqa: RUF001
    assert error.value.render('en-US') == 'TETR.IO player not found. Check the username and try again.'


@pytest.mark.parametrize(
    'response',
    [
        Response('<html>No such user!</html>', status_code=404),
        JSONResponse({'success': False, 'error': {'msg': 'No such route!'}}, status_code=404),
        JSONResponse({**MISSING, 'success': True}, status_code=404),
        JSONResponse(MISSING, status_code=503),
    ],
)
async def test_other_player_errors_keep_the_response(tetrio_http: 'Responses', response: Response) -> None:
    from nonebot_plugin_tetris_stats.games.tetrio.api import Player
    from nonebot_plugin_tetris_stats.utils.exception import RequestError

    tetrio_http[f'/api/users/{UID}'] = response
    with pytest.raises(RequestError) as error:
        await Player(user_id=UID).get_info()
    assert error.value.status_code == response.status_code
    assert bytes(response.body).decode() in error.value.render('en-US')


async def test_leagueflow_does_not_translate_player_errors(tetrio_http: 'Responses') -> None:
    from nonebot_plugin_tetris_stats.games.tetrio.api import Player
    from nonebot_plugin_tetris_stats.utils.exception import RequestError

    tetrio_http[f'/api/labs/leagueflow/{UID}'] = JSONResponse(MISSING, status_code=404)
    with pytest.raises(RequestError) as error:
        await Player(user_id=UID).get_leagueflow()
    assert 'No such user!' in error.value.render('en-US')


@pytest.mark.usefixtures('tetrio_command_database', 'mock_reactions')
async def test_iostats_missing_player(monkeypatch: pytest.MonkeyPatch, tetrio_http: 'Responses') -> None:
    from nonebot_plugin_tetris_stats.i18n import Lang

    for suffix in ('', '/summaries/league', '/summaries/40l', '/summaries/blitz'):
        tetrio_http[f'/api/users/missing{suffix}'] = JSONResponse(MISSING, status_code=404)
    tetrio_http['/api/labs/leagueflow/missing'] = Response(status_code=403)
    query = GroupQuery()
    monkeypatch.setattr(Bot, 'call_api', query.call_api)
    await query.run('iostats missing')
    assert query.replies == [Message(Lang.error.RequestError.TETR_IO.user_not_found())]
