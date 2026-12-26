"""버스 도구 테스트. 실제 API는 부르지 않는다."""

import os
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

import pytest
import requests

import bus_api
import config
import record_bus
import try_bus

DAY = date(2026, 12, 28)   # 월요일
KST = bus_api.KST


def t(hhmmss, day=DAY):
    return datetime.fromisoformat(f"{day} {hhmmss}").replace(tzinfo=KST)


def gg(hhmmss, *buses):   # 경기 위치 한 번: ("차량", 순번)
    return {"at": t(hhmmss), "route": "11-2", "ok": True, "buses": [{"plateNo": v, "stationSeq": n} for v, n in buses]}


@pytest.fixture(autouse=True)
def no_real_files(monkeypatch, tmp_path):   # 진짜 기록과 횟수를 건드리지 않게
    monkeypatch.setattr(bus_api, "DATA", tmp_path)
    monkeypatch.setattr(bus_api, "KEY", "SECRET")


# ── 정류장을 지난 시각
def test_pass_is_between_two_sightings():
    polls = [gg("18:10:05", ("A", 57)), gg("18:10:35", ("A", 59)), gg("18:11:05", ("A", 59))]
    [p] = record_bus.find_passes("11-2", polls, {"x": 59})
    assert (p["early"], p["late"], p["vehicle"]) == (t("18:10:05"), t("18:10:35"), "A")


def test_pass_not_recorded_twice_or_on_new_lap():
    polls = [gg("18:00:00", ("A", 60)),                                 # 처음 봤을 때 이미 지나 있었다 → 모름
             gg("18:00:30", ("A", 112)), gg("18:01:00", ("A", 1)),      # 한 바퀴 돌아 처음으로
             gg("18:01:30", ("A", 58)), gg("18:02:00", ("A", 59))]
    assert [p["late"] for p in record_bus.find_passes("11-2", polls, {"x": 59})] == [t("18:02:00")]


def test_seoul_uses_time_bus_reported():
    def seoul(got, data, n):
        return {"at": t(got), "buses": [{"plainNo": "B", "sectOrd": str(n), "dataTm": f"20261228{data}"}]}
    polls = [seoul("18:00:20", "180000", 85), seoul("18:00:50", "180000", 85), seoul("18:01:20", "180105", 86)]
    [p] = record_bus.find_passes("502", polls, {"x": 86})
    assert (p["early"], p["late"]) == (t("18:00:00"), t("18:01:05"))


# ── 못 본 것과 안 온 것
def test_gap_is_not_the_same_as_no_bus():
    every = [t("18:00:00") + timedelta(seconds=30 * i) for i in range(21)]   # 18:00~18:10
    quiet = [{"at": x, "buses": []} for x in every]                          # 계속 봤는데 버스가 없었다
    assert record_bus.find_gaps(quiet, [(t("18:00:00"), t("18:10:00"))]) == []
    stopped = [p for p in quiet if not t("18:03:00") < p["at"] < t("18:07:00")]
    assert record_bus.find_gaps(stopped, [(t("18:00:00"), t("18:10:00"))]) == [(t("18:03:00"), t("18:07:00"))]
    # 켜지도 않았으면 시간대 전체가 못 본 것이다
    assert record_bus.find_gaps([], [(t("18:00:00"), t("18:10:00"))]) == [(t("18:00:00"), t("18:10:00"))]


def test_day_rows(monkeypatch):
    monkeypatch.setattr(config, "BUS_ROUTES", {"11-2": config.BUS_ROUTES["11-2"]})
    monkeypatch.setattr(config, "BUS_WINDOWS", [{"name": "올 때", "start": "18:00", "end": "18:10"}])
    seqs = {"11-2": {"119000285": 59, "220000029": 73}}
    polls = [gg("18:00:00", ("A", 58)), gg("18:00:30", ("A", 59)), gg("18:06:30", ("A", 73))]
    failed = {"at": t("18:01:00"), "route": "11-2", "ok": False, "why": "Timeout"}
    rows = record_bus.day_rows(DAY, [*polls, failed], seqs, t("20:00:00"))
    assert rows[0] == ["지남", "2026-12-28", "월", "11-2", "과천 방향", "사당동우체국앞", "119000285", "A", "18:00:15", 15, "18:00:00", "18:00:30"]
    # 못 보는 사이에 지났다: 지나간 것은 알지만 시각은 지어내지 않는다
    unsure = next(r for r in rows if r[0] == "지남(시각 모름)")
    assert unsure[6:9] == ["220000029", "A", ""] and unsure[10:] == ["18:00:30", "18:06:30"]
    assert [r[10:] for r in rows if r[0] == "못 봄"] == [["18:00:30", "18:06:30"], ["18:06:30", "18:10:00"]]


