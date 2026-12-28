# 실시간 위치 → 도착 시각으로 바꾸는 규칙(subway.py)을 확인하는 테스트.
# 진짜 API 대신 가짜 열차를 넣어 주므로, 키나 인터넷이 없어도 된다.

import threading
import time
from datetime import datetime, timedelta

import pytest
import requests
from fastapi.testclient import TestClient

import config
import main
import subway
import timetable
from calculator import build_plans
from routes import ROUTES

NOW = datetime(2026, 12, 22, 20, 0, tzinfo=subway.KST)


def ride(updn, start, *stops):
    """가짜 열차 시간표. start에 출발해서, (역, 출발하고 몇 분 뒤)를 차례로 지난다"""
    h, m = map(int, start.split(":"))
    return {"updn": updn, "stops": {name: (h * 60 + m + after) * 60 for name, after in stops}}


UP = [("군자", 20), ("장한평", 22), ("답십리", 24), ("왕십리", 28), ("청구", 34), ("방화", 80)]
LINE5 = {
    "5000": ride("0", "19:40", ("마천", 0), ("오금", 6), ("강동", 12), *UP),       # 장한평 20:02, 왕십리 20:08
    "5002": ride("0", "19:50", ("하남검단산", 0), ("고덕", 8), ("강동", 12), *UP),   # 장한평 20:12, 왕십리 20:18
    "5004": ride("0", "19:55", ("하남검단산", 0), ("고덕", 8), ("군자", 20)),        # 군자까지만 간다
    "5001": ride("1", "19:30", ("방화", 0), ("왕십리", 28), ("장한평", 34), ("군자", 36), ("강동", 44), ("고덕", 48), ("하남검단산", 57)),
    "5003": ride("1", "19:40", ("방화", 0), ("왕십리", 28), ("장한평", 34), ("군자", 36), ("강동", 44), ("오금", 50), ("마천", 57)),
}
# 용문에서 19:00에 떠나 20:11에 왕십리, 20:25에 이촌에 온다
GYEONGUI = {"5142": ride("0", "19:00", ("용문", 0), ("망우", 60), ("회기", 66), ("왕십리", 71), ("응봉", 73), ("이촌", 85), ("문산", 160))}


@pytest.fixture(autouse=True)
def clean_start(monkeypatch):
    """매번 캐시를 비우고, 시간표는 위의 가짜(LINE5, GYEONGUI)로 바꾼다."""
    subway._cache.clear()
    monkeypatch.setattr(timetable, "line_trains", lambda line, now: {"5호선": LINE5, "경의중앙선": GYEONGUI}.get(line, {}))


def train(station, status="1", end="방화", updn="0", at="20:00:00", no="5000"):
    """실시간 위치에 보이는 가짜 열차 하나"""
    return {"trainNo": no, "statnNm": station, "statnTnm": end, "trainSttus": status,
            "updnLine": updn, "recptnDt": f"2026-12-22 {at}"}


def line5(monkeypatch, *trains, board="장한평", alight="왕십리", now=NOW):
    """가짜 열차들을 넣고, 실시간으로 계산한 열차를 {번호: 타는 역까지 남은 분}으로 돌려준다."""
    subway._cache.clear()
    monkeypatch.setattr(subway, "fetch_positions", lambda line: list(trains))
    found = subway.arrivals({"line": "5호선", "board": board, "alight": alight}, now, subway.get_positions("5호선"))
    return {x["train_no"]: (x["at"] - now).total_seconds() / 60 for x in found if x["status"] == "live"}


def test_line5_uses_own_timetable_gap(monkeypatch):
    # 이 열차의 시간표에서 군자 → 장한평은 2분. 도착 = 2분, 출발 = −1분, 전역출발 = +1분
    assert line5(monkeypatch, train("군자(능동)", "1")) == {"5000": 2}
    assert line5(monkeypatch, train("군자(능동)", "2")) == {"5000": 1}
    assert line5(monkeypatch, train("군자(능동)", "3")) == {"5000": 3}


def test_line5_delay_and_alight(monkeypatch):
    # 20:05에 군자 도착. 시간표는 20:00 → 5분 지연. 장한평 20:07, 왕십리 20:13
    now = NOW + timedelta(minutes=5)
    line5(monkeypatch, train("군자", at="20:05:00"), now=now)
    x = next(x for x in subway.line_arrivals("5호선", "장한평", "왕십리", now, subway.get_positions("5호선")) if x["train_no"] == "5000")
    assert (x["at"], x["alight_at"], x["delay_min"], x["stops_away"]) == (
        NOW + timedelta(minutes=7), NOW + timedelta(minutes=13), 5, 1)


