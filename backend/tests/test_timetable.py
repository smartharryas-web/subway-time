# 시간표와 실시간을 합치는 규칙을 확인하는 테스트. 인터넷 없이 된다.

from datetime import date, datetime, timedelta

import pytest
from fastapi.testclient import TestClient

import main
import config
import subway
import timetable
import update_timetable
import update_timetable
from rail_stations import RAIL_STATIONS
from update_timetable import make_line, make_rail_line

NOW = datetime(2026, 12, 22, 20, 0, tzinfo=subway.KST)


def after(minutes):
    return NOW + timedelta(minutes=minutes)


# 가짜 경의중앙선 열차: 용문 19:20 출발 → 구리 20:05 도착, 5분 정차 → 회기 20:22 → 왕십리 20:30 → 응봉 통과 → 이촌 20:44 → 문산
def ride(start_min=-40):
    stops = {name: 20 * 3600 + (start_min + m) * 60 for name, m in
             (("용문", 0), ("구리", 45), ("회기", 62), ("왕십리", 70), ("응봉", 72), ("이촌", 84), ("문산", 160))}
    stay = {"용문": 0, "구리": 300, "회기": 30, "왕십리": 30, "이촌": 30, "문산": 0}
    return {"updn": "0", "stops": stops, "leaves": {n: stops[n] + s for n, s in stay.items()}, "passes": {"응봉"}}


@pytest.fixture
def gyeongui(monkeypatch):
    """시간표와 실시간 열차를 넣고 결과를 돌려주는 함수"""
    def run(planned, *trains, now=NOW, board="왕십리", alight="이촌"):
        subway._cache.clear()
        monkeypatch.setattr(timetable, "line_trains", lambda line, now: planned)
        monkeypatch.setattr(subway, "fetch_positions", lambda line: list(trains))
        return subway.arrivals({"line": "경의중앙선", "board": board, "alight": alight}, now, subway.get_positions("경의중앙선"))
    return run


def train(no, station, status="1", at="20:00:00", updn="0"):
    return {"trainNo": no, "statnNm": station, "statnTnm": "문산", "trainSttus": status,
            "updnLine": updn, "recptnDt": f"2026-12-22 {at}"}


def test_running_late_train_shows_delay(gyeongui):
    # 20:28에 회기 도착. 시간표는 20:22 → 6분 늦음 → 왕십리 20:36, 이촌 20:50
    [g] = gyeongui({"5142": ride()}, train("5142", "회기", at="20:28:00"), now=after(28))
    assert (g["at"], g["alight_at"], g["status"], g["delay_min"]) == (after(36), after(50), "live", 6)
    assert (g["station"], g["stops_away"]) == ("회기", 1)
    assert subway.average_delay([g]) == 6


def test_long_stop_saves_time(gyeongui):
    # 구리에서 5분 서기로 한 열차가 6분 늦게 옴 → 30초만 서고 떠나 4분 30초를 줄인다 → 왕십리에는 1분 30초 늦는다
    late = train("5142", "구리", at="20:11:00")
    [g] = gyeongui({"5142": ride()}, late, now=after(11))
    assert g["at"] == after(31.5) and g["alight_at"] == after(45.5)
    # 어느 역에서 타든 같다. 오래 서는 구리에서 탈 때는, 구리에 온 시각이라서 아직 6분 늦다
    [g] = gyeongui({"5142": ride()}, late, now=after(11), board="구리", alight="회기")
    assert (g["at"], g["alight_at"], g["delay_min"]) == (after(11), after(23.5), 6)


def test_train_never_leaves_before_timetable(gyeongui):
    # 회기에 2분 일찍 와도 시간표 시각까지 기다린다. 많이 줄일 수 있어도 시간표보다 빨라지지는 않는다
    for t in (train("5142", "회기", at="20:20:00"), train("5142", "구리", at="20:07:00")):
        [g] = gyeongui({"5142": ride()}, t, now=after(21))
        assert (g["at"], g["alight_at"], g["delay_min"]) == (after(30), after(44), 0)


def test_not_started_and_not_seen(gyeongui):
    got = gyeongui({"1": ride(50), "2": ride(), "3": ride(-71)})
    # 1: 아직 출발 전 / 2: 출발했어야 하는데 안 보임 / 3: 이미 지나갔을 시각이라 버림
    assert [(x["train_no"], x["at"], x["status"]) for x in got] == [("2", after(30), "unknown"), ("1", after(120), "timetable")]
    assert subway.average_delay(got) is None


def test_train_that_left_is_marked(gyeongui):
    # 왕십리를 떠난 열차는 "떠남"으로 표시해서 계획과 평균 지연에 쓰지 않는다. 시간표 때문에 다시 나타나지도 않는다
    for t, gone in ((train("5142", "왕십리", at="20:36:00"), False), (train("5142", "왕십리", "2", at="20:37:00"), True),
                    (train("5142", "이촌", at="20:50:00"), True)):
        [g] = gyeongui({"5142": ride()}, t, now=after(37))
        assert g["gone"] is gone and subway.average_delay([g]) == (None if gone else 6)


def test_express_does_not_stop(gyeongui):
    # 응봉은 지나치는 역이다. 거기서 타거나 내릴 수 없지만, 응봉을 지나는 위치는 계산에 쓴다
    for board, alight in (("왕십리", "응봉"), ("응봉", "이촌")):
        with pytest.raises(ValueError, match="구간입니다"):
            gyeongui({"5142": ride()}, board=board, alight=alight)
    [g] = gyeongui({"5142": ride()}, train("5142", "응봉", "0", at="20:35:00"), now=after(35), board="왕십리")
    assert g["alight_at"] == after(47) and g["gone"]


def test_train_not_in_timetable_is_skipped(gyeongui):
    # 시간표에 없는 번호(12-22의 7121 같은 열차)는 5호선처럼 뺀다
    found = gyeongui({"5142": ride(50)}, train("7121", "회기"))
    assert [x["train_no"] for x in found] == ["5142"]


