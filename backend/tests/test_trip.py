"""길찾기로 찾은 경로의 나갈 시각(trip.py, /api/trip-plans) 테스트. 진짜 카카오와 서울시 API는 부르지 않는다."""

from datetime import datetime

import pytest
from fastapi.testclient import TestClient

import config
import kakao
import main
import subway
import trip

client = TestClient(main.app)
MONDAY, SUNDAY = "2026-12-28 15:00", "2026-12-27 15:00"


def at(text):
    return datetime.fromisoformat(text).replace(tzinfo=subway.KST)


def leg(line, board, alight, express=False, kind="subway"):
    return {"kind": kind, "lines": line.split("/"), "board": board, "alight": alight, "express_only": express}


def found(*legs, walks=(4,), first=5):
    return {"legs": list(legs), "transfers": [{"walk_min": w} for w in walks], "first_walk_min": first}


TO_GONGDEOK = leg("5호선", "광화문(세종문화회관)", "공덕")
TO_ICHON = leg("경의중앙선", "공덕", "이촌")
DIRECT = found(leg("5호선", "장한평", "광화문(세종문화회관)"), walks=())


@pytest.fixture(autouse=True)
def setup(monkeypatch):
    subway._cache.clear()
    monkeypatch.setenv("CONNECT_DIRECTIONS", "on")
    monkeypatch.setattr(subway, "fetch_positions", lambda line: [])   # 달리는 열차가 없음 → 시간표만
    monkeypatch.setattr(kakao, "_call", lambda *a: pytest.fail("카카오를 부르면 안 된다"))
    set_now(monkeypatch, MONDAY)


def set_now(monkeypatch, text):
    class Clock(datetime):
        @classmethod
        def now(cls, tz=None):
            return at(text)
    monkeypatch.setattr(main, "datetime", Clock)


def ask(trip_found, **more):
    body = {**trip_found, "legs": [{k: v for k, v in x.items() if k != "kind"} for x in trip_found["legs"]], **more}
    return client.post("/api/trip-plans", json=body)


# ── 계산할 수 있는지
def reason(trip_found, now=MONDAY):
    return trip.check(trip_found, at(now))["reason"]


def test_can_plan():
    for x in (DIRECT, found(TO_GONGDEOK, TO_ICHON), found(leg("4호선", "서울역", "이촌(국립중앙박물관)"), walks=()),
              found(leg("4호선", "총신대입구(이수)", "서울"), walks=())):   # "서울"과 "서울역"은 같은 역
        assert trip.check(x, at(MONDAY)) == {"ok": True, "reason": None}


@pytest.mark.parametrize("trip_found, word", [
    (found(leg("신분당선", "양재", "강남"), leg("4호선", "사당", "이촌")), "신분당선은 아직"),
    (found(leg("공항철도", "공덕", "서울역"), walks=()), "공항철도는 아직"),
    (found(leg("502", "가", "나", kind="bus"), walks=()), "버스가"),
    (found(*[TO_GONGDEOK, TO_ICHON] * 2, TO_GONGDEOK, walks=(4, 2, 3, 1)), "4번이에요. 지금은 3번까지"),
    (found(TO_GONGDEOK, TO_ICHON, leg("4호선", "이촌", "사당"), walks=(4, 0)), "갈아타며 걷는"),   # 하나라도 모르면
    (found(leg("5호선", "광화문역", "공덕"), walks=()), "역을 찾지"),          # 비슷한 이름으로 짐작하지 않는다
    (found(leg("5호선", "이촌", "공덕"), walks=()), "역을 찾지"),              # 다른 노선에만 있는 역
    (found(leg("5호선", "마천", "상일동"), walks=()), "역을 찾지"),            # 두 갈래 사이는 갈아타야 한다
    (found(TO_GONGDEOK, TO_ICHON, walks=(None,)), "갈아타며 걷는"),
    (found(TO_GONGDEOK, TO_ICHON, walks=(0,)), "갈아타며 걷는"),
    (found(leg("5호선", "장한평", "광화문"), walks=(), first=None), "첫 역까지"),
    (found(leg("경의중앙선/경춘선", "회기", "망우"), walks=()), "경춘선은 아직"),  # 한 노선만 알면 기다림이 길게 나온다
])
def test_reason(trip_found, word):
    assert word in reason(trip_found)
    assert trip.check(trip_found, at(MONDAY))["ok"] is False


def test_station_must_be_on_that_line():
    # 양평은 5호선과 경의중앙선에 하나씩 있는 다른 역이다. 노선마다 따로 찾으므로 섞이지 않는다
    assert reason(found(leg("5호선", "양평", "여의도"), walks=())) is None
    assert reason(found(leg("경의중앙선", "양평", "용산"), walks=())) is None
    assert "역을 찾지" in reason(found(leg("5호선", "양평", "용산"), walks=()))


