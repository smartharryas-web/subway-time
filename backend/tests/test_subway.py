# 실시간 위치 → 도착 시각으로 바꾸는 규칙(subway.py)을 확인하는 테스트.
# 진짜 API 대신 가짜 열차를 넣어 주므로, 키나 인터넷이 없어도 된다.

from datetime import datetime

from fastapi.testclient import TestClient

import config
import main
import subway

NOW = datetime(2026, 12, 22, 20, 0, tzinfo=subway.KST)


def train(station, status="1", end="방화", updn="0", at="20:00:00"):
    """가짜 5호선 열차 하나"""
    return {"trainNo": "5000", "statnNm": station, "statnTnm": end, "trainSttus": status,
            "updnLine": updn, "recptnDt": f"2026-12-22 {at}"}


def line5(monkeypatch, *trains):
    """가짜 열차들을 넣고, 장한평 도착까지 남은 분을 돌려준다."""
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
                 train("장한평", "2"),                      # 장한평을 이미 떠남
                 train("답십리"),                           # 장한평을 이미 지나감
                 train("고덕", end="군자(능동)"),            # 장한평 전에 끝남
                 train("고덕", end="마천", updn="1")) == []  # 반대 방향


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