def test_line5_mix(monkeypatch):
    def ride(start_min):   # start_min분에 마천을 떠나, 군자는 20분 뒤, 장한평은 22분 뒤, 왕십리는 28분 뒤
        return {"updn": "0", "stops": {name: 20 * 3600 + (start_min + m) * 60
                                       for name, m in (("마천", 0), ("군자", 20), ("장한평", 22), ("왕십리", 28))}}
    subway._cache.clear()
    monkeypatch.setattr(subway, "fetch_positions", lambda line: [
        {**train("5100", "군자(능동)"), "statnTnm": "왕십리"}, {**train("5102", "마천"), "statnTnm": "왕십리"}])
    monkeypatch.setattr(timetable, "line_trains", lambda line, now: {
        "5100": ride(-22),   # 실시간으로 보임. 시간표보다 2분 늦음
        "5102": ride(11),    # 마천에서 대기 중 → 시간표 시각까지 기다린다
        "5104": ride(38),    # 아직 출발 전 → 시간표
        "5106": ride(-17),   # 이미 떠났어야 하는데 안 보임 → 뺀다
    })
    found = subway.line_arrivals("5호선", "장한평", "왕십리", NOW, subway.get_positions("5호선"))
    assert [(x["at"], x["status"], x["delay_min"]) for x in found] == [
        (after(2), "live", 2), (after(33), "timetable", None), (after(60), "timetable", None)]


def test_time_after_midnight():
    assert timetable.to_sec("05:33:40") == timetable.to_sec("053340") == 20020
    assert timetable.to_sec("001000") == 87000                      # 0시 10분 = 24시 10분
    half_past = datetime(2026, 12, 24, 0, 30, tzinfo=subway.KST)
    assert timetable.service_day(half_past) == date(2026, 12, 23)   # 새벽은 아직 어제 운행
    assert timetable.at(date(2026, 12, 23), 87000) == datetime(2026, 12, 24, 0, 10, tzinfo=subway.KST)


def test_saved_file_and_day_types():
    # 저장된 파일이 정상인지, 평일/토요일/공휴일에 맞는 시간표를 고르는지
    weekday, saturday, christmas = (datetime(2026, 12, d, 12, tzinfo=subway.KST) for d in (23, 26, 25))
    data = timetable.load()
    for day, tag in ((weekday, "1"), (saturday, "2"), (christmas, "3")):
        assert timetable.line_trains("5호선", day).keys() == {t[0] for t in data["lines"]["5호선"]["days"][tag]}
    assert len(timetable.line_trains("5호선", weekday)) > 400
    assert timetable.line_trains("신분당선", weekday) == {}   # 아직 받지 않은 노선
    # 경의중앙선은 토요일에도 휴일 시간표를 쓴다
    holiday = {t[0] for t in data["lines"]["경의중앙선"]["days"]["3"]}
    assert timetable.line_trains("경의중앙선", saturday).keys() == timetable.line_trains("경의중앙선", christmas).keys() == holiday
    assert len(timetable.line_trains("경의중앙선", weekday)) > 200


def rows(no, inout, *stops):
    """시간표 API 응답 흉내. stops = (역, 도착, 출발)"""
    return [{"TRAIN_NO": no, "INOUT_TAG": inout, "STATION_NM": name, "ARRIVETIME": come, "LEFTTIME": go,
             "SUBWAYSNAME": stops[0][0], "SUBWAYENAME": stops[-1][0], "EXPRESS_YN": "G"} for name, come, go in stops]


def test_make_line_groups_by_train():
    a = rows("5001", "2", ("방화", "00:00:00", "23:58:00"), ("화곡", "24:01:00", "24:01:30"), ("강동", "24:05:00", "00:00:00"))
    b = rows("5003", "2", ("화곡", "00:00:00", "05:30:00"), ("강동", "05:34:00", "00:00:00"))   # 중간 역에서 출발
    empty = rows("5901", "2", ("방화", "00:00:00", "05:00:00"), ("강동", "05:06:00", "00:00:00"))   # 화곡을 건너뜀 → 회송
    made = make_line("4호선", {"1": [*reversed(a), *b, *empty]})   # 역 순서가 뒤섞여 와도 시각 순서로 맞춘다
    assert made["routes"] == [["화곡", "강동"], ["방화", "화곡", "강동"]]
    assert made["days"]["1"] == [["5003", "1", 0, [19800, 20040]], ["5001", "1", 1, [86280, 86460, 86700]]]

    # 4호선 번호 앞의 K는 뗀다. 시각이 없는 빈 줄은 버린다. 떼었을 때 번호가 겹치면 멈춘다
    k = rows("K4310", "1", ("안산", "24:00:00", "07:32:30"), ("금정", "07:55:00", "00:00:00"))
    blank = {**k[0], "STATION_NM": "오이도", "ARRIVETIME": "00:00:00", "LEFTTIME": "24:00:00"}
    more = rows("4002", "1", ("안산", "00:00:00", "08:00:00"), ("금정", "08:20:00", "08:20:30"), ("이촌", "08:50:00", "00:00:00"))
    assert [t[0] for t in make_line("4호선", {"1": [*k, blank, *more]})["days"]["1"]] == ["4310", "4002"]
    with pytest.raises(RuntimeError, match="겹치는"):
        make_line("4호선", {"1": [*k, *rows("4310", "1", ("안산", "00:00:00", "09:00:00"), ("금정", "09:20:00", "00:00:00")), *more]})

    # 3호선은 K가 번호 뒤에 붙는다. 예) 시간표 3257K = 실시간 3257. 이것도 겹치면 멈춘다
    back = rows("3257K", "2", ("대화", "00:00:00", "07:00:00"), ("삼송", "07:10:00", "07:10:30"), ("오금", "08:20:00", "00:00:00"))
    assert [t[0] for t in make_line("3호선", {"1": back})["days"]["1"]] == ["3257"]
    with pytest.raises(RuntimeError, match="겹치는"):
        make_line("3호선", {"1": [*back, *({**r, "TRAIN_NO": "3257"} for r in back)]})

    with pytest.raises(RuntimeError, match="역 순서"):   # 마지막 역이 빠진 채로 왔다
        make_line("4호선", {"1": a[:-1]})