# ── 계산
def test_no_transfer(monkeypatch):
    monkeypatch.setattr(subway, "get_positions", lambda line: None)   # 실시간을 못 받음 → 달리는 열차도 시간표로
    body = ask(DIRECT).json()
    assert (body["error"], body["reason"], body["transfer_range"]) == (False, None, None)
    p = body["upcoming"][0]
    assert (p["level"], p["total_transfer_min"], p["transfers"], len(p["legs"])) == (None, None, [], 1)
    assert p["total_walk_min"] == p["walk_to_station_min"] == 5
    leave, board = (datetime.strptime(x, "%H:%M") for x in (p["leave_at"], p["legs"][0]["board_at"]))
    assert (board - leave).seconds == 6 * 60   # 걷기 5분 + 여유 1분
    assert body["past"]["is_past"] and body["past"]["leave_in_min"] < 0
    minutes = [x["leave_in_min"] for x in body["upcoming"]]
    assert minutes == sorted(minutes) and len(minutes) > 50   # 막차까지


def test_one_transfer_uses_given_walk():
    body = ask(found(TO_GONGDEOK, TO_ICHON), pace=12).json()
    assert body["transfer_range"] == {"min": 5, "max": 12}   # 4분 × 1.2 = 4.8 → 5분
    p = body["upcoming"][0]
    assert p["transfers"][0]["station"] == "공덕" and p["transfers"][0]["walk_min"] == 5
    assert p["level"] in ("촉박", "적당", "여유")


def test_two_transfers(monkeypatch):
    asked = []
    def fetch(line):
        asked.append(line)
        if line == "경의중앙선":
            raise ConnectionError
        return []
    monkeypatch.setattr(subway, "fetch_positions", fetch)
    # 5호선 → 경의중앙선 → 5호선. 같은 노선은 한 번만 부르고, 실패한 노선만 시간표로 보여 준다
    body = ask(found(TO_GONGDEOK, leg("경의중앙선", "공덕", "왕십리"), leg("5호선", "왕십리", "장한평"), walks=(4, 5))).json()
    assert asked == ["5호선", "경의중앙선"] and body["live_failed"] == ["경의중앙선"]
    assert [x["line"] for x in body["delays"]] == ["5호선", "경의중앙선"]
    assert (body["reason"], body["error"], body["transfer_range"]) == (None, False, {"min": 9, "max": 23})
    p = body["upcoming"][0]
    assert [t["station"] for t in p["transfers"]] == ["공덕", "왕십리"] and len(p["legs"]) == 3


def test_express_that_arrives_first():
    # 광화문 → 여의도 → 신논현: 9호선 급행이 나중에 와도 먼저 도착하면 급행을 고른다
    body = ask(found(leg("5호선", "광화문", "여의도"), leg("9호선", "여의도", "신논현"), walks=(4,))).json()
    faster = [p for p in body["upcoming"] if p["transfers"][0]["slower"]]
    assert len(faster) > 20
    assert all(p["transfers"][0]["wait_min"] <= 7 and p["transfers"][0]["slower"]["late_min"] >= 1 for p in faster)


def test_same_result_as_fixed_route():
    # 같은 역과 걷는 시간이면, 정해 둔 장한평 → 이촌 경로와 계획이 똑같아야 한다
    mine = ask(found(leg("5호선", "장한평", "왕십리(성동구청)"), leg("경의중앙선", "왕십리", "이촌"), walks=(5,), first=4)).json()
    fixed = client.get("/api/plans").json()
    assert {k: mine[k] for k in fixed} == fixed


def test_first_walk():
    assert ask(DIRECT, pace=12).json()["first_walk"] == {"min": 6, "auto": True}          # 자동 값에는 걸음 속도
    assert ask(DIRECT, pace=12, my_walk_min=8).json()["first_walk"] == {"min": 8, "auto": False}   # 직접 고친 값은 그대로
    assert ask(DIRECT, my_walk_min=0).json()["upcoming"][0]["walk_to_station_min"] == 0
    assert ask({**DIRECT, "first_walk_min": 0}).json()["first_walk"]["min"] == config.FIRST_WALK_LOWEST_MIN   # 역에서 출발


def test_express_only(monkeypatch):
    express = found(TO_GONGDEOK, leg("경의중앙선", "공덕", "이촌", express=True))
    everything = ask(found(TO_GONGDEOK, TO_ICHON)).json()["upcoming"]
    set_now(monkeypatch, "2026-12-28 05:00")
    fast = ask(express).json()
    assert 0 < len(fast["upcoming"]) <= 4 < len(everything) and fast["no_express"] is False
    set_now(monkeypatch, SUNDAY)   # 일요일에는 이 구간에 급행이 없다. 오류가 아니라 "남은 급행이 없음"
    body = ask(express).json()
    assert (body["upcoming"], body["error"], body["no_express"]) == ([], False, True)


