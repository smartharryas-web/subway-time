# 길찾기(kakao.py)와 그 창구(/api/places, /api/directions)를 확인하는 테스트.
# 진짜 카카오를 부르지 않는다. 직접 만든 가짜 응답을 넣으므로 한도를 쓰지 않는다.

import pytest
import requests
from fastapi.testclient import TestClient

import kakao
import main

client = TestClient(main.app)
KEY = "test-key-1234"
HOME = "우리집앞비밀장소"
A, B = {"lat": 37.5612, "lng": 127.0637}, {"lat": 37.5223, "lng": 126.9736}


class FakeKakao:
    """가짜 카카오. 부른 횟수와 보낸 내용을 calls에 적어 둔다."""

    def __init__(self):
        self.calls, self.status, self.body, self.error = [], 200, {}, None

    def get(self, url, params, headers, timeout):
        self.calls.append((url, params, headers))
        if self.error:
            raise self.error
        res = requests.Response()
        res.status_code = self.status
        res.json = lambda: self.body
        return res


@pytest.fixture(autouse=True)
def fake(monkeypatch):
    f = FakeKakao()
    monkeypatch.setattr(kakao.requests, "get", f.get)
    monkeypatch.setenv("KAKAO_REST_API_KEY", KEY)
    monkeypatch.delenv("CONNECT_DIRECTIONS", raising=False)   # 내 PC의 .env에서 켜 두었어도 꺼진 모양을 확인한다
    return f


def ride(kind, sec, stops, *vehicles):
    return {"properties": {"type": kind, "time": sec, "stops": [{"name": n} for n in stops],
                           "vehicles": [{"name": n, "type": t} for n, t in vehicles]}}


def walk(sec):
    return {"properties": {"type": "WALKING", "time": sec, "stops": []}}


def ok(*routes):
    """가짜 경로 응답. routes = (총 시간(초), 단계 목록)들"""
    return {"status": "OK", "routes": [{"properties": {"totalTime": t}, "steps": s} for t, s in routes]}


LINE5 = ride("SUBWAY", 342, ["장한평", "마장", "왕십리(성동구청)"], ("5호선", "일반"), ("5호선", "일반"))
GYEONGUI = ride("SUBWAY", 630, ["왕십리", "옥수", "이촌"], ("경의중앙선", "급행"))


def directions(start=A, end=B):
    res = client.post("/api/directions", json={"start": start, "end": end})
    assert res.status_code == 200
    return res.json()


# ── 장소 검색 ──
def test_places(fake):
    fake.body = {"documents": [
        {"id": "11", "place_name": "가역", "road_address_name": "서울 가로 1", "address_name": "서울 가동 1", "x": "127.1", "y": "37.5"},
        {"id": "12", "place_name": "나공원", "road_address_name": "", "address_name": "서울 나동 2", "x": "127.2", "y": "37.6"}]}
    res = client.post("/api/places", json={"query": " 가역 "})
    assert res.json() == {"error": None, "places": [
        {"id": "11", "name": "가역", "address": "서울 가로 1", "lat": 37.5, "lng": 127.1},
        {"id": "12", "name": "나공원", "address": "서울 나동 2", "lat": 37.6, "lng": 127.2}]}
    assert res.headers["cache-control"] == "no-store"
    assert fake.calls[0][1]["query"] == "가역"


def test_places_none(fake):
    fake.body = {"documents": []}
    assert client.post("/api/places", json={"query": "없는곳"}).json() == {"places": [], "error": "none"}


def test_blank_or_long_query_is_not_sent(fake):
    assert client.post("/api/places", json={"query": "   "}).json()["error"] == "none"
    assert client.post("/api/places", json={"query": ""}).status_code == 422
    assert client.post("/api/places", json={"query": "가" * 101}).status_code == 422
    assert fake.calls == []