def test_make_line_express_without_passing_rows():
    # 9호선: 번호 앞에 C(일반)와 E(급행), 방향 숫자는 다른 노선과 반대. 급행이 지나치는 역은 줄이 없다
    slow = rows("C9002", "1", ("염창", "00:00:00", "06:00:00"), ("신목동", "06:02:00", "06:02:30"),
                ("선유도", "06:03:30", "06:06:30"), ("당산", "06:07:30", "00:00:00"))   # 달리는 시간 2분, 1분, 1분
    fast = rows("E9602", "1", ("염창", "00:00:00", "06:01:00"), ("당산", "06:05:00", "00:00:00"))
    more = rows("E9604", "1", ("염창", "00:00:00", "07:01:00"), ("당산", "07:05:00", "07:05:30"), ("여의도", "07:08:00", "00:00:00"))
    longer = rows("C9004", "1", ("당산", "00:00:00", "07:20:00"), ("국회의사당", "07:22:00", "07:22:30"), ("여의도", "07:24:00", "00:00:00"))
    made = make_line("9호선", {"1": [*slow, *fast, *more, *rows("C9006", "1", ("염창", "00:00:00", "08:00:00"), ("신목동", "08:02:00", "08:02:30"),
                     ("선유도", "08:03:30", "08:04:00"), ("당산", "08:05:00", "08:05:30"), ("국회의사당", "08:07:30", "08:08:00"),
                     ("여의도", "08:09:30", "00:00:00")), *longer]})
    trains = {t[0]: t for t in made["days"]["1"]}
    assert all(t[1] == "1" for t in trains.values())
    # 4분을 2:1:1로 나눈다 → 신목동은 2분 뒤, 선유도는 3분 뒤. 서지 않으니 None
    assert (trains["9602"][3], trains["9602"][4]) == ([21660, 21780, 21840, 21900], [0, None, None, 0])
    assert made["routes"][trains["9604"][2]] == ["염창", "신목동", "선유도", "당산", "국회의사당", "여의도"]
    assert trains["9002"][4] == [0, 30, 180, 0]   # 선유도에서 3분 서서 급행을 먼저 보낸다


def test_make_line_express_with_half_empty_rows():
    # 1호선: 번호 앞의 K와 S를 떼고 네 자리로 맞춘다. 급행이 지나치는 역은 도착과 출발 중 한 칸에만 시각이 있다
    fast = [{**r, "EXPRESS_YN": "D"} for r in rows("K1002", "1", ("부천", "00:00:00", "05:35:00"), ("구일", "00:00:00", "05:42:00"),
            ("구로", "05:44:00", "00:00:00"), ("신도림", "05:46:00", "05:46:30"), ("용산", "05:59:00", "00:00:00"))]
    slow = [{**r, "EXPRESS_YN": "G"} for r in rows("S118", "2", ("신도림", "00:00:00", "23:55:00"), ("구로", "23:59:30", "24:00:00"),
            ("구일", "24:02:00", "24:02:30"), ("부천", "24:10:00", "00:00:00"))]
    blank = {**slow[0], "STATION_NM": "용산", "ARRIVETIME": "00:00:00", "LEFTTIME": "24:00:00"}   # 급행이 아니면 빈 줄이다
    made = make_line("1호선", {"1": [*fast, blank, *slow]})
    a, b = made["days"]["1"]
    assert (a[0], a[1], a[3], a[4]) == ("1002", "0", [20100, 20520, 20640, 20760, 21540], [0, None, None, 30, 0])
    assert (b[0], b[1], b[4]) == ("0118", "1", [0, 30, 30, 0])
    with pytest.raises(RuntimeError, match="겹치는"):   # K118과 S118이 같이 있으면 멈춘다
        make_line("1호선", {"1": [*slow, *({**r, "TRAIN_NO": "K118"} for r in slow)]})


def rail_rows(no, *stops, day="8", line="경의중앙선"):
    """철도공단 시간표 응답 흉내. stops = (역, 도착, 출발)"""
    code = {name: c for c, name in RAIL_STATIONS[line]["stations"].items()}
    return [{"trnNo": no, "dayCd": day, "stinCd": code[name], "arvTm": come, "dptTm": go} for name, come, go in stops]


def test_make_rail_line():
    a = rail_rows("K5002", ("회기", None, "235600"), ("청량리", "235900", "000000"), ("왕십리", None, "000330"), ("응봉", "000600", None))
    made = make_rail_line("경의중앙선", {"1": a[::-1]})   # 역 순서가 뒤섞여 와도 맞춘다. 왕십리는 도착 시각이 없으니 서지 않는 역
    assert made == {"routes": [["회기", "청량리", "왕십리", "응봉"]],
                    "days": {"1": [["5002", "0", 0, [86160, 86340, 86610, 86760], [0, 60, None, 0]]]}}
    with pytest.raises(RuntimeError, match="역 순서"):   # 중간 역이 빠진 채로 왔다
        make_rail_line("경의중앙선", {"1": [a[0], a[2], a[3]]})
    # 금릉이라고 잘못 적힌 줄은 곡산으로 고친다
    fixed = make_rail_line("경의중앙선", {"1": rail_rows("K2201", ("백마", None, "053600"), ("금릉", "053800", "053830"), ("대곡", "054100", None))})
    assert fixed["routes"] == [["백마", "곡산", "대곡"]]


# ── 저장된 진짜 5호선 시간표로 확인 (실시간 열차는 없다고 하자 → 아직 출발하지 않은 열차만 나온다)
def fake_day(monkeypatch, hhmm, *failed, day=23):
    """진짜 시간표로 그 시각의 /api/plans를 부른다. failed 노선은 실시간을 못 받고, 나머지는 운행 중인 열차가 없다고 하자"""
    def fetch(line):
        if line in failed:
            raise subway.LiveError("ERROR-500", 60)
        return []
    subway._cache.clear()
    monkeypatch.setattr(subway, "fetch_positions", fetch)
    now = datetime.fromisoformat(f"2026-12-{day:02} {hhmm}").replace(tzinfo=subway.KST)
    monkeypatch.setattr(main, "datetime", type("Clock", (), {"now": staticmethod(lambda tz: now)}))
    r = TestClient(main.app).get("/api/plans").json()
    assert r["error"] is False
    return r


def test_one_line_fails(monkeypatch):
    # 5호선만 실패 → 5호선만 시간표. 경의중앙선은 받은 대로 "안 보임(unknown)"이다
    r = fake_day(monkeypatch, "18:00", "5호선")
    assert r["live_failed"] == ["5호선"]
    first, second = r["upcoming"][0]["legs"]
    assert (first["status"], first["delay_min"], second["status"]) == ("no_live", None, "unknown")

    # 경의중앙선만 실패
    r = fake_day(monkeypatch, "18:00", "경의중앙선")
    assert r["live_failed"] == ["경의중앙선"]
    assert {p["legs"][1]["status"] for p in r["upcoming"]} == {"no_live", "timetable"}
    assert all(p["legs"][0]["status"] == "timetable" for p in r["upcoming"])   # 5호선은 안 보이는 열차를 뺀 그대로
    assert [d["delay_min"] for d in r["delays"]] == [None, None]