def test_cannot_gives_reason_not_time():
    body = ask(found(leg("신분당선", "양재", "강남"), walks=())).json()
    assert "신분당선" in body["reason"] and body["upcoming"] == [] and body["error"] is False


@pytest.mark.parametrize("change", [{"pace": 99}, {"my_walk_min": 61}, {"first_walk_min": -1}, {"legs": []},
                                    {"transfers": [{"walk_min": 999}]},
                                    {"legs": [{"lines": ["5호선"], "board": "가" * 51, "alight": "나"}]}])
def test_bad_input_is_refused(change):
    assert client.post("/api/trip-plans", json={"legs": [{"lines": ["5호선"], "board": "장한평", "alight": "왕십리"}],
                                                "transfers": [], "first_walk_min": 5, **change}).status_code == 422


def test_nothing_is_kept(capsys, monkeypatch):
    res = ask(found(TO_GONGDEOK, TO_ICHON))
    assert res.headers["cache-control"] == "no-store"
    monkeypatch.setattr(subway, "line_arrivals", lambda *a: 1 / 0)   # 계산 도중 오류가 나도 역 이름을 남기지 않는다
    assert ask(found(TO_GONGDEOK, TO_ICHON)).json()["error"] is True
    out = capsys.readouterr()
    assert "ZeroDivisionError" in out.out and "공덕" not in out.out + out.err


# ── 켜고 끄기, 걷는 시간 나누기
HERE, THERE = {"lat": 37.50, "lng": 127.0}, {"lat": 37.60, "lng": 127.0}


def raw(total=1000, before=0.002, after=0.001, path=True):
    """가짜 카카오 경로. before, after = 출발지와 첫 역, 마지막 역과 도착지의 위도 차이"""
    step = {"properties": {"type": "SUBWAY", "time": 400, "stops": [{"name": "장한평"}, {"name": "왕십리(성동구청)"}],
                           "vehicles": [{"name": "5호선", "type": "일반"}]}}
    if path:
        step["path"] = {"points": [[127.0, 37.50 + before], [127.0, 37.55], [127.0, 37.60 - after]]}
    return {"status": "OK", "routes": [{"properties": {"totalTime": total}, "steps": [step]}]}


def search(monkeypatch, body):
    monkeypatch.setattr(kakao, "_call", lambda *a: body)
    return client.post("/api/directions", json={"start": HERE, "end": THERE}).json()["directions"][0]


def test_walk_is_split_by_distance(monkeypatch):
    # 걷기 600초를 거리 2 : 1로 나누면 앞은 400초 = 7분
    assert search(monkeypatch, raw())["first_walk_min"] == 7
    assert search(monkeypatch, raw(before=0))["first_walk_min"] == 0
    assert search(monkeypatch, raw(total=400, before=0, after=0))["first_walk_min"] == 0   # 역에서 역으로
    no_path = search(monkeypatch, raw(path=False))
    assert no_path["first_walk_min"] is None and no_path["plan"]["ok"] is False


def test_coordinates_stay_in_kakao(monkeypatch):
    assert "37.5" not in str(search(monkeypatch, raw())) and "127" not in str(search(monkeypatch, raw()))


@pytest.mark.parametrize("value", [None, "", "off", "1"])
def test_off_by_default(monkeypatch, value):
    monkeypatch.delenv("CONNECT_DIRECTIONS") if value is None else monkeypatch.setenv("CONNECT_DIRECTIONS", value)
    # 꺼져 있으면 예전과 항목까지 똑같고, 계산 창구도 없다
    assert set(search(monkeypatch, raw())) == {"total_min", "outer_walk_min", "legs", "transfers"}
    assert ask(DIRECT).status_code == 404


def test_new_lines_call_only_what_they_need(monkeypatch):
    calls = []
    monkeypatch.setattr(subway, "fetch_positions", lambda line: calls.append(line) or [])
    r = ask(found(leg("3호선", "경복궁(정부서울청사)", "고속터미널"), leg("7호선", "고속터미널", "이수"), walks=(4,))).json()
    assert r["error"] is False and r["upcoming"]
    assert [x["line"] for x in r["upcoming"][0]["legs"]] == ["3호선", "7호선"]
    assert calls == ["3호선", "7호선"]   # 실시간은 경로에 있는 노선만 부른다


def test_loop_line_needs_the_way():
    # 도는 노선은 지나는 역을 모르면 어느 쪽 열차인지 알 수 없으니 계산하지 않는다
    one = {**leg("6호선", "새절", "불광"), "via": None}
    assert "어느 쪽" in reason(found(one, walks=()))
    assert trip.check(found({**one, "via": ["응암", "역촌"]}, walks=()), at(MONDAY))["ok"]
