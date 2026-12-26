# 시간표와 실시간을 합치는 규칙을 확인하는 테스트. 인터넷 없이 된다.

from datetime import date, datetime, timedelta

import pytest

import subway
import timetable
from update_timetable import make_train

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
        return subway.gyeongui_arrivals(now)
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
    monkeypatch.setattr(subway, "fetch_positions", lambda line: [train("5100", "군자(능동)"), train("5102", "마천")])
    subway._cache.clear()
    monkeypatch.setattr(timetable, "line5_today", lambda now: {
        "5100": {"at": after(1), "start": "마천"},          # 실시간으로 보임 → 실시간 2.5분을 쓴다
        "5102": {"at": after(33), "start": "마천"},         # 마천에서 대기 중 → 시간표 시각까지 기다린다
        "5104": {"at": after(60), "start": "하남검단산"},   # 아직 출발 전 → 시간표
        "5106": {"at": after(5), "start": "하남검단산"},    # 이미 떠났어야 하는데 안 보임 → 뺀다
    })
    assert [(x["at"], x["status"]) for x in subway.line5_arrivals(NOW)] == [
        (after(2.5), "live"), (after(33), "live"), (after(60), "timetable")]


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
    assert len(timetable.line5_today(weekday)) == len(data["line5"]["1"]) > 150
    assert timetable.line5_today(saturday).keys() == {t[0] for t in data["line5"]["2"]}
    assert timetable.line5_today(christmas).keys() == {t[0] for t in data["line5"]["3"]}
    holiday = {t["no"] for t in data["gyeongui"]["휴일"]}
    assert timetable.gyeongui_today(saturday).keys() == timetable.gyeongui_today(christmas).keys() == holiday
    assert len(timetable.gyeongui_today(weekday)) > 70


def test_make_train_can_save_long_stop():
    # 구리에서 5분 서 있는 열차: 시간표로는 구리 → 왕십리 20분 30초, 늦으면 270초를 줄일 수 있다
    t = make_train("5098", {"구리": (0, 300), "회기": (780, 810), "응봉": (1410, 1440), "이촌": (2000, 2000)})
    assert t["wangsimni"] == 1230 and t["start"] == "구리"
    assert t["left"] == {"회기": 450, "구리": 960}
    assert make_train("5099", {"이촌": (0, 30), "응봉": (600, 630), "회기": (1200, 1230)}) is None   # 반대 방향