def test_both_lines_fail(monkeypatch):
    r = fake_day(monkeypatch, "18:00", "5호선", "경의중앙선")
    assert r["live_failed"] == ["5호선", "경의중앙선"] and r["past"]
    legs = [leg for p in r["upcoming"] for leg in p["legs"]]
    assert {leg["status"] for leg in legs} == {"no_live", "timetable"}
    assert all(leg["delay_min"] is None for leg in legs) and [d["delay_min"] for d in r["delays"]] == [None, None]


def test_before_dawn(monkeypatch):
    # 운행이 끝난 새벽: 열차가 없다고 받든, 실시간을 못 받든 빈 목록이다. 끝난 열차가 되살아나면 안 된다
    ok, failed = fake_day(monkeypatch, "03:00", day=24), fake_day(monkeypatch, "03:00", "5호선", "경의중앙선", day=24)
    for r in (ok, failed):
        assert (r["past"], r["upcoming"]) == (None, [])
    assert (ok["live_failed"], failed["live_failed"]) == ([], ["5호선", "경의중앙선"])


def real(monkeypatch, board, alight, day, hhmm, line="5호선"):
    subway._cache.clear()
    monkeypatch.setattr(subway, "fetch_positions", lambda line: [])
    now = datetime.fromisoformat(f"2026-12-{day:02} {hhmm}").replace(tzinfo=subway.KST)
    return subway.arrivals({"line": line, "board": board, "alight": alight}, now, subway.get_positions(line))


@pytest.mark.parametrize("board, alight, minutes", [
    ("장한평", "왕십리", (5, 7)), ("왕십리", "장한평", (5, 7)),
    ("장한평", "하남검단산", (25, 40)), ("하남검단산", "장한평", (25, 40)),
    ("장한평", "마천", (20, 35)), ("마천", "장한평", (20, 35)),
])
def test_real_line5_rides(monkeypatch, board, alight, minutes):
    for day in (23, 26, 25):   # 평일, 토요일, 공휴일
        found = real(monkeypatch, board, alight, day, "04:30")
        assert len(found) > 60
        for x in found:
            ride = (x["alight_at"] - x["at"]).total_seconds() / 60
            assert minutes[0] <= ride <= minutes[1], (x["train_no"], ride)


def test_real_line5_branches_do_not_mix(monkeypatch):
    hanam = {x["train_no"] for x in real(monkeypatch, "장한평", "하남검단산", 23, "04:30")}
    macheon = {x["train_no"] for x in real(monkeypatch, "장한평", "마천", 23, "04:30")}
    both = {x["train_no"] for x in real(monkeypatch, "장한평", "강동", 23, "04:30")}
    assert not hanam & macheon and hanam | macheon < both   # 상일동까지만 가는 열차 등이 더 있다


def test_real_line5_last_train(monkeypatch):
    # 평일(12-23) 막차. 자정이 넘으면 날짜가 다음 날(24일)이 된다
    trains = timetable.line_trains("5호선", datetime(2026, 12, 23, 12, tzinfo=subway.KST))
    for board, alight in (("장한평", "왕십리"), ("왕십리", "장한평"), ("장한평", "마천"), ("장한평", "하남검단산")):
        last = real(monkeypatch, board, alight, 23, "20:00")[-1]
        expected = max(t["stops"][board] for t in trains.values()
                       if t["stops"].get(board, 10**9) < t["stops"].get(alight, 0))
        assert last["at"] == timetable.at(date(2026, 12, 23), expected) and last["alight_at"] > last["at"]
        assert last["at"].date() == date(2026, 12, 24)
        # 막차가 떠난 뒤 새벽에는 아무것도 없다. 첫차는 새벽 4시부터 보인다
        assert real(monkeypatch, board, alight, 24, "03:30") == []
        assert real(monkeypatch, board, alight, 24, "04:00")[0]["at"].hour in (5, 6)


# ── 저장된 진짜 경의중앙선 시간표로 확인
@pytest.mark.parametrize("board, alight, minutes", [
    ("왕십리", "이촌", (10, 18)), ("이촌", "왕십리", (10, 18)),   # 보통 13분. 서빙고에서 5분 서는 열차는 18분
    ("청량리", "왕십리", (3, 10)), ("왕십리", "청량리", (3, 5)),
    ("서울역", "가좌", (8, 12)), ("가좌", "서울(경의중앙선)", (8, 12)),   # 서울역 갈래. 실시간의 이름 "서울"도 같은 역
    ("문산", "임진강", (9, 12)), ("임진강", "문산", (9, 12)), ("용문", "지평", (5, 10)), ("용산", "공덕", (5, 11)),
])
def test_real_gyeongui_rides(monkeypatch, board, alight, minutes):
    few = {"임진강", "지평"} & {board, alight}
    for day in (23, 26, 25):   # 평일, 토요일, 공휴일
        found = real(monkeypatch, board, alight, day, "04:30", "경의중앙선")
        assert len(found) >= (2 if few else 18)
        for x in found:
            ride_min = (x["alight_at"] - x["at"]).total_seconds() / 60
            assert minutes[0] <= ride_min <= minutes[1], (x["train_no"], ride_min)


def test_real_gyeongui_branch_and_short_trains(monkeypatch):
    def who(board, alight):
        return {x["train_no"] for x in real(monkeypatch, board, alight, 23, "04:30", "경의중앙선")}
    # 가좌에서 서울역 쪽과 용산 쪽으로 갈라진다. 두 갈래 사이는 한 번에 갈 수 없다
    seoul, yongsan = who("수색", "서울역"), who("수색", "용산")
    assert seoul and yongsan and not seoul & yongsan and seoul | yongsan <= who("수색", "가좌")
    with pytest.raises(ValueError, match="구간입니다"):
        who("서울역", "용산")
    # 용산과 덕소에서 끝나는 열차는 그 뒤의 역으로 갈 때 나오지 않는다
    to_yongsan, to_gongdeok = who("왕십리", "용산"), who("왕십리", "공덕")
    assert to_gongdeok < to_yongsan and "5166" in to_yongsan - to_gongdeok
    assert who("왕십리", "용문") < who("왕십리", "덕소")
    # 급행 5852는 왕십리에 서고 응봉은 지나친다
    assert "5852" in who("왕십리", "이촌") and "5852" not in who("응봉", "이촌") | who("왕십리", "응봉")


def test_real_gyeongui_last_train(monkeypatch):
    # 자정이 넘으면 다음 날 날짜가 되고, 막차가 떠난 새벽에는 아무것도 없다
    last = real(monkeypatch, "왕십리", "이촌", 23, "20:00", "경의중앙선")[-1]
    assert (last["train_no"], last["at"].strftime("%m-%d %H:%M:%S")) == ("5168", "12-24 00:12:30")
    assert real(monkeypatch, "왕십리", "이촌", 24, "03:30", "경의중앙선") == []