def test_nothing_between_morning_and_evening(monkeypatch):
    monkeypatch.setattr(config, "BUS_ROUTES", {"11-2": config.BUS_ROUTES["11-2"]})
    polls = [gg("10:59:50", ("A", 10)), gg("18:00:00", ("A", 58)), gg("18:00:30", ("A", 59))]
    rows = record_bus.day_rows(DAY, polls, {"11-2": {"220000028": 38, "119000285": 59}}, t("20:00:00"))
    assert [(r[0], r[6]) for r in rows if r[0] != "못 봄"] == [("지남", "119000285")]


def test_restart_does_not_repeat_gap(monkeypatch):
    # 12-26 토요일에 20분 켰다가 18:05에 꺼지고, 18:10에 다시 10분을 켰다
    sat = date(2026, 12, 26)
    monkeypatch.setattr(config, "BUS_ROUTES", {"11-2": config.BUS_ROUTES["11-2"]})
    starts = [{"at": t(a, sat), "until": t(b, sat).isoformat()} for a, b in (("18:00:00", "18:20:00"), ("18:10:00", "18:20:00"))]
    times = [t("18:00:00", sat) + timedelta(seconds=30 * i) for i in range(41)]
    polls = [{"at": x, "route": "11-2", "ok": True, "buses": []} for x in times if not t("18:05:00", sat) < x < t("18:10:00", sat)]
    rows = record_bus.day_rows(sat, [*starts, *polls], {"11-2": {}}, t("20:00:00", sat))
    assert [(r[0], *r[10:]) for r in rows] == [("못 봄", "18:05:00", "18:10:00")]


def test_lines_do_not_mix(monkeypatch, tmp_path):   # 여러 노선을 동시에 받아 같은 파일에 쓴다
    monkeypatch.setattr(record_bus, "RAW", tmp_path)
    with ThreadPoolExecutor(8) as pool:
        list(pool.map(lambda n: record_bus.save({"n": n, "long": "가" * 9000}), range(200)))
    [file] = tmp_path.glob("*.jsonl")
    assert len(file.read_text(encoding="utf-8").splitlines()) == 200
    assert sorted(x["n"] for x in record_bus.read_day(file)) == list(range(200))


def test_continues_after_line_was_cut(monkeypatch, tmp_path):
    monkeypatch.setattr(record_bus, "RAW", tmp_path)
    record_bus.save({"n": 1})
    [file] = tmp_path.glob("*.jsonl")
    with file.open("a", encoding="utf-8") as f:
        f.write('{"at": "2026-12')   # 쓰는 도중에 꺼졌다
    record_bus.close_broken_line()
    record_bus.save({"n": 2})
    assert [x["n"] for x in record_bus.read_day(file)] == [1, 2]


# ── 다른 컴퓨터(클라우드)로 옮겨도 똑같이
def test_key_and_folder_come_from_settings(tmp_path):
    code = "import bus_api, record_bus; print(bus_api.KEY); print(record_bus.RAW); print(record_bus.PASSES)"
    env = {**os.environ, "BUS_API_KEY": "OTHER", "BUS_DATA_DIR": str(tmp_path / "기록"), "PYTHONUTF8": "1"}
    out = subprocess.run([sys.executable, "-c", code], cwd=Path(bus_api.__file__).parent, env=env, capture_output=True, encoding="utf-8")
    assert out.stdout.split("\n")[:3] == ["OTHER", str(tmp_path / "기록" / "bus_raw"), str(tmp_path / "기록" / "bus_passes.csv")]


def test_always_korean_time(monkeypatch):
    class Clock(datetime):   # 서버의 시계: 세계 표준시로 12월 27일 15:10 = 한국 12월 28일 00:10
        @classmethod
        def now(cls, tz=None):
            assert tz is not None, "시간대를 적지 않으면 서버가 있는 곳의 시간이 된다"
            return datetime(2026, 12, 27, 15, 10, tzinfo=timezone.utc).astimezone(tz)
    monkeypatch.setattr(bus_api, "datetime", Clock)
    monkeypatch.setattr(record_bus, "datetime", Clock)
    bus_api.calls_today(add="경기 위치")
    assert "2026-12-28" in (bus_api.DATA / "bus_calls.json").read_text(encoding="utf-8")
    monkeypatch.setattr(record_bus, "RAW", bus_api.DATA)
    record_bus.save({})
    assert '"at": "2026-12-28T00:10:00+09:00"' in (bus_api.DATA / "2026-12-28.jsonl").read_text(encoding="utf-8")


