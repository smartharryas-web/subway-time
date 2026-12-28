"""버스가 들어간 경로(이촌 ↔ 과천지식정보타운) 테스트. 진짜 API는 부르지 않는다."""

import json
from datetime import datetime, timedelta

import pytest
import requests
from fastapi.testclient import TestClient

import bus
import bus_api
import calculator
import config
import main
import subway
from routes import ROUTES, find_route

KST = subway.KST
GO, BACK = find_route("ichon-gwacheon"), find_route("gwacheon-ichon")


def t(clock, day="2026-12-28"):   # 월요일
    return datetime.fromisoformat(f"{day} {clock}").replace(tzinfo=KST)


def metro(at, alight_at, no="4001", gone=False):
    return {"at": t(at), "alight_at": t(alight_at), "train_no": no, "status": "timetable", "delay_min": None,
            "station": None, "stops_away": None, "gone": gone}


@pytest.fixture(autouse=True)
def clean(monkeypatch, tmp_path):
    bus._cache.clear()
    subway._cache.clear()
    monkeypatch.setattr(bus_api, "KEY", "SECRET")
    monkeypatch.setattr(bus_api, "DATA", tmp_path / "없는 폴더")   # 사이트가 파일을 쓰면 이 폴더가 생긴다
    monkeypatch.setattr(subway, "fetch_positions", lambda line: [])


def plans(monkeypatch, route, now, buses, trains, pace=10):
    """buses: [(노선, 도착 시각, 차량)] 또는 None(버스 API 실패)"""
    now = t(now)
    rows = None if buses is None else (now, [
        {"route": r, "vehicle": v, "sec": int((t(at) - now).total_seconds()), "left": 3} for r, at, v in buses])
    monkeypatch.setattr(bus, "get_arrivals", lambda stop: rows)
    legs = [bus.arrivals(leg, now) if leg["options"][0]["kind"] == "bus" else (trains, None, True) for leg in route["legs"]]
    return calculator.build_plans(now, route, [x[0] for x in legs], pace, tuple(x[1] for x in legs))


# ── 갈 때: 지하철 → 버스
ALL = [("502", "10:20:00", "a"), ("502", "10:31:00", "b"), ("540", "10:22:00", "c"), ("540", "10:33:00", "d"),
       ("11-2", "10:24:00", "e"), ("11-2", "10:36:00", "f"), ("11-5", "10:25:00", "g"), ("11-5", "10:37:00", "h")]


def test_go_known_bus(monkeypatch):
    # 이촌 10:17:30 → 총신대입구 10:24 → 4분 걷기 → 10:28에 정류장 → 10:31 502번
    [p] = plans(monkeypatch, GO, "10:00", ALL, [metro("10:17:30", "10:24:00")])["upcoming"]
    assert (p["leave_at"], p["buffer_min"], p["level"], p["total_transfer_min"]) == ("10:06", 1, "적당", 7)
    leg = p["legs"][1]
    assert (leg["kind"], leg["line"], leg["board_at"], leg["train_no"], leg["stops_away"]) == ("bus", "502", "10:31", "b", 3)
    assert leg["alight_at"] == "10:57" and leg["alight_estimated"]   # 26분 걸린다고 어림
    assert p["transfers"][0]["wait_kind"] == "known"


def test_go_unknown_bus_keeps_subway_time(monkeypatch):
    # 10:41에 정류장에 닿는데 아는 버스는 10:37까지 → 지하철 시각은 그대로, 버스는 "약 3분마다", 등급 없음
    [near, far] = plans(monkeypatch, GO, "10:00", ALL, [metro("10:17:30", "10:24:00"), metro("10:30:30", "10:37:00", "4002")])["upcoming"]
    assert near["legs"][1]["line"] == "502"
    assert (far["leave_at"], far["legs"][0]["board_at"]) == ("10:19", "10:30")
    assert (far["level"], far["total_transfer_min"], far["transfers"][0]["walk_min"], far["transfers"][0]["wait_min"]) == (None, None, 4, None)
    leg = far["legs"][1]
    assert (leg["board_at"], leg["line"], leg["every"]["every_min"], leg["every"]["check_hours"]) == (None, None, 3, False)
    assert [x["line"] for x in leg["every"]["lines"]] == ["502", "540", "11-2", "11-5"]


def test_far_bus_of_one_line_is_not_the_answer(monkeypatch):
    # 502번만 10:50까지 알고 나머지는 10:25까지만 안다. 10:28에 닿으면 22분 기다리는 502번이 아니라 "약 3분마다"
    buses = [("502", "10:20:00", "a"), ("502", "10:50:00", "b"), ("540", "10:22:00", "c"), ("11-2", "10:24:00", "e"), ("11-5", "10:25:00", "g")]
    [p] = plans(monkeypatch, GO, "10:00", buses, [metro("10:17:30", "10:24:00")])["upcoming"]
    assert p["transfers"][0]["wait_kind"] == "every" and p["leave_at"] == "10:06"