# ── 저장된 진짜 4호선 시간표로 확인. 총신대입구는 실시간에 "총신대입구(이수)"로 나온다
def test_real_line4(monkeypatch):
    for board, alight in (("이촌", "총신대입구(이수)"), ("총신대입구(이수)", "이촌")):
        for day in (23, 26, 25):   # 평일, 토요일, 공휴일
            found = real(monkeypatch, board, alight, day, "04:30", "4호선")
            assert len(found) > 150
            assert all(5 <= (x["alight_at"] - x["at"]).total_seconds() / 60 <= 8 for x in found)


def test_real_line4_last_stations(monkeypatch):
    def who(board, alight):
        return {x["train_no"] for x in real(monkeypatch, board, alight, 23, "04:30", "4호선")}
    # 사당행은 이촌에서 타면 총신대입구까지는 가지만, 남태령부터는 못 간다. 오이도행은 끝까지 간다
    isu, sadang, namtae, oido = (who("이촌", x) for x in ("총신대입구", "사당", "남태령", "오이도"))
    assert isu == sadang and oido < namtae < sadang and len(sadang - namtae) > 80
    # 반대로 총신대입구에서 타면, 진접까지 가는 열차는 불암산까지 가는 열차의 일부다
    jinjeop, buram = who("총신대입구", "진접"), who("총신대입구", "불암산")
    assert jinjeop < buram < who("총신대입구", "이촌") and len(buram - jinjeop) > 80


def test_line4_live_train(monkeypatch):
    # 12-26 22:28에 실제로 받은 모양. 시간표 번호는 K4677이고, 역 이름에 괄호가 붙어 있다
    live = {"trainNo": "4677", "statnNm": "총신대입구(이수)", "statnTnm": "오이도", "trainSttus": "1",
            "updnLine": "1", "recptnDt": "2026-12-26 22:27:44"}
    now = datetime(2026, 12, 26, 22, 28, tzinfo=subway.KST)
    [x] = [x for x in subway.arrivals({"line": "4호선", "board": "이촌", "alight": "총신대입구"}, now, [live]) if x["status"] == "live"]
    assert x["alight_at"] == datetime(2026, 12, 26, 22, 27, 44, tzinfo=subway.KST) and x["gone"]


# ── 저장된 진짜 3호선, 7호선, 8호선 시간표로 확인
def test_every_line_has_a_timetable():
    # 계산한다고 적은 노선과 시간표를 저장한 노선이 같아야 한다. 열차 번호는 실시간처럼 숫자만 남는다
    lines = timetable.load()["lines"]
    assert lines.keys() == config.LINES.keys()
    assert all(t[0].isdigit() for line in lines.values() for day in line["days"].values() for t in day)


@pytest.mark.parametrize("line, board, alight, low, high", [
    ("3호선", "경복궁", "고속터미널", 20, 25), ("7호선", "고속터미널", "이수", 3, 6), ("8호선", "잠실", "천호(풍납토성)", 4, 8)])
def test_real_new_lines(monkeypatch, line, board, alight, low, high):
    for a, b in ((board, alight), (alight, board)):
        for day in (23, 26, 25):   # 평일, 토요일, 공휴일
            found = real(monkeypatch, a, b, day, "04:30", line)
            assert len(found) > 110
            assert all(low <= (x["alight_at"] - x["at"]).total_seconds() / 60 <= high for x in found)


def test_line7_isu_live_name():
    # 7호선 이수역은 실시간에 4호선 역 이름인 "총신대입구(이수)"로 나온다 (12-28에 받은 모양)
    ride = next(t for t in timetable.line_trains("7호선", datetime(2026, 12, 28, 18, tzinfo=subway.KST)).items()
                if t[1]["updn"] == "1" and {"고속터미널", "이수", "석남"} <= t[1]["stops"].keys() and t[1]["stops"]["이수"] > 17 * 3600)
    came = timetable.at(datetime(2026, 12, 28).date(), ride[1]["stops"]["이수"])
    live = {"trainNo": ride[0], "statnNm": "총신대입구(이수)", "statnTnm": "석남", "trainSttus": "1",
            "updnLine": "1", "recptnDt": came.strftime("%Y-%m-%d %H:%M:%S")}
    [x] = [x for x in subway.line_arrivals("7호선", "이수", "석남", came, [live]) if x["status"] == "live"]
    assert (x["train_no"], x["station"], x["stops_away"], x["at"]) == (ride[0], "이수", 0, came)
    assert subway.rename_live("4호선", live) == live   # 4호선에서는 바꾸지 않는다


def test_line8_train_waiting_for_its_run():
    # 12-28 17:31에 8240번은 암사에 서 있었고 종착역도 "암사"였다. 18:09에 모란에서 떠날 열차라, 시간표대로 넣는다
    live = {"trainNo": "8240", "statnNm": "암사", "statnTnm": "암사", "trainSttus": "1",
            "updnLine": "0", "recptnDt": "2026-12-28 17:31:12"}
    now = datetime(2026, 12, 28, 17, 32, tzinfo=subway.KST)
    [x] = [x for x in subway.line_arrivals("8호선", "잠실", "별내", now, [live]) if x["train_no"] == "8240"]
    assert x["status"] == "timetable"


# ── 저장된 진짜 9호선 시간표로 확인 (급행)
def test_real_line9_express_does_not_stop(monkeypatch):
    trains = timetable.line_trains("9호선", datetime(2026, 12, 23, 12, tzinfo=subway.KST))
    express = {no for no, t in trains.items() if t["passes"]}
    assert len(express) > 200 and all("선유도" in trains[no]["passes"] for no in express if "선유도" in trains[no]["stops"])
    for a, b in (("선유도", "여의도"), ("여의도", "선유도")):
        found = {x["train_no"] for x in real(monkeypatch, a, b, 23, "04:30", "9호선")}
        assert len(found) > 100 and not found & express   # 급행이 서지 않는 역에서 타거나 내리면 급행이 나오지 않는다
    found = {x["train_no"] for x in real(monkeypatch, "당산", "여의도", 23, "04:30", "9호선")}
    assert found & express and found - express
    now = datetime(2026, 12, 23, 4, 30, tzinfo=subway.KST)
    only = {x["train_no"] for x in subway.line_arrivals("9호선", "당산", "여의도", now, [], express_only=True)}
    assert only == found & express


