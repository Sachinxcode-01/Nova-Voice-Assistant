from __future__ import annotations

import asyncio
import re
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

import pytest

from Tools import live_cricket

_SAMPLE_CRICSCORE = {
    "status": "success",
    "info": {"hitsToday": 2, "hitsLimit": 100},
    "data": [
        {
            "id": "match-live-1",
            "dateTimeGMT": "2026-12-25T02:30:00",
            "matchType": "t20",
            "ms": "live",
            "series": "Tri-Series 2026",
            "status": "India need 24 runs in 18 balls",
            "t1": "India [IND]",
            "t1s": "142/4 (17.0)",
            "t2": "Australia [AUS]",
            "t2s": "165/6 (20.0)",
        },
        {
            "id": "match-res-1",
            "dateTimeGMT": "2026-12-24T06:00:00",
            "matchType": "odi",
            "ms": "result",
            "series": "Bilateral ODI",
            "status": "England won by 5 wickets",
            "t1": "England [ENG]",
            "t1s": "250/5 (47.2)",
            "t2": "New Zealand [NZ]",
            "t2s": "249/8 (50.0)",
        },
        {
            "id": "match-fix-1",
            "dateTimeGMT": "2026-12-27T08:00:00",
            "matchType": "test",
            "ms": "fixture",
            "series": "Border-Gavaskar Trophy",
            "status": "Match starts at Dec 27, 08:00 GMT",
            "t1": "India [IND]",
            "t1s": "",
            "t2": "Australia [AUS]",
            "t2s": "",
        },
    ],
}

_SAMPLE_MATCH_INFO = {
    "status": "success",
    "data": {
        "id": "match-live-1",
        "name": "India vs Australia, 1st T20I",
        "matchType": "t20",
        "status": "India need 24 runs in 18 balls",
        "venue": "Wankhede Stadium, Mumbai",
        "dateTimeGMT": "2026-12-25T02:30:00",
        "teams": ["India", "Australia"],
        "matchStarted": True,
        "matchEnded": False,
        "score": [
            {"r": 165, "w": 6, "o": 20.0, "inning": "Australia Inning 1"},
            {"r": 142, "w": 4, "o": 17.0, "inning": "India Inning 1"},
        ],
    },
}

_SAMPLE_SCORECARD = {
    "status": "success",
    "data": {
        **_SAMPLE_MATCH_INFO["data"],
        "tossWinner": "Australia",
        "tossChoice": "bat",
        "scorecard": [
            {
                "inning": "Australia Inning 1",
                "batting": [
                    {"batsman": {"name": "Travis Head"}, "r": 72, "b": 41},
                    {"batsman": {"name": "Steve Smith"}, "r": 38, "b": 29},
                ],
                "bowling": [
                    {"bowler": {"name": "Jasprit Bumrah"}, "w": 3, "r": 24, "o": 4, "eco": 6.0},
                ],
            }
        ],
    },
}