def test_line5_finds_direction_and_branch(monkeypatch):
    trains = [train("군자", no="5000"), train("고덕", no="5002", at="19:58:00"),
              train("왕십리", no="5001", end="하남검단산", updn="1", at="19:58:00"),
              train("왕십리", no="5003", end="마천", updn="1", at="20:08:00")]

    def who(board, alight):
        return set(line5(monkeypatch, *trains, board=board, alight=alight, now=NOW + timedelta(minutes=8)))
    assert who("장한평", "왕십리") == {"5000", "5002"}   # 상행: 두 갈래에서 오는 열차 모두
    assert who("왕십리", "장한평") == {"5001", "5003"}   # 하행: 갈라지기 전이라 모두
    assert who("왕십리", "고덕") == {"5001"}             # 하남 쪽으로 가는 열차만
    assert who("왕십리", "오금") == {"5003"}             # 마천 쪽으로 가는 열차만
    assert who("오금", "왕십리") == {"5000"}
    assert who("장한평(테스트)", "군자(능동)") == {"5001", "5003"}   # 괄호가 붙어도 같은 역


def test_line5_skips_trains_we_cannot_take(monkeypatch):
    assert line5(monkeypatch, train("고덕", no="5004", end="군자(능동)", at="20:03:00")) == {}   # 장한평 전에 끝남
    assert line5(monkeypatch, train("군자", no="5000", end="답십리")) == {}   # 왕십리 전에 끝나도록 바뀜
    assert line5(monkeypatch, train("군자", no="5999")) == {}                # 시간표에 없는 열차
    assert line5(monkeypatch, train("군자", no="5000", updn="1")) == {}      # 번호는 같은데 방향이 다름
    assert line5(monkeypatch, train("방화", no="5000")) == {}   # 80분 뒤에 갈 역에 벌써 있음 → 믿지 않는다


def test_line5_wrong_branch_is_skipped(monkeypatch):
    # 5000은 마천에서 온 열차다. 하남 쪽 고덕에 있다고 나오면 위치나 번호가 틀린 것이라 믿지 않는다
    assert line5(monkeypatch, train("오금", no="5000", at="19:46:00")) == {"5000": 2}   # 맞는 갈래면 나온다
    assert line5(monkeypatch, train("고덕", no="5000", at="19:48:00")) == {}
    assert line5(monkeypatch, train("오금", no="5002", at="19:58:00")) == {}             # 반대도 같다
    # 시간표 시각으로 대신 넣지도 않는다 (이미 출발한 열차라서)
    assert "5000" not in {x["train_no"] for x in subway.line_arrivals("5호선", "장한평", "왕십리", NOW, subway.get_positions("5호선"))}


def test_line5_other_last_station_is_skipped(monkeypatch):
    def who(end, alight):
        return set(line5(monkeypatch, train("군자", no="5000", end=end), alight=alight))
    # 시간표는 방화행. 더 일찍 끝나도, 내리는 역까지 가면 나오고 못 가면 빠진다
    assert who("왕십리", "왕십리") == {"5000"}
    assert who("왕십리", "청구") == set()
    # 시간표에서 지나지 않는 역이 종착역이면, 어디로 가는지 몰라서 뺀다
    assert who("하남검단산", "왕십리") == set()
    # 시간표에서 군자까지만 가는 5004가 방화행으로 나오면, 군자 뒤의 시각을 몰라서 뺀다
    assert line5(monkeypatch, train("군자", no="5004", end="방화", at="20:15:00")) == {}


def test_line5_already_passed(monkeypatch):
    # 장한평을 지난 열차는 "몇 분 전에 지났는지"가 음수로 나온다 (장한평 → 답십리 2분)
    assert line5(monkeypatch, train("장한평", "2")) == {"5000": -1}
    assert line5(monkeypatch, train("답십리", "3")) == {"5000": -1}   # 답십리로 가는 중
    assert line5(monkeypatch, train("답십리", "1")) == {"5000": -2}
    assert line5(monkeypatch, train("답십리", "2")) == {"5000": -3}   # 답십리도 떠남