def test_line9_express_at_station_it_passes():
    # 급행이 서지 않는 등촌에 있다고 나와도 목록에서 사라지지 않는다. 지나가는 시각은 어림값이라 지연을 구할 때만 쓴다
    now = datetime(2026, 12, 28, 18, tzinfo=subway.KST)
    no, ride = next((no, t) for no, t in timetable.line_trains("9호선", now).items()
                    if t["updn"] == "1" and "등촌" in t["passes"] and "당산" in t["stops"] and t["stops"]["등촌"] > 18 * 3600)
    came = timetable.at(now.date(), ride["stops"]["등촌"]) + timedelta(minutes=2)
    live = {"trainNo": no, "statnNm": "등촌", "statnTnm": "중앙보훈병원", "trainSttus": "1",
            "updnLine": "1", "recptnDt": came.strftime("%Y-%m-%d %H:%M:%S")}
    [x] = [x for x in subway.line_arrivals("9호선", "당산", "여의도", came, [live]) if x["status"] == "live"]
    assert (x["train_no"], x["station"], x["delay_min"], x["gone"]) == (no, "등촌", 2, False)
    assert x["at"] == timetable.at(now.date(), ride["stops"]["당산"]) + timedelta(minutes=2)


# ── 저장된 진짜 1호선 시간표로 확인 (갈래와 급행)
def test_real_line1_branches(monkeypatch):
    trains = timetable.line_trains("1호선", datetime(2026, 12, 23, 12, tzinfo=subway.KST))

    def who(board, alight):
        return {x["train_no"] for x in real(monkeypatch, board, alight, 23, "04:30", "1호선")}
    ends = {b: {list(trains[no]["stops"])[-1] for no in who("구로", b)} for b in ("인천", "수원", "신창", "서동탄", "광명")}
    assert ends["인천"] == {"인천"} and ends["신창"] == {"신창"} and ends["서동탄"] == {"서동탄"} and ends["광명"] == {"광명"}
    assert "인천" not in ends["수원"] and "광명" not in ends["수원"]   # 다른 갈래로 가는 열차가 섞이지 않는다
    assert who("구로", "신창") < who("구로", "수원") and not who("구로", "인천") & who("구로", "수원")
    with pytest.raises(ValueError):   # 인천과 수원 사이는 갈아타야 한다
        real(monkeypatch, "인천", "수원", 23, "04:30", "1호선")


def test_real_line1_express(monkeypatch):
    trains = timetable.line_trains("1호선", datetime(2026, 12, 23, 12, tzinfo=subway.KST))
    express = {no for no, t in trains.items() if t["passes"]}
    skip = {no for no in express if "도화" in trains[no]["passes"]}   # 도화를 지나치는 급행
    dohwa = {x["train_no"] for x in real(monkeypatch, "도화", "구로", 23, "04:30", "1호선")}
    bupyeong = {x["train_no"] for x in real(monkeypatch, "부평", "용산", 23, "04:30", "1호선")}
    assert len(dohwa) > 100 and skip and not dohwa & skip and bupyeong & express and bupyeong - express


def test_line1_jije_live_name():
    # 실시간의 "지제"는 시간표의 "평택지제"다 (12-28에 받은 모양)
    now = datetime(2026, 12, 28, 18, tzinfo=subway.KST)
    ride = timetable.line_trains("1호선", now)["0676"]["stops"]
    came = timetable.at(now.date(), ride["평택지제"]) + timedelta(minutes=1)
    live = {"trainNo": "0676", "statnNm": "지제", "statnTnm": "광운대", "trainSttus": "1", "updnLine": "0",
            "recptnDt": came.strftime("%Y-%m-%d %H:%M:%S")}
    [x] = [x for x in subway.line_arrivals("1호선", "수원", "안양", came, [live]) if x["status"] == "live"]
    assert (x["train_no"], x["station"]) == ("0676", "평택지제")


def test_download_continues_where_it_stopped(monkeypatch, tmp_path):
    # 중간에 실패하면, 다시 실행할 때 못 받은 것부터 받는다
    monkeypatch.setattr(update_timetable, "RAW_DIR", tmp_path)
    monkeypatch.setattr(update_timetable, "PAUSE_SEC", 0)
    calls = []
    wrong_name = {}

    def fake_api(service, *args):
        calls.append(args)
        if service == "SearchSTNBySubwayLineInfo":
            return [{"STATION_CD": "1", "STATION_NM": "가역"}, {"STATION_CD": "2", "STATION_NM": "나역"}]
        if len(calls) == 6:
            raise RuntimeError("서울시 API 응답 한도 초과")
        name = {"1": "가역", "2": "나역"}[args[0]]
        return [{"LINE_NUM": "05호선", "STATION_NM": wrong_name.get(args[0], name)}]
    monkeypatch.setattr(update_timetable, "call_seoul", fake_api)

    with pytest.raises(RuntimeError, match="한도 초과"):
        update_timetable.fetch_line("5호선")
    days = update_timetable.fetch_line("5호선")
    assert [len(days[tag]) for tag in "123"] == [4, 4, 4]   # 역 2개 × 방향 2개
    assert len(calls) == 1 + 12 + 1   # 역 목록 1번 + 시간표 12번 + 실패한 1번. 받은 것은 다시 부르지 않았다

    # 역 코드로 받은 시간표가 다른 역의 것이면 멈춘다
    for f in tmp_path.glob("*_2_*"):
        f.unlink()
    wrong_name["2"] = "다른역"
    with pytest.raises(RuntimeError, match="나역이어야"):
        update_timetable.fetch_line("5호선")


# ── 저장된 진짜 6호선 시간표로 확인 (응암에서 한 바퀴 돌고, 번호가 바뀐다)
LOOP6 = ["응암", "역촌", "불광", "독바위", "연신내", "구산", "응암", "새절", "증산", "디지털미디어시티", "월드컵경기장",
         "마포구청", "망원", "합정", "상수", "광흥창", "대흥", "공덕"]


def line6(board, alight, now, live=(), via=None):
    if via is None:
        start = LOOP6.index(board)
        via = LOOP6[start + 1:LOOP6.index(alight, start + 1)]
    return subway.line_arrivals("6호선", board, alight, now, live if live is None else list(live), via=via)