def test_two_buses_at_once_takes_one_that_arrives_first(monkeypatch):
    buses = [("540", "10:31:00", "늦게 내림"), ("11-5", "10:31:00", "먼저 내림")]
    [p] = plans(monkeypatch, GO, "10:00", buses, [metro("10:17:30", "10:24:00")])["upcoming"]
    assert p["legs"][1]["train_no"] == "먼저 내림"


def test_transfer_to_bus_has_no_extra_buffer(monkeypatch):
    # 10:28에 닿고 버스는 10:29 → 2분을 더 두지 않고 "촉박"으로만 알린다. 앞 열차(10:13)로 바꾸지 않는다
    buses = [("502", "10:29:00", "a"), ("540", "10:29:30", "b")]
    r = plans(monkeypatch, GO, "10:00", buses, [metro("10:13:00", "10:19:30"), metro("10:17:30", "10:24:00", "4002")])
    p = r["upcoming"][-1]
    assert (p["leave_at"], p["level"], p["legs"][0]["train_no"]) == ("10:06", "촉박", "4002")


def test_saturday_and_edge_hours(monkeypatch):
    leg = GO["legs"][1]
    assert calculator.every_json(leg, t("12:00", "2027-01-02"))["every_min"] == 4      # 토요일
    assert calculator.every_json(leg, t("12:00", "2027-01-01"))["every_min"] == 4      # 공휴일
    assert not calculator.every_json(leg, t("22:50"))["check_hours"]
    assert calculator.every_json(leg, t("22:51"))["check_hours"]                       # 막차 무렵
    assert calculator.every_json(leg, t("00:10"))["check_hours"] and calculator.every_json(leg, t("06:59"))["check_hours"]


@pytest.mark.parametrize("usual, wait, level, at", [
    ({"wait_min": 2}, 2, "적당", None),                     # 보통 2분 기다림
    ({"times": ["10:27", "10:29", "10:40"]}, 1, "촉박", "10:29"),   # 평소 10:29쯤 옴
    ({"times": ["09:00"]}, None, None, None),               # 맞는 시각이 없으면 지금처럼 비워 둔다
])
def test_usual_fills_transfer_and_level(monkeypatch, usual, wait, level, at):
    # 나중에 기록으로 구한 값을 routes.py에 적기만 하면 환승 시간과 등급이 붙는다
    route = {**GO, "legs": [GO["legs"][0], {**GO["legs"][1], "usual": usual}]}
    [p] = plans(monkeypatch, route, "10:00", None, [metro("10:17:30", "10:24:00")])["upcoming"]
    assert (p["transfers"][0]["wait_min"], p["level"], p["legs"][1]["usual_at"]) == (wait, level, at)
    assert p["transfers"][0]["wait_kind"] == ("every" if wait is None else "usual")
    assert p["legs"][1]["board_at"] is None   # 평소 시각을 실제 예상처럼 적지 않는다


# ── 올 때: 버스 → 지하철
def test_back_each_line_has_its_own_time(monkeypatch):
    # 540번은 29분, 11-5번은 25분 걸린다고 본다. 4호선은 10:36, 10:41
    trains = [metro("10:36:00", "10:42:30", "4001"), metro("10:41:00", "10:47:30", "4002")]
    r = plans(monkeypatch, BACK, "09:55", [("540", "10:06:00", "a")], trains)
    p = r["upcoming"][0]   # 10:06 + 29분 = 10:35, 걷기 4분 = 10:39 → 10:36 열차는 못 탄다
    assert (p["leave_at"], p["buffer_min"], p["walk_to_station_min"]) == ("10:00", 2, 4)   # 버스 − 여유 2분 − 걷기 4분
    assert (p["legs"][0]["alight_at"], p["legs"][1]["train_no"]) == ("10:35", "4002")
    p = plans(monkeypatch, BACK, "09:55", [("11-5", "10:06:00", "a")], trains)["upcoming"][0]
    assert (p["legs"][0]["alight_at"], p["legs"][1]["train_no"]) == ("10:31", "4001")
    # 내리는 시각을 어림했으므로 환승 시간은 보여 주되 등급은 붙이지 않는다
    assert (p["transfers"][0]["wait_kind"], p["total_transfer_min"], p["level"]) == ("estimated", 5, None)


def test_no_bus_nearby_is_not_unknown(monkeypatch):
    # 도착정보를 받았는데 버스가 없으면, 20분 안에는 정말 없는 것이다 → 10:03까지 타라고 하지 않는다
    trains = [metro("10:36:00", "10:42:30", "4001"), metro("10:51:00", "10:57:30", "4002")]
    r = plans(monkeypatch, BACK, "09:55", [], trains)
    assert [p["legs"][0]["board_by"] for p in r["upcoming"]] == ["10:18"]