def test_past_plan_stays_until_gyeongui_leaves(monkeypatch):
    def plans(hhmm, line5_train, gyeongui_train):
        subway._cache.clear()
        monkeypatch.setattr(subway, "fetch_positions",
                            lambda line: [line5_train if line == "5호선" else gyeongui_train])
        now = datetime.strptime(f"2026-12-22 {hhmm}", "%Y-%m-%d %H:%M").replace(tzinfo=subway.KST)
        options = [leg["options"][0] for leg in ROUTES[0]["legs"]]
        return build_plans(now, ROUTES[0], [subway.arrivals(o, now, subway.get_positions(o["line"])) for o in options])

    # 20:00 5호선은 답십리(장한평을 19:58에 지남), 경의중앙선은 망우(20:11 왕십리 도착 예상)
    r = plans("20:00", train("답십리"), train("망우", end="문산", no="5142"))
    assert r["past"]["leave_at"] == "19:53" and r["past"]["legs"][0]["board_at"] == "19:58", r
    assert r["past"]["legs"][1]["board_at"] == "20:11" and r["upcoming"] == [], r

    # 20:11 경의중앙선이 왕십리에 서 있음 → 아직 남아 있다 (5호선은 청구까지 감)
    r = plans("20:11", train("청구", at="20:10:00"), train("왕십리", "1", end="문산", at="20:11:00", no="5142"))
    assert r["past"]["leave_at"] == "19:53", r

    # 20:12 경의중앙선이 왕십리를 떠남 → 이제 사라진다
    r = plans("20:12", train("청구", at="20:10:00"), train("왕십리", "2", end="문산", at="20:12:00", no="5142"))
    assert r["past"] is None, r


def test_line5_waiting_at_first_station(monkeypatch):
    # 19:40에 떠났어야 하는데 20:00에도 아직 마천에 서 있다 → 지금부터 센다 (마천 → 장한평 22분)
    assert line5(monkeypatch, train("마천", at="19:35:00")) == {"5000": 22}
    # 아직 떠날 시각(19:50)이 아니면 → 실시간이 아니라 시간표로 본다
    before = NOW - timedelta(minutes=15)
    assert line5(monkeypatch, train("하남검단산", no="5002", at="19:44:00"), now=before) == {}
    [x] = [x for x in subway.line_arrivals("5호선", "장한평", "왕십리", before, subway.get_positions("5호선")) if x["train_no"] == "5002"]
    assert (x["at"], x["status"], x["delay_min"]) == (NOW + timedelta(minutes=12), "timetable", None)


def test_error_log_hides_key(monkeypatch, capsys):
    # requests의 오류 글과 서울시의 오류 글에 인증키가 있어도, 로그와 응답에 나오지 않아야 한다
    client = TestClient(main.app)
    monkeypatch.setattr(subway, "API_KEY", "SECRET_KEY")

    def broken(url, timeout):
        raise requests.ConnectionError(f"failed: {url}")
    for fake, reason in ((broken, "ConnectionError"),
                         (answer({"status": 500, "code": "INFO-100", "message": "SECRET_KEY"}), "INFO-100"),
                         (answer({"code": "SECRET_KEY"}), "모르는 응답")):
        subway._cache.clear()
        monkeypatch.setattr(subway.requests, "get", fake)
        res = client.get("/api/plans")
        out = capsys.readouterr()
        assert reason in out.out
        assert "SECRET_KEY" not in out.out + out.err + res.text


def answer(body):
    """서울시 API가 body를 돌려주는 척하는 함수. 오류여도 HTTP 상태는 200이다"""
    class Response:
        status_code = 200

        def json(self):
            if body is None:
                raise requests.JSONDecodeError("not json", "", 0)
            return body
    return lambda url, timeout: Response()


def test_reads_result_codes(monkeypatch):
    # 실제로 받은 모양 그대로: 정상은 errorMessage 안에, 그 밖은 맨 바깥에 코드가 있다
    monkeypatch.setattr(subway, "API_KEY", "key")

    def fetch(body):
        monkeypatch.setattr(subway.requests, "get", answer(body))
        return subway.fetch_positions("5호선")
    assert fetch({"errorMessage": {"code": "INFO-000"}, "realtimePositionList": ["열차"]}) == ["열차"]
    assert fetch({"status": 500, "code": "INFO-200", "message": "해당하는 데이터가 없습니다."}) == []   # 운행 중인 열차가 없음

    for body, pause in (({"code": "ERROR-500"}, config.PAUSE_SHORT_SEC), (None, config.PAUSE_SHORT_SEC),
                        ({"code": "ERROR-337"}, config.PAUSE_LONG_SEC),   # 공식 표에 없는 코드
                        ({"code": "INFO-100"}, config.PAUSE_LONG_SEC), ({}, config.PAUSE_LONG_SEC),
                        ({"errorMessage": {"code": "INFO-000"}}, config.PAUSE_LONG_SEC)):   # 정상이라는데 목록이 없음
        with pytest.raises(subway.LiveError) as e:
            fetch(body)
        assert e.value.pause_sec == pause, body


