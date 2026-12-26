# 시간표와 실시간을 합치는 규칙을 확인하는 테스트. 인터넷 없이 된다.

from datetime import date, datetime, timedelta

import pytest
from fastapi.testclient import TestClient

import main
import subway
import timetable
import update_timetable
from update_timetable import make_line, make_train

NOW = datetime(2026, 12, 22, 20, 0, tzinfo=subway.KST)


def after(minutes):
    return NOW + timedelta(minutes=minutes)


# 시간표: 20:30에 왕십리에 오는 열차. 용문에서 19:20에 떠났고, 회기에서 왕십리까지 8분
PLAN = {"at": after(30), "start": "용문", "start_at": after(-40), "left": {"회기": 480, "용문": 4200}}


@pytest.fixture
def gyeongui(monkeypatch):
    """시간표와 실시간 열차를 넣고 결과를 돌려주는 함수"""
    def run(planned, *trains, now=NOW):
        subway._cache.clear()
        monkeypatch.setattr(timetable, "gyeongui_today", lambda n: planned)
        monkeypatch.setattr(subway, "fetch_positions", lambda line: list(trains))
        return subway.gyeongui_arrivals(now, subway.get_positions("경의중앙선"))
    return run


def train(no, station, status="1", at="20:00:00", updn="0"):
    return {"trainNo": no, "statnNm": station, "statnTnm": "문산", "trainSttus": status,
            "updnLine": updn, "recptnDt": f"2026-12-22 {at}"}


def test_running_late_train_shows_delay(gyeongui):
    # 20:28에 회기 도착 → 왕십리 20:36. 시간표는 20:30 → 6분 지연
    [g] = gyeongui({"5142": PLAN}, train("5142", "회기", at="20:28:00"), now=after(28))
    assert (g["at"], g["status"], g["delay_min"]) == (after(36), "live", 6)
    assert subway.average_delay([g]) == 6


def test_train_never_comes_before_timetable(gyeongui):
    # 용문에 일찍부터 서 있어도 시간표보다 빨리 오지는 않는다
    plan = {**PLAN, "at": after(90), "start_at": after(20)}
    [g] = gyeongui({"5142": plan}, train("5142", "용문"))
    assert (g["at"], g["status"], g["delay_min"]) == (after(90), "live", 0)


def test_not_started_and_not_seen(gyeongui):
    later = {**PLAN, "at": after(120), "start_at": after(50)}
    got = gyeongui({"1": later, "2": PLAN, "3": {**PLAN, "at": after(-1)}})
    # 1: 아직 출발 전 → 시간표 / 2: 40분 전에 떠났어야 하는데 안 보임 → 확인 안 됨 / 3: 이미 지난 시각 → 뺌
    assert [(g["train_no"], g["status"]) for g in got] == [("2", "unknown"), ("1", "timetable")]
    assert subway.average_delay(got) is None


def test_passed_train_does_not_come_back(gyeongui):
    # 왕십리를 지나 응봉에 있는 열차가 시간표 때문에 다시 나타나면 안 된다
    assert gyeongui({"5142": PLAN}, train("5142", "응봉")) == []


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
    assert timetable.line_trains("2호선", weekday) == {}   # 아직 받지 않은 노선
    holiday = {t["no"] for t in data["gyeongui"]["휴일"]}
    assert timetable.gyeongui_today(saturday).keys() == timetable.gyeongui_today(christmas).keys() == holiday
    assert len(timetable.gyeongui_today(weekday)) > 70


def test_make_train_can_save_long_stop():
    # 구리에서 5분 서 있는 열차: 시간표로는 구리 → 왕십리 20분 30초, 늦으면 270초를 줄일 수 있다
    t = make_train("5098", {"구리": (0, 300), "회기": (780, 810), "응봉": (1410, 1440), "이촌": (2000, 2000)})
    assert t["wangsimni"] == 1230 and t["start"] == "구리"
    assert t["left"] == {"회기": 450, "구리": 960}
    assert make_train("5099", {"이촌": (0, 30), "응봉": (600, 630), "회기": (1200, 1230)}) is None   # 반대 방향


def rows(no, inout, *stops):
    """시간표 API 응답 흉내. stops = (역, 도착, 출발)"""
    return [{"TRAIN_NO": no, "INOUT_TAG": inout, "STATION_NM": name, "ARRIVETIME": come, "LEFTTIME": go,
             "SUBWAYSNAME": stops[0][0], "SUBWAYENAME": stops[-1][0]} for name, come, go in stops]


def test_make_line_groups_by_train():
    a = rows("5001", "2", ("방화", "00:00:00", "23:58:00"), ("화곡", "24:01:00", "24:01:30"), ("강동", "24:05:00", "00:00:00"))
    b = rows("5003", "2", ("화곡", "00:00:00", "05:30:00"), ("강동", "05:34:00", "00:00:00"))   # 중간 역에서 출발
    empty = rows("5901", "2", ("방화", "00:00:00", "05:00:00"), ("강동", "05:06:00", "00:00:00"))   # 화곡을 건너뜀 → 회송
    made = make_line({"1": [*reversed(a), *b, *empty]})   # 역 순서가 뒤섞여 와도 시각 순서로 맞춘다
    assert made["routes"] == [["화곡", "강동"], ["방화", "화곡", "강동"]]
    assert made["days"]["1"] == [["5003", "1", 0, [19800, 20040]], ["5001", "1", 1, [86280, 86460, 86700]]]

    with pytest.raises(RuntimeError, match="역 순서"):   # 마지막 역이 빠진 채로 왔다
        make_line({"1": a[:-1]})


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


def real(monkeypatch, board, alight, day, hhmm):
    subway._cache.clear()
    monkeypatch.setattr(subway, "fetch_positions", lambda line: [])
    now = datetime.fromisoformat(f"2026-12-{day:02} {hhmm}").replace(tzinfo=subway.KST)
    return subway.arrivals({"line": "5호선", "board": board, "alight": alight}, now, subway.get_positions("5호선"))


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
