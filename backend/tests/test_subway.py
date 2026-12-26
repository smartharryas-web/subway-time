# 실시간 위치 → 도착 시각으로 바꾸는 규칙(subway.py)을 확인하는 테스트.
# 진짜 API 대신 가짜 열차를 넣어 주므로, 키나 인터넷이 없어도 된다.

import threading
import time
from datetime import datetime, timedelta

import pytest
from fastapi.testclient import TestClient

import config
import main
import subway
import timetable
from calculator import build_plans

NOW = datetime(2026, 12, 22, 20, 0, tzinfo=subway.KST)


@pytest.fixture(autouse=True)
def clean_start(monkeypatch):
    """매번 캐시와 시간표를 비우고 시작한다. 시간표가 필요한 테스트는 직접 넣는다."""
    subway._cache.clear()
    monkeypatch.setattr(timetable, "line5_today", lambda now: {})
    monkeypatch.setattr(timetable, "gyeongui_today", lambda now: {})


def train(station, status="1", end="방화", updn="0", at="20:00:00"):
    """가짜 5호선 열차 하나"""
    return {"trainNo": "5000", "statnNm": station, "statnTnm": end, "trainSttus": status,
            "updnLine": updn, "recptnDt": f"2026-12-22 {at}"}


def line5(monkeypatch, *trains):
    """가짜 열차들을 넣고, 장한평 도착까지 남은 분을 돌려준다."""
    subway._cache.clear()
    monkeypatch.setattr(subway, "fetch_positions", lambda line: list(trains))
    return [(a - NOW).total_seconds() / 60 for a in subway.line5_arrivals(NOW)]


def test_line5_uses_table_and_status(monkeypatch):
    base = config.LINE5_TO_JANGHANPYEONG["군자"]
    # 역 이름에 괄호가 붙어 와도 알아본다. 도착 = 표 그대로, 출발 = −1분, 전역출발 = +1분
    assert line5(monkeypatch, train("군자(능동)", "1")) == [base]
    assert line5(monkeypatch, train("군자(능동)", "2")) == [base - 1]
    assert line5(monkeypatch, train("군자(능동)", "3")) == [base + 1]


def test_line5_both_branches(monkeypatch):
    # 하남 쪽과 마천 쪽 열차가 모두 잡힌다
    assert len(line5(monkeypatch, train("고덕"), train("오금"))) == 2


def test_line5_skips_trains_we_cannot_take(monkeypatch):
    assert line5(monkeypatch,
                 train("고덕", end="군자(능동)"),            # 장한평 전에 끝남
                 train("고덕", end="마천", updn="1")) == []  # 반대 방향


def test_line5_already_passed(monkeypatch):
    # 장한평을 지난 열차는 "몇 분 전에 지났는지"가 음수로 나온다
    passed = config.LINE5_FROM_JANGHANPYEONG["답십리"]
    assert line5(monkeypatch, train("장한평", "2")) == [-1]
    assert line5(monkeypatch, train("답십리", "3")) == [-passed + 1]   # 답십리로 가는 중
    assert line5(monkeypatch, train("답십리", "1")) == [-passed]
    assert line5(monkeypatch, train("답십리", "2")) == [-passed - 1]   # 답십리도 떠남


def test_past_plan_stays_until_gyeongui_leaves(monkeypatch):
    def plans(hhmm, line5_train, gyeongui_train):
        subway._cache.clear()
        monkeypatch.setattr(subway, "fetch_positions",
                            lambda line: [line5_train if line == "5호선" else gyeongui_train])
        now = datetime.strptime(f"2026-12-22 {hhmm}", "%Y-%m-%d %H:%M").replace(tzinfo=subway.KST)
        return build_plans(now, subway.line5_arrivals(now), subway.gyeongui_arrivals(now))

    # 20:00 5호선은 답십리(장한평을 19:58에 지남), 경의중앙선은 망우(20:11 왕십리 도착 예상)
    r = plans("20:00", train("답십리"), train("망우", end="문산"))
    assert r["past"]["leave_at"] == "19:53" and r["past"]["line5_at_jangpyeong"] == "19:58", r
    assert r["past"]["gyeongui_at_wangsimni"] == "20:11" and r["upcoming"] == [], r

    # 20:11 경의중앙선이 왕십리에 서 있음 → 아직 남아 있다 (5호선은 청구까지 감)
    r = plans("20:11", train("청구", at="20:09:30"), train("왕십리", "1", end="문산", at="20:11:00"))
    assert r["past"]["leave_at"] == "19:53", r

    # 20:12 경의중앙선이 왕십리를 떠남 → 이제 사라진다
    r = plans("20:12", train("청구", at="20:09:30"), train("왕십리", "2", end="문산", at="20:12:00"))
    assert r["past"] is None, r


def test_line5_waiting_at_first_station(monkeypatch):
    # 19:55 정보지만 아직 마천에 서 있다 → 지금(20:00)부터 센다
    assert line5(monkeypatch, train("마천", at="19:55:00")) == [config.LINE5_TO_JANGHANPYEONG["마천"]]


def test_error_log_hides_key(monkeypatch, capsys):
    # 오류 내용에 인증키가 있어도 로그와 응답에 나오지 않아야 한다
    def fail(line):
        raise ConnectionError("http://example/SECRET_KEY/json")
    monkeypatch.setattr(subway, "fetch_positions", fail)
    res = TestClient(main.app).get("/api/plans")
    out = capsys.readouterr()
    assert res.json()["error"] is True
    assert "ConnectionError" in out.out
    assert "SECRET_KEY" not in out.out + out.err + res.text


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


def test_error_is_not_cached(monkeypatch):
    def fail(line):
        raise ConnectionError
    monkeypatch.setattr(subway, "fetch_positions", fail)
    with pytest.raises(ConnectionError):
        subway.get_positions("5호선")
    monkeypatch.setattr(subway, "fetch_positions", lambda line: ["열차"])
    assert subway.get_positions("5호선") == ["열차"]   # 바로 다시 시도해서 성공


def test_api_pace(monkeypatch):
    # 한 시간 뒤에 5호선, 그 17분 뒤에 경의중앙선이 온다고 하자
    line5_at = datetime.now(subway.KST).replace(second=0, microsecond=0) + timedelta(minutes=60)
    gyeongui = {"at": line5_at + timedelta(minutes=17), "station": "회기", "stops_away": 2,
                "train_no": "5142", "status": "live", "delay_min": 0}
    monkeypatch.setattr(subway, "line5_arrivals", lambda now: [line5_at])
    monkeypatch.setattr(subway, "gyeongui_arrivals", lambda now: [gyeongui])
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

    def fail(now):
        raise ConnectionError
    monkeypatch.setattr(subway, "gyeongui_arrivals", fail)
    r = TestClient(main.app).get("/api/plans?pace=12").json()
    assert (r["error"], r["levels"], r["transfer_range"]) == (True, rules, transfer_range)