def test_cache_shares_one_call(monkeypatch):
    calls = []

    def slow_fetch(line):
        calls.append(line)
        time.sleep(0.05)   # API가 느린 척
        return []
    monkeypatch.setattr(subway, "fetch_positions", slow_fetch)

    # 10명이 동시에 열어도 API는 한 번만 부른다
    people = [threading.Thread(target=subway.get_positions, args=("5호선",)) for _ in range(10)]
    for p in people:
        p.start()
    for p in people:
        p.join()
    assert calls == ["5호선"]

    # 노선이 다르면 따로 부른다
    subway.get_positions("경의중앙선")
    assert calls == ["5호선", "경의중앙선"]

    # 저장 시간이 지나면 다시 부른다
    monkeypatch.setattr(config, "POSITION_CACHE_SEC", 0)
    subway.get_positions("5호선")
    assert len(calls) == 3


@pytest.mark.parametrize("error, pause", [
    (subway.LiveError("ConnectTimeout", config.PAUSE_SHORT_SEC), 60),
    (subway.LiveError("ERROR-337", config.PAUSE_LONG_SEC), 1800),
    (KeyError("trainNo"), 60),   # 응답 모양이 갑자기 바뀐 경우
])
def test_rests_after_failure_then_recovers(monkeypatch, error, pause):
    clock = [1000.0]
    calls = []
    works = {"경의중앙선"}

    def fetch(line):
        calls.append(line)
        if line not in works:
            raise error
        return []
    monkeypatch.setattr(subway.time, "monotonic", lambda: clock[0])
    monkeypatch.setattr(subway, "fetch_positions", fetch)

    assert subway.get_positions("5호선") is None
    clock[0] += pause - 1
    works.add("5호선")
    assert subway.get_positions("5호선") is None and calls == ["5호선"]   # 쉬는 동안에는 부르지 않는다
    assert subway.get_positions("경의중앙선") == []                       # 다른 노선은 쉬지 않는다
    clock[0] += 1
    assert subway.get_positions("5호선") == [] and calls.count("5호선") == 2   # 다 쉬면 다시 불러서 성공


def test_same_train_twice_keeps_latest(monkeypatch):
    # 12-26에 실제로 받은 모양: 앞 역의 옛 기록이 남아 같은 번호가 두 번 온다. 순서가 바뀌어도 최근 것만 쓴다
    old, new = train("강동", at="19:52:00"), train("군자", "0")
    for rows in ([old, new], [new, old]):
        assert line5(monkeypatch, *rows) == {"5000": 2}
        assert subway.get_positions("5호선") == [new]

    # 경의중앙선도 같다
    subway._cache.clear()
    old, new = train("망우", end="문산", at="19:55:00", no="5142"), train("회기", end="문산", at="20:02:00", no="5142")
    monkeypatch.setattr(subway, "fetch_positions", lambda line: [new, old])
    [g] = subway.line_arrivals("경의중앙선", "왕십리", "이촌", NOW, subway.get_positions("경의중앙선"))
    assert g["station"] == "회기"


def test_line5_without_live(monkeypatch):
    # 실시간을 못 받으면(None) 이미 출발했을 열차도 시간표 시각으로 넣는다. 지연은 0분이 아니라 모름
    found = {x["train_no"]: x for x in subway.line_arrivals("5호선", "장한평", "왕십리", NOW, None)}
    assert found.keys() == {"5000", "5002"}
    x = found["5000"]
    assert (x["at"], x["alight_at"]) == (NOW + timedelta(minutes=2), NOW + timedelta(minutes=8))
    assert (x["status"], x["delay_min"], x["station"], x["stops_away"]) == ("no_live", None, None, None)
    assert subway.average_delay(list(found.values())) is None
    # 받았는데 비어 있으면(운행 중인 열차가 없음) 지금처럼 뺀다
    assert subway.line_arrivals("5호선", "장한평", "왕십리", NOW, []) == []
    # 아직 출발 전인 열차는 실시간과 상관없이 "timetable", 종착역에 닿을 시각이 지난 열차는 뺀다
    early, late = NOW - timedelta(minutes=15), NOW + timedelta(minutes=65)
    status = {x["train_no"]: x["status"] for x in subway.line_arrivals("5호선", "장한평", "왕십리", early, None)}
    assert status == {"5000": "no_live", "5002": "timetable"}
    assert [x["train_no"] for x in subway.line_arrivals("5호선", "장한평", "왕십리", late, None)] == ["5002"]