def test_windows_only_on_workdays():
    assert [(a.hour, b.hour) for a, b in record_bus.windows(DAY)] == [(9, 11), (18, 20)]
    assert record_bus.windows(date(2026, 12, 26)) == [] == record_bus.windows(date(2026, 12, 25))   # 토요일, 성탄절


def test_whole_day_stays_under_limit():
    seconds = sum((b - a).total_seconds() for a, b in record_bus.windows(DAY))
    for area in ("서울", "경기"):
        routes = [r for r in config.BUS_ROUTES.values() if r["area"] == area]
        assert seconds / config.BUS_POLL_SEC * len(routes) < config.BUS_DAILY_LIMIT < 1000


def test_broken_last_line_is_skipped(tmp_path):
    file = tmp_path / "2026-12-28.jsonl"
    file.write_text('{"at": "2026-12-28T18:00:00+09:00", "route": "502", "ok": true, "buses": []}\n{"at": "2026-12', encoding="utf-8")
    assert len(record_bus.read_day(file)) == 1


# ── 정류장이 맞은편과 바뀌지 않게
def test_stop_order_and_names_are_checked():
    good = [[s["id"], s["name"] + "(중)"] for s in config.BUS_STOPS if s["dir"] == "서울 방향"]
    good += [[s["id"], s["name"]] for s in config.BUS_STOPS if s["dir"] == "과천 방향"]
    assert bus_api.stop_seqs("11-2", good)["119000285"] == 5
    with pytest.raises(bus_api.BusError, match="순서"):
        bus_api.stop_seqs("11-2", good[::-1])
    with pytest.raises(bus_api.BusError, match="이어야"):
        bus_api.stop_seqs("11-2", [[good[0][0], "다른 정류장"], *good[1:]])


# ── 하루 한도와 인증키
def test_stops_at_daily_limit(monkeypatch):
    monkeypatch.setattr(config, "BUS_DAILY_LIMIT", 2)
    sent = []

    class Res:
        def json(self):
            return {"response": {"msgHeader": {"resultCode": 0}, "msgBody": {"busLocationList": {"plateNo": "A"}}}}
    monkeypatch.setattr(requests, "get", lambda *a, **k: sent.append(1) or Res())
    assert bus_api.positions("11-2") == [{"plateNo": "A"}] == bus_api.positions("11-5")
    with pytest.raises(bus_api.BusError, match="한도"):
        bus_api.positions("11-2")
    assert len(sent) == 2 and bus_api.calls_today() == {"경기 위치": 2}


def test_errors_never_show_key(monkeypatch):
    def fail(*a, **k):
        raise requests.ConnectionError("http://x/?serviceKey=SECRET")
    monkeypatch.setattr(requests, "get", fail)
    with pytest.raises(bus_api.BusError) as e:
        bus_api.positions("502")
    assert "SECRET" not in str(e.value) and e.value.__suppress_context__

    class Res:   # 하루 한도를 넘으면 다른 모양(XML)으로 온다
        text, status_code = "<OpenAPI_ServiceResponse><returnReasonCode>22</returnReasonCode>SECRET</OpenAPI_ServiceResponse>", 200

        def json(self):
            raise ValueError
    monkeypatch.setattr(requests, "get", lambda *a, **k: Res())
    with pytest.raises(bus_api.BusError, match="^공통 오류 22$"):
        bus_api.positions("502")


# ── 3번째 버스부터 추정
def test_later_buses_only_from_real_positions():
    soon = [{"route": "11-2", "vehicle": "A", "sec": 300, "left": 4, "seq": 59},
            {"route": "11-2", "vehicle": "B", "sec": 900, "left": 10, "seq": 59}]
    seen = [{"plateNo": v, "stationSeq": n} for v, n in (("A", 55), ("B", 49), ("C", 44), ("D", 1), ("E", 70))]
    # C는 B보다 5정류장 뒤. 차고지에 있는 D와 이미 지나간 E는 나오지 않는다
    assert try_bus.later_buses("11-2", seen, soon, t("18:00:00"), turn=70) == [{"route": "11-2", "vehicle": "C", "sec": 1350, "left": 15}]
    assert try_bus.later_buses("11-2", seen, soon[:1], t("18:00:00"), turn=70) == []
    # 회차 지점(45번째)에서 언제 떠날지 모르는 버스와 45분보다 먼 버스는 시각을 지어내지 않는다
    assert [x["sec"] for x in try_bus.later_buses("11-2", seen, soon, t("18:00:00"), turn=45)] == [None]
    far = [*seen, {"plateNo": "F", "stationSeq": 20}]
    assert [(x["vehicle"], x["sec"]) for x in try_bus.later_buses("11-2", far, soon, t("18:00:00"), turn=70)] == [("C", 1350), ("F", None)]