def test_line6_uses_second_eungam():
    # 6205번: 응암 16:22:30 → 역촌 → … → 응암 16:35:00 → 새절 16:36:50. 새절로 갈 때는 두 번째 응암에서 탄다
    now = datetime(2026, 12, 28, 16, 0, tzinfo=subway.KST)
    [x] = [x for x in line6("응암", "새절", now, via=[]) if x["train_no"] == "6205"]
    assert (f"{x['at']:%H:%M:%S}", f"{x['alight_at']:%H:%M:%S}") == ("16:35:00", "16:36:50")
    [x] = [x for x in line6("응암", "역촌", now) if x["train_no"] == "6205"]
    assert (f"{x['at']:%H:%M:%S}", f"{x['alight_at']:%H:%M:%S}") == ("16:22:30", "16:24:10")


@pytest.mark.parametrize("board, alight, low, high", [("역촌", "응암", 9, 12), ("연신내", "공덕", 24, 26), ("응암", "새절", 1, 3)])
def test_line6_ride_time(board, alight, low, high):
    found = line6(board, alight, datetime(2026, 12, 28, 6, 30, tzinfo=subway.KST), via=[] if alight == "새절" else None)
    assert len(found) > 100
    assert all(low <= (x["alight_at"] - x["at"]).total_seconds() / 60 <= high for x in found)


def test_line6_loop_is_one_way():
    # 역촌에서 응암으로 바로 가는 열차는 없다 (한 방향으로만 돈다)
    with pytest.raises(ValueError):
        line6("역촌", "응암", datetime(2026, 12, 28, 12, tzinfo=subway.KST), via=[])


def test_line6_number_changes_at_eungam():
    # 6240번이 응암에서 6251번이 되어 계속 달린다 (12-28에 본 열차). 1분 늦으면 불광에도 그만큼 늦는다
    now = datetime(2026, 12, 28, 18, 50, tzinfo=subway.KST)
    trains = timetable.line_trains("6호선", now)
    due = timetable.at(now.date(), trains["6240"]["stops"]["새절"])
    came = due + timedelta(minutes=1)
    live = {"trainNo": "6240", "statnNm": "새절(신사)", "statnTnm": "응암순환(상선)", "trainSttus": "1",
            "updnLine": "0", "recptnDt": came.strftime("%Y-%m-%d %H:%M:%S")}
    via = ["응암", "역촌"]
    [x] = [x for x in line6("새절", "불광", came, [live], via) if x["status"] == "live"]
    bulgwang = timetable.at(now.date(), trains["6251"]["stops"]["불광"])
    assert (x["train_no"], x["delay_min"], x["alight_at"]) == ("6240", 1, bulgwang + timedelta(minutes=1))
    # 응암에서 역촌으로 가려고 기다리는 사람에게도, 아직 6240번인 이 열차의 지연이 보인다
    [x] = [x for x in line6("응암", "역촌", came, [live]) if x["status"] == "live"]
    assert (x["train_no"], x["delay_min"], x["stops_away"]) == ("6251", 1, 1)
    # 번호가 이미 바뀌었으면 바뀐 번호의 위치를 쓰고, 같은 열차를 두 번 적지 않는다
    new = {**live, "trainNo": "6251", "statnNm": "역촌", "statnTnm": "신내", "updnLine": "1",
           "recptnDt": "2026-12-28 18:54:00"}
    later = datetime(2026, 12, 28, 18, 54, tzinfo=subway.KST)
    old = {**live, "statnNm": "응암(하선-종착)", "recptnDt": "2026-12-28 18:51:24"}
    found = [x["train_no"] for x in line6("응암", "역촌", later, [old, new])]
    assert found.count("6251") == 1


def test_line6_real_end_is_not_joined():
    # 막차 6341번은 한 바퀴 돌고 응암에서 정말 끝난다. 새절까지 간다고 하면 안 된다
    now = datetime(2026, 12, 28, 23, 30, tzinfo=subway.KST)
    assert "after" not in timetable.line_trains("6호선", now)["6341"]
    assert "6341" in {x["train_no"] for x in line6("연신내", "응암", now)}
    assert "6341" not in {x["train_no"] for x in line6("연신내", "새절", now)}
    # 6030번은 다음 번호가 2분 뒤에 떠나서 이어지는지 확실하지 않다 → 불광까지 간다고 하지 않는다
    early = datetime(2026, 12, 28, 6, 30, tzinfo=subway.KST)
    assert "6030" in {x["train_no"] for x in line6("새절", "응암", early, via=[])}
    assert "6030" not in {x["train_no"] for x in line6("새절", "불광", early, via=["응암", "역촌"])}


# ── 저장된 진짜 2호선 시간표로 확인 (성수에서 번호가 바뀌는 순환선과 두 지선)
def line2(board, alight, via, now, live=()):
    return subway.line_arrivals("2호선", board, alight, now, live if live is None else list(live), via=via)


def live2(no, station, came, updn, status="1", end="성수종착"):
    return {"trainNo": no, "statnNm": station, "statnTnm": end, "trainSttus": status, "updnLine": updn,
            "recptnDt": came.strftime("%Y-%m-%d %H:%M:%S")}


@pytest.mark.parametrize("board, via, alight, high", [
    ("건대입구", ["성수"], "뚝섬", 6), ("뚝섬", ["성수"], "건대입구", 6), ("강남", [], "역삼", 3), ("역삼", [], "강남", 3),
    ("왕십리", ["한양대", "뚝섬", "성수"], "건대입구", 11), ("건대입구", ["성수", "뚝섬", "한양대"], "왕십리", 11),
    ("신설동", ["용두", "신답", "용답"], "성수", 10), ("까치산", ["신정네거리", "양천구청", "도림천"], "신도림", 12)])
def test_line2_goes_the_near_way(board, via, alight, high):
    # 먼 쪽으로 도는 열차가 섞이면 한 시간 넘게 걸리는 것이 나온다
    for day in (26, 27, 28):   # 토요일, 일요일, 월요일
        found = line2(board, alight, via, datetime(2026, 12, day, 5, 0, tzinfo=subway.KST))
        assert len(found) > 90
        assert all(1 <= (x["alight_at"] - x["at"]).total_seconds() / 60 <= high for x in found)


def test_line2_long_way_only_if_asked():
    # 지나는 역을 먼 쪽으로 적어 보내면 먼 쪽 열차가 나온다. 방향은 지나는 역만으로 정한다
    with pytest.raises(ValueError):
        line2("강남", "역삼", None, datetime(2026, 12, 28, 12, tzinfo=subway.KST))
    with pytest.raises(ValueError):
        line2("강남", "역삼", ["교대"], datetime(2026, 12, 28, 12, tzinfo=subway.KST))