def test_api_pace(monkeypatch):
    # 한 시간 뒤에 5호선, 그 17분 뒤에 경의중앙선이 온다고 하자
    line5_at = datetime.now(subway.KST).replace(second=0, microsecond=0) + timedelta(minutes=60)
    line5_train = {"at": line5_at, "alight_at": line5_at + timedelta(minutes=6), "station": "군자", "stops_away": None,
                   "train_no": "5000", "status": "live", "delay_min": None, "gone": False}
    gyeongui = {**line5_train, "at": line5_at + timedelta(minutes=17), "train_no": "5142"}
    monkeypatch.setattr(subway, "line_arrivals", lambda line, board, alight, now, live, express_only, via: [line5_train if line == "5호선" else gyeongui])
    client = TestClient(main.app)

    def leave_at(query):
        return client.get("/api/plans" + query).json()["upcoming"][0]["leave_at"]

    def expected(walk):   # 여유 1분 + 도보
        return (line5_at - timedelta(minutes=1 + walk)).strftime("%H:%M")

    # 걸음 속도 → 역까지 걷는 시간(보통 4분)
    for pace, walk in ((5, 2), (8, 3), (10, 4), (12, 5), (20, 8)):
        assert leave_at(f"?pace={pace}") == expected(walk), pace
    assert leave_at("") == expected(4)   # 값이 없으면 보통(10)

    # 5~20을 벗어나거나 숫자가 아니면 막는다
    for bad in ("4", "21", "0", "-5", "abc", "10.5", ""):
        assert client.get(f"/api/plans?pace={bad}").status_code == 422, bad


def test_api_sends_rules(monkeypatch):
    # 화면이 등급 기준과 막대 범위를 config.py에서 받아 쓰는지. 오류일 때도 보낸다
    transfer_range = {"min": 6, "max": 13}   # 느린 걸음: 갈아타러 걷기 6분 ~ 6 + 기다림 상한 7
    rules = {"tight_under_min": config.TIGHT_UNDER_MIN, "relaxed_from_min": config.RELAXED_FROM_MIN}
    monkeypatch.setattr(subway, "fetch_positions", lambda line: [])
    r = TestClient(main.app).get("/api/plans?pace=12").json()
    assert (r["error"], r["levels"], r["transfer_range"]) == (False, rules, transfer_range)

    def fail(*args):
        raise ValueError
    monkeypatch.setattr(subway, "line_arrivals", fail)
    r = TestClient(main.app).get("/api/plans?pace=12").json()
    assert (r["error"], r["levels"], r["transfer_range"]) == (True, rules, transfer_range)


def test_api_route(monkeypatch):
    monkeypatch.setattr(subway, "fetch_positions", lambda line: [])
    client = TestClient(main.app)
    assert client.get("/api/routes").json()[0] == {"id": "janghanpyeong-ichon", "from": "장한평", "to": "이촌"}

    # route가 없으면 지금 경로를 쓴다. 없는 id면 404
    without = client.get("/api/plans").json()
    assert client.get("/api/plans?route=janghanpyeong-ichon&pace=10").json() == without
    assert client.get("/api/plans?route=nowhere").status_code == 404


def test_every_leg_has_trains_in_same_shape(monkeypatch):
    # 노선이 달라도 결과 모양이 같아야 한다. 버스가 들어간 경로는 test_bus_route.py에서 진짜 시간표로 확인한다
    trains = [train("군자(능동)"), train("망우", end="문산", no="5142")]
    monkeypatch.setattr(subway, "fetch_positions", lambda line: trains)
    keys = {"at", "alight_at", "train_no", "status", "delay_min", "station", "stops_away", "gone"}
    for option in main.subway_options(ROUTES[0]):
        found = subway.arrivals(option, NOW, subway.get_positions(option["line"]))
        assert found and all(x.keys() == keys for x in found), option


def test_unknown_leg_is_refused(monkeypatch):
    # 시간표가 없는 노선이나 역이면, 또는 갈아타야 하는 구간이면 분명한 오류를 낸다
    monkeypatch.setattr(subway, "fetch_positions", lambda line: [])
    for line, board, alight in (("2호선", "왕십리", "성수"), ("경의중앙선", "이촌", "왕십리"), ("5호선", "장한평", "없는역"),
                                ("5호선", "장한평", "장한평"), ("5호선", "고덕", "오금")):   # 고덕 → 오금: 강동에서 갈아타야 함
        with pytest.raises(ValueError, match="구간입니다"):
            subway.arrivals({"line": line, "board": board, "alight": alight}, NOW, subway.get_positions("5호선"))