# ── 경로를 우리 모양으로 바꾸기 ──
def test_route_shape(fake):
    # 총 1500초 = 5호선 342 + 환승 316 + 경의중앙선 630 + 나머지 212(앞뒤 걷기)
    fake.body = ok((1500, [LINE5, walk(316), GYEONGUI]))
    assert directions() == {"error": None, "directions": [{
        "total_min": 25, "outer_walk_min": 4,
        "legs": [
            {"kind": "subway", "lines": ["5호선"], "express_only": False,
             "board": "장한평", "alight": "왕십리(성동구청)", "ride_min": 6},
            {"kind": "subway", "lines": ["경의중앙선"], "express_only": True,
             "board": "왕십리", "alight": "이촌", "ride_min": 11}],
        "transfers": [{"walk_min": 5}]}]}
    assert len(fake.calls) == 1                      # 한 번 찾을 때 딱 한 번만 부른다
    assert fake.calls[0][1] == {"start_x": A["lng"], "start_y": A["lat"], "end_x": B["lng"], "end_y": B["lat"]}


def test_bus_with_many_lines_and_no_transfer(fake):
    bus = ride("BUS", 600, ["가정류장", "나정류장"], ("370", "간선"), ("721", "간선"), ("370", "간선"))
    fake.body = ok((600, [bus]))
    route = directions()["directions"][0]
    assert route["legs"][0]["kind"] == "bus" and route["legs"][0]["lines"] == ["370", "721"]
    assert route["transfers"] == [] and route["outer_walk_min"] == 0


def test_transfer_without_walk_step(fake):
    first = ride("BUS", 600, ["가", "나"], ("1", "간선"))
    same = ride("BUS", 600, ["나", "다"], ("2", "간선"))      # 내린 곳에서 바로 탐
    other = ride("BUS", 600, ["라", "다"], ("2", "간선"))     # 다른 곳에서 타는데 걷기 정보가 없음
    fake.body = ok((1500, [first, same]), (1500, [first, other]))
    a, b = directions()["directions"]
    assert (a["transfers"][0]["walk_min"], a["outer_walk_min"]) == (0, 5)
    assert (b["transfers"][0]["walk_min"], b["outer_walk_min"]) == (None, None)   # 추측하지 않는다


def test_walk_steps_at_both_ends_are_not_transfers(fake):
    fake.body = ok((1000, [walk(100), LINE5, walk(200)]))
    route = directions()["directions"][0]
    assert route["transfers"] == [] and route["outer_walk_min"] == 11   # (1000 − 342)초


def test_walk_only_route_is_dropped(fake):
    fake.body = ok((300, [walk(300)]))
    assert directions() == {"directions": [], "error": "none"}


# ── 실패 안내 ──
@pytest.mark.parametrize("status, kind", [
    ("NO_RESULTS", "none"), ("STARTNODES_NULL", "none"), ("ENDNODES_NULL", "none"),
    ("EQUAL_POINTS", "same"), ("INVALID_REQUEST", "failed")])
def test_status(fake, status, kind):
    fake.body = {"status": status}
    assert directions() == {"directions": [], "error": kind}


def test_same_place_does_not_use_quota(fake):
    assert directions(A, {"lat": A["lat"] + 0.00001, "lng": A["lng"]})["error"] == "same"
    assert fake.calls == []


@pytest.mark.parametrize("status, body, kind", [
    (400, {"code": -10, "msg": "API limit has been exceeded."}, "limit"),
    (400, {"code": -2, "msg": "bad"}, "failed"),
    (401, {"errorType": "AccessDeniedError", "message": f"wrong appKey({KEY}) format"}, "failed"),
    (200, {"이상한": "모양"}, "failed")])
def test_errors(fake, status, body, kind):
    fake.status, fake.body = status, body
    assert directions() == {"directions": [], "error": kind}
    assert len(fake.calls) == 1   # 실패해도 다시 부르지 않는다


def test_no_key(fake, monkeypatch):
    monkeypatch.delenv("KAKAO_REST_API_KEY")
    assert directions()["error"] == "failed" and fake.calls == []


def test_logs_hide_key_query_and_location(fake, capsys, caplog):
    caplog.set_level("DEBUG")
    fake.error = requests.ConnectTimeout(f"https://dapi.kakao.com/?query={HOME}&start_x={A['lng']} {KEY}")
    client.post("/api/places", json={"query": HOME})
    directions()
    fake.error, fake.status, fake.body = None, 401, {"message": f"wrong appKey({KEY}) format"}
    client.post("/api/places", json={"query": HOME})
    out = capsys.readouterr()
    logs = out.out + out.err + caplog.text
    assert "길찾기 실패: failed" in logs
    for secret in (KEY, HOME, str(A["lat"]), str(A["lng"])):
        assert secret not in logs