def test_back_takes_later_bus_even_if_it_arrives_earlier(monkeypatch):
    # 10:00 540번(10:29 내림)과 10:03 11-5번(10:28 내림) → 더 늦게 나가도 되는 11-5번
    p = plans(monkeypatch, BACK, "09:50", [("540", "10:00:00", "a"), ("11-5", "10:03:00", "b")], [metro("10:35:00", "10:41:30")])["upcoming"][0]
    assert p["legs"][0]["train_no"] == "b"


def test_back_unknown_bus_counts_backwards(monkeypatch):
    # 10:45:30 열차 − 걷기 4분 − 가장 오래 걸리는 540번 29분 → 10:12까지 버스를 타면 된다
    [p] = plans(monkeypatch, BACK, "09:55", None, [metro("10:20:00", "10:26:30", "4000"), metro("10:45:30", "10:52:00")])["upcoming"]
    assert (p["leave_at"], p["leave_in_min"], p["level"], p["total_transfer_min"]) == (None, None, None, None)
    assert (p["legs"][0]["board_by"], p["legs"][0]["every"]["every_min"], p["legs"][1]["board_at"]) == ("10:12", 3, "10:45")


# ── 서버 전체
def api(route):
    return TestClient(main.app).get(f"/api/plans?route={route}").json()


def answer(monkeypatch, body=None, error=None):
    calls = []

    class Res:
        text, status_code = json.dumps(body), 200
        json = staticmethod(lambda: body)

    def get(url, params, timeout):
        calls.append(url)
        if error:
            raise error
        return Res
    monkeypatch.setattr(bus_api.requests, "get", get)
    return calls


def freeze(monkeypatch, clock):
    class Clock(datetime):
        now = classmethod(lambda cls, tz=None: t(clock))
    monkeypatch.setattr(main, "datetime", Clock)
    monkeypatch.setattr(bus, "datetime", Clock)


def test_site_writes_no_file_and_shares_one_call(monkeypatch):
    row = {"routeId": 100100410, "plateNo1": "A", "predictTimeSec1": 600, "locationNo1": 5, "staOrder": 35, "plateNo2": ""}
    calls = answer(monkeypatch, {"response": {"msgHeader": {"resultCode": 0}, "msgBody": {"busArrivalList": [row]}}})
    freeze(monkeypatch, "10:00")
    first = api("gwacheon-ichon")
    assert first["error"] is False and first["bus_failed"] is False
    assert first["upcoming"][0]["legs"][0]["line"] == "502" and first["upcoming"][0]["leave_at"] == "10:04"
    api("gwacheon-ichon")
    assert len(calls) == 1 and "busarrivalservice" in calls[0]   # 30초 안에는 같이 쓰고, 위치 API는 부르지 않는다
    assert not bus_api.DATA.exists()


@pytest.mark.parametrize("body, error, pause", [
    (None, requests.ConnectionError("http://x/?serviceKey=SECRET"), config.PAUSE_SHORT_SEC),
    ({"returnReasonCode": "22"}, None, config.PAUSE_LONG_SEC),
])
def test_bus_failure_keeps_subway(monkeypatch, capsys, body, error, pause):
    if body:
        body = {"cmmMsgHeader": body}
    calls = answer(monkeypatch, body, error)
    freeze(monkeypatch, "10:00")
    for route in ("ichon-gwacheon", "gwacheon-ichon"):
        r = api(route)
        assert r["error"] is False and r["bus_failed"] is True and r["live_failed"] == []
        assert len(r["upcoming"]) > 50 and all(p["transfers"][0]["wait_kind"] == "every" for p in r["upcoming"])
        assert {p["legs"][0 if route == "ichon-gwacheon" else 1]["line"] for p in r["upcoming"]} == {"4호선"}
    before = len(calls)
    api("ichon-gwacheon")
    assert len(calls) == before and {keep for _, keep, _ in bus._cache.values()} == {pause}   # 쉬는 동안 다시 부르지 않는다
    assert "SECRET" not in capsys.readouterr().out


def test_bus_routes_match_recorder_settings():
    # routes.py의 버스 노선과 정류장은 config.py에 있어야 한다. 번호를 잘못 적으면 맞은편 버스를 보게 된다
    stops = {(s["id"], s["name"]): s["dir"] for s in config.BUS_STOPS}
    for route in ROUTES:
        for leg in route["legs"]:
            for o in leg["options"]:
                if o["kind"] == "bus":
                    assert o["line"] in config.BUS_ROUTES
                    assert stops[o["board_id"], o["board"]] == stops[o["alight_id"], o["alight"]]