@pytest.fixture(autouse=True)
def _isolate_db_and_cache(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("NOVA_DB_PATH", str(tmp_path / "nova_test.db"))
    live_cricket._clear_cache()
    live_cricket._watch_state.update(
        {
            "task": None,
            "match_id": "",
            "match_name": "",
            "interval_sec": 180,
            "last_score": "",
            "last_status": "",
            "last_alert": "",
            "last_checked": "",
            "alerts": [],
            "last_signature": None,
        }
    )


def test_get_live_cricket_scores_live_and_filter(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("CRICKETDATA_API_KEY", "test-key")
    mock_get = AsyncMock(return_value=_SAMPLE_CRICSCORE)
    with patch.object(live_cricket, "_cricapi_get", mock_get):
        out = asyncio.run(live_cricket.get_live_cricket_scores(status_filter="live"))
    assert "Live Cricket Scores" in out
    assert "India [IND]" in out
    assert "142/4 (17.0)" in out
    assert "England [ENG]" not in out

    with patch.object(live_cricket, "_cricapi_get", mock_get):
        out_all = asyncio.run(
            live_cricket.get_live_cricket_scores(query="England", status_filter="all")
        )
    assert "England won by 5 wickets" in out_all
    assert "India [IND]" not in out_all


def test_get_live_cricket_scores_falls_back_to_recent_when_no_live(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("CRICKETDATA_API_KEY", "test-key")
    no_live = {
        "status": "success",
        "data": [it for it in _SAMPLE_CRICSCORE["data"] if it["ms"] != "live"],
    }
    with patch.object(live_cricket, "_cricapi_get", AsyncMock(return_value=no_live)):
        out = asyncio.run(live_cricket.get_live_cricket_scores(status_filter="live"))
    assert "No matches are live right now" in out
    assert "England won by 5 wickets" in out


def test_pre_match_hides_redundant_score_and_formats_local_time() -> None:
    match = live_cricket._normalize_cricscore_item(_SAMPLE_CRICSCORE["data"][2])
    text = live_cricket._format_match_entry(match, 1, detailed=True)
    assert "Score:" not in text
    assert "Start:" in text
    assert "2026-12-27T08:00:00" not in text


def test_team_alias_matching() -> None:
    rcb = {
        "id": "ipl-1",
        "name": "Royal Challengers Bengaluru vs Chennai Super Kings",
        "teams": ["Royal Challengers Bengaluru", "Chennai Super Kings"],
        "series": "IPL 2027",
        "venue": "",
        "status": "",
        "match_type": "T20",
    }
    assert live_cricket._matches_query(rcb, "RCB vs CSK")
    assert live_cricket._matches_query(rcb, "rcb")


def test_extended_matches_fallback_when_not_in_cricscore(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("CRICKETDATA_API_KEY", "test-key")
    extended_match = {
        "status": "success",
        "data": [
            {
                "id": "ext-1",
                "name": "RCB vs CSK, IPL Final",
                "matchType": "t20",
                "status": "Match starts at May 30",
                "venue": "Chinnaswamy Stadium",
                "dateTimeGMT": "2027-05-30T14:00:00",
                "teams": ["Royal Challengers Bengaluru", "Chennai Super Kings"],
                "matchStarted": False,
                "matchEnded": False,
                "score": [],
            }
        ],
    }

    async def fake_get(endpoint: str, params=None, *, cache_ttl: float = 30.0):
        if endpoint == "cricScore":
            return _SAMPLE_CRICSCORE
        if endpoint == "matches":
            return extended_match
        raise AssertionError(f"Unexpected endpoint {endpoint}")

    with patch.object(live_cricket, "_cricapi_get", side_effect=fake_get):
        out = asyncio.run(
            live_cricket.get_live_cricket_scores(query="RCB", status_filter="upcoming")
        )
    assert "RCB vs CSK, IPL Final" in out


def test_get_live_match_summary_with_scorecard_and_toss(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("CRICKETDATA_API_KEY", "test-key")

    async def fake_get(endpoint: str, params=None, *, cache_ttl: float = 30.0):
        if endpoint == "cricScore":
            return _SAMPLE_CRICSCORE
        if endpoint == "match_scorecard" and (params or {}).get("id") == "match-live-1":
            return _SAMPLE_SCORECARD
        raise AssertionError(f"Unexpected call: {endpoint} {params}")

    with patch.object(live_cricket, "_cricapi_get", side_effect=fake_get):
        out = asyncio.run(
            live_cricket.get_live_match_summary(
                match_query="IND vs AUS",
                include_scorecard=True,
            )
        )
    assert "Wankhede Stadium, Mumbai" in out
    assert "Toss: Australia elected to bat" in out
    assert "Travis Head 72(41)" in out
    assert "Jasprit Bumrah 3/24 (4 ov)" in out


def test_scorecard_skipped_when_quota_low(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("CRICKETDATA_API_KEY", "test-key")
    live_cricket._record_quota({"hitsToday": 95, "hitsLimit": 100})
    called: list[str] = []

    async def fake_get(endpoint: str, params=None, *, cache_ttl: float = 30.0):
        called.append(endpoint)
        return _SAMPLE_MATCH_INFO

    with patch.object(live_cricket, "_cricapi_get", side_effect=fake_get):
        asyncio.run(
            live_cricket._enrich_with_match_info(
                {"id": "match-live-1", "name": "IND vs AUS"},
                include_scorecard=True,
            )
        )
    assert called == ["match_info"]
    assert "Quota low: 5" in live_cricket._quota_footer_note()


def test_word_boundary_prevents_false_ind_match() -> None:
    domestic = {
        "id": "dom-1",
        "name": "Indore Tigers vs MP Malwa",
        "teams": ["Indore Tigers", "MP Malwa"],
        "series": "State T20",
        "venue": "Indore",
        "status": "Indore Tigers won by 4 runs",
        "match_type": "T20",
    }
    india = {
        "id": "ind-1",
        "name": "India [IND] vs Sri Lanka [SL]",
        "teams": ["India [IND]", "Sri Lanka [SL]"],
        "series": "SL tour of India",
        "venue": "",
        "status": "",
        "match_type": "T20",
    }
    assert not live_cricket._matches_query(domestic, "IND")
    assert live_cricket._matches_query(india, "IND")


def test_upcoming_fixture_skips_scorecard_and_men_sort_before_women(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("CRICKETDATA_API_KEY", "test-key")
    called: list[str] = []

    async def fake_get(endpoint: str, params=None, *, cache_ttl: float = 30.0):
        called.append(endpoint)
        return _SAMPLE_MATCH_INFO

    with patch.object(live_cricket, "_cricapi_get", side_effect=fake_get):
        asyncio.run(
            live_cricket._enrich_with_match_info(
                {"id": "fix-1", "name": "IND vs SL", "state": "fixture"},
                include_scorecard=True,
            )
        )
    assert called == ["match_info"]

    payload = {
        "status": "success",
        "data": [
            {
                "id": "w-1",
                "dateTimeGMT": "2026-12-26T08:00:00",
                "matchType": "t20",
                "ms": "fixture",
                "series": "Women T20",
                "status": "Match starts soon",
                "t1": "India Women [INDW]",
                "t1s": "",
                "t2": "South Africa Women [RSAW]",
                "t2s": "",
            },
            {
                "id": "m-1",
                "dateTimeGMT": "2026-12-26T13:30:00",
                "matchType": "t20",
                "ms": "fixture",
                "series": "SL tour of India",
                "status": "Match starts soon",
                "t1": "India [IND]",
                "t1s": "",
                "t2": "Sri Lanka [SL]",
                "t2s": "",
            },
        ],
    }
    with patch.object(live_cricket, "_cricapi_get", AsyncMock(return_value=payload)):
        out = asyncio.run(
            live_cricket.get_live_cricket_scores(query="IND", status_filter="upcoming")
        )
    assert out.index("India [IND]") < out.index("India Women [INDW]")


def test_match_summary_strips_state_hint_and_prefers_result(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("CRICKETDATA_API_KEY", "test-key")
    payload = {
        "status": "success",
        "data": [
            {
                "id": "sl-fix",
                "dateTimeGMT": "2026-12-26T13:30:00",
                "matchType": "t20",
                "ms": "fixture",
                "series": "SL tour of India",
                "status": "Match starts tomorrow",
                "t1": "India [IND]",
                "t1s": "",
                "t2": "Sri Lanka [SL]",
                "t2s": "",
            },
            {
                "id": "sl-res",
                "dateTimeGMT": "2026-12-24T13:30:00",
                "matchType": "t20",
                "ms": "result",
                "series": "SL tour of India",
                "status": "India won by 30 runs",
                "t1": "India [IND]",
                "t1s": "191/5 (20.0)",
                "t2": "Sri Lanka [SL]",
                "t2s": "161/8 (20.0)",
            },
        ],
    }

    async def fake_get(endpoint: str, params=None, *, cache_ttl: float = 30.0):
        if endpoint == "cricScore":
            return payload
        mid = (params or {}).get("id")
        ended = mid == "sl-res"
        return {
            "status": "success",
            "data": {
                "id": mid,
                "name": "India vs Sri Lanka",
                "matchType": "t20",
                "status": "India won by 30 runs" if ended else "Match starts tomorrow",
                "teams": ["India", "Sri Lanka"],
                "matchStarted": ended,
                "matchEnded": ended,
                "score": [],
            },
        }

    with patch.object(live_cricket, "_cricapi_get", side_effect=fake_get):
        out = asyncio.run(
            live_cricket.get_live_match_summary(
                match_query="IND vs SL recent",
                include_scorecard=True,
            )
        )
    assert "No match found" not in out
    assert out.index("[RESULT]") < out.index("[UPCOMING]")


def test_persistent_disk_cache_survives_memory_clear() -> None:
    live_cricket._cache_set("cricScore:[]", _SAMPLE_CRICSCORE, ttl=60.0)
    live_cricket._cache.clear()
    loaded = live_cricket._cache_get("cricScore:[]", max_ttl=60.0)
    assert loaded == _SAMPLE_CRICSCORE


def test_detect_match_events_wicket_milestone_and_result() -> None:
    prev = ("live", 140, 3, 1)
    curr = ("result", 155, 4, 2)
    events = live_cricket._detect_match_events(
        prev,
        curr,
        {"name": "IND vs AUS", "status": "India won by 6 wickets"},
    )
    assert any("Match ended" in e for e in events)
    assert any("New innings started" in e for e in events)
    assert any("WICKET!" in e for e in events)
    assert any("crossed 150 total runs" in e for e in events)


def test_watch_cricket_match_start_status_stop(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("CRICKETDATA_API_KEY", "test-key")

    async def run() -> None:
        async def fake_get(endpoint: str, params=None, *, cache_ttl: float = 30.0):
            if endpoint == "cricScore":
                return _SAMPLE_CRICSCORE
            return _SAMPLE_MATCH_INFO

        with patch.object(live_cricket, "_cricapi_get", side_effect=fake_get):
            start_out = await live_cricket.watch_cricket_match(
                action="start",
                match_query="IND",
                interval_sec=180,
            )
            assert "Now watching India vs Australia, 1st T20I" in start_out
            status_out = await live_cricket.watch_cricket_match(action="status")
            assert "active" in status_out
            stop_out = await live_cricket.watch_cricket_match(action="stop")
            assert "Stopped watching" in stop_out

    asyncio.run(run())


def test_espncricinfo_fallback_when_no_api_key(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("CRICKETDATA_API_KEY", raising=False)
    monkeypatch.delenv("CRICAPI_KEY", raising=False)
    fake_match = {
        "id": "1478914",
        "name": "IND Women vs AUS Women",
        "teams": ["IND-W", "AUS-W"],
        "t1": "IND-W",
        "t2": "AUS-W",
        "t1s": "",
        "t2s": "",
        "series": "Women's T20I",
        "match_type": "WT20I",
        "state": "result",
        "status": "IND Women won by 17 runs",
        "date_gmt": "2026-12-24",
        "venue": "DY Patil Stadium",
        "scores": [],
        "batting_highlights": "Smriti 62(41)",
        "bowling_highlights": "Renuka 3/22",
        "source": "espncricinfo",
    }
    with patch.object(live_cricket, "_fetch_espncricinfo_matches_sync", return_value=[fake_match]):
        out = asyncio.run(live_cricket.get_live_match_summary(source="auto"))
    assert "ESPNcricinfo" in out
    assert "IND Women won by 17 runs" in out
    assert "Smriti 62(41)" in out


def test_summarize_espn_match_handles_1x_and_05x_attrs() -> None:
    obj = SimpleNamespace(
        match_id=1478914,
        description="IND Women v AUS Women",
        status="post",
        current_summary="IND Women won by 17 runs",
        result="IND Women won by 17 runs",
        match_class="WT20I",
        series_name="AUS-W tour of IND",
        ground_name="Mumbai",
        date="2026-12-24",
        team_1_abbreviation="IND-W",
        team_2_abbreviation="AUS-W",
        batting_scorecard=[
            [{"name": "Mandhana", "runs": 62, "balls": 41, "batted": True}],
            [{"name": "Mooney", "runs": 45, "balls": 33, "batted": True}],
        ],
        bowling_scorecard=[
            [{"name": "Renuka", "wickets": 3, "runs": 22}],
        ],
    )
    summary = live_cricket._summarize_espn_match(obj)
    assert summary["state"] == "result"
    assert summary["batting_highlights"] == "Mandhana 62(41), Mooney 45(33)"
    assert summary["bowling_highlights"] == "Renuka 3/22"


def test_cricket_tools_registered_in_agent() -> None:
    src = Path("agent.py").read_text(encoding="utf-8")
    m = re.search(r"tool_list\s*=\s*\[(.*?)\n\s*\]", src, re.DOTALL)
    assert m is not None
    items = [
        line.split("#", 1)[0].strip().rstrip(",")
        for line in m.group(1).splitlines()
        if line.split("#", 1)[0].strip().rstrip(",")
    ]
    assert "get_live_cricket_scores" in items
    assert "get_live_match_summary" in items
    assert "watch_cricket_match" in items
    assert len(items) == len(set(items))
    assert len(items) == len(set(items))