def test_line2_number_changes_at_seongsu():
    # 12-28에 본 열차: 실시간 3338번(시간표 2338번)이 성수에서 2392번이 되어 계속 달렸다
    now = datetime(2026, 12, 28, 18, 50, tzinfo=subway.KST)
    trains = timetable.line_trains("2호선", now)
    assert trains["2338"]["after"][0] == "2392"
    came = timetable.at(now.date(), trains["2338"]["stops"]["한양대"]) + timedelta(minutes=5)
    live = live2("3338", "한양대", came, "0")
    # 2392번은 한 바퀴 돌아 다시 왕십리에 오니 두 대가 나온다. 먼저 오는 것을 본다
    x = [x for x in line2("왕십리", "건대입구", ["한양대", "뚝섬", "성수"], came, [live]) if x["status"] == "live"][0]
    late = x["alight_at"] - timetable.at(now.date(), trains["2392"]["stops"]["건대입구"])
    assert x["train_no"] == "2338" and x["gone"] and late == timedelta(minutes=5, seconds=20)   # 시간표로는 60초, 실제로는 80초쯤 선다
    [x] = [x for x in line2("성수", "건대입구", [], came, [live]) if x["status"] == "live" and not x["gone"]]
    assert (x["train_no"], x["stops_away"], x["gone"]) == ("2392", 2, False)


def test_line2_next_number_already_taken():
    # 12-28 저녁: 2411번이 빠져서 2363번이 2413번이 되어 떠났다. 2365번은 2413번이 될 수 없으니 성수 너머까지는 계산하지 않는다
    now = datetime(2026, 12, 28, 18, 58, tzinfo=subway.KST)
    seen = [live2("2365", "구의", now, "1"), live2("2413", "뚝섬", now, "1")]
    beyond = {x["train_no"] for x in line2("건대입구", "뚝섬", ["성수"], now, seen)}
    assert "2365" not in beyond
    assert "2365" in {x["train_no"] for x in line2("건대입구", "성수", [], now, seen)}   # 성수까지는 계산한다


def test_line2_real_end_at_seongsu():
    # 9:32에 성수에 닿는 2102번 다음에는 떠나는 열차가 없다 → 성수에서 내려야 하는 열차다
    now = datetime(2026, 12, 28, 7, 30, tzinfo=subway.KST)
    trains = timetable.line_trains("2호선", now)
    assert "after" not in trains["2102"]
    assert "2102" in {x["train_no"] for x in line2("왕십리", "성수", ["한양대", "뚝섬"], now)}
    assert "2102" not in {x["train_no"] for x in line2("왕십리", "건대입구", ["한양대", "뚝섬", "성수"], now)}
    # 지선 열차(1…, 5…)는 본선으로 이어지지 않는다
    assert all(no[0] == t["after"][0][0] == "2" for no, t in trains.items() if "after" in t)


def test_line2_branch_live():
    now = datetime(2026, 12, 28, 18, 50, tzinfo=subway.KST)
    trains = timetable.line_trains("2호선", now)
    no = next(no for no, t in trains.items() if no[0] == "1" and t["own"][0] == "신설동" and t["stops"]["신설동"] > 18.8 * 3600)
    came = timetable.at(now.date(), trains[no]["stops"]["용두"]) + timedelta(minutes=1)
    live = live2(no, "용두", came, trains[no]["updn"], end="성수지선")
    [x] = [x for x in line2("신설동", "성수", ["용두", "신답", "용답"], came, [live]) if x["status"] == "live"]
    assert (x["train_no"], x["delay_min"]) == (no, 1)


# ── 철도공단 노선의 역 목록 확인
def test_rail_station_list_must_match(monkeypatch):
    official = [{"STATION_NM": name, "FR_CODE": RAIL_STATIONS["경의중앙선"]["list_no"].get(name, code)}
                for code, name in RAIL_STATIONS["경의중앙선"]["stations"].items()]
    monkeypatch.setattr(update_timetable, "fetch_saved", lambda name, call: official)
    update_timetable.check_names("경의중앙선")
    official[3] = {**official[3], "FR_CODE": "K999"}
    with pytest.raises(RuntimeError, match="역 번호"):
        update_timetable.check_names("경의중앙선")
    official.pop()
    with pytest.raises(RuntimeError, match="역 목록"):
        update_timetable.check_names("경의중앙선")


def test_every_rail_line_is_listed():
    # config.py의 노선과 rail_stations.py의 역 목록이 짝이 맞고, 저장된 시간표도 그 역들로만 되어 있다
    assert set(update_timetable.RAIL_LINES) == set(RAIL_STATIONS)
    for line in update_timetable.RAIL_LINES:
        near = update_timetable.neighbors(line)
        for route in timetable.load()["lines"][line]["routes"]:
            assert {*zip(route, route[1:])} <= near


# ── 저장된 진짜 수인분당선 시간표로 확인
def test_suin_express_does_not_stop(monkeypatch):
    trains = timetable.line_trains("수인분당선", datetime(2026, 12, 28, 12, tzinfo=subway.KST))
    express = {no for no, t in trains.items() if t["passes"]}
    assert len(express) == 22

    def who(board, alight):
        return {x["train_no"] for x in real(monkeypatch, board, alight, 28, "04:30", "수인분당선")}
    for board, alight in (("구성", "정자"), ("정자", "구성"), ("송도", "오이도"), ("오이도", "송도")):
        found = who(board, alight)
        assert len(found) > 60 and not found & express   # 급행이 서지 않는 역에서 타거나 내린다
    assert who("수원", "정자") & express and who("인천", "오이도") & express


def test_suin_and_line4_do_not_mix():
    # 한대앞 ~ 오이도는 4호선과 선로를 같이 쓴다. 12-28에 수인분당선 실시간에 4호선 열차 4677, 4679번이 섞여 왔다
    now = datetime(2026, 12, 28, 20, 45, tzinfo=subway.KST)
    live = [{"trainNo": no, "statnNm": "초지", "statnTnm": "오이도", "trainSttus": "1", "updnLine": "1",
             "recptnDt": "2026-12-28 20:44:56"} for no in ("4677", "4679")]
    suin = {x["train_no"] for x in subway.line_arrivals("수인분당선", "한대앞", "오이도", now, live)}
    line4 = {x["train_no"] for x in subway.line_arrivals("4호선", "한대앞", "오이도", now, [])}
    assert suin and line4 and all(no[0] == "6" for no in suin) and all(no[0] == "4" for no in line4)
