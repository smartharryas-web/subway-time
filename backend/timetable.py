# 저장해 둔 하루 시간표(timetable.json)를 읽는 파일. 파일을 새로 받는 도구는 update_timetable.py

import json
from datetime import date, datetime, timedelta
from functools import cache
from pathlib import Path
from zoneinfo import ZoneInfo

import config

FILE = Path(__file__).parent / "timetable.json"
KST = ZoneInfo(config.TIMEZONE)


def to_sec(text: str) -> int:
    """시각을 "운행 날짜 0시부터 몇 초"로 바꾼다. 새벽 3시 전은 전날 운행이 이어지는 것이라 24시간을 더한다.

    예) "05:33:40" → 20020, "053340" → 20020, "001000"(0시 10분) → 87000
    """
    digits = text.replace(":", "")
    sec = int(digits[:2]) * 3600 + int(digits[2:4]) * 60 + int(digits[4:6])
    return sec + 24 * 3600 if sec < 3 * 3600 else sec


def service_day(now: datetime) -> date:
    """지하철 운행 날짜. 새벽 4시 전이면 아직 어제 운행이다. 예) 12월 24일 00:30 → 12월 23일"""
    return (now - timedelta(hours=4)).date()


def is_holiday(day: date) -> bool:
    return day.weekday() == 6 or day.isoformat() in config.HOLIDAYS   # weekday(): 월0 … 토5, 일6


def at(day: date, sec: int) -> datetime:
    """운행 날짜 + 초 → 실제 시각. 예) 12월 23일, 87000 → 12월 24일 00:10"""
    return datetime(day.year, day.month, day.day, tzinfo=KST) + timedelta(seconds=sec)


@cache   # 처음 부를 때 한 번만 파일을 읽고, 그다음부터는 읽어 둔 것을 쓴다
def load() -> dict:
    return json.loads(FILE.read_text(encoding="utf-8"))


def line_trains(line: str, now: datetime) -> dict[str, dict]:
    """오늘 그 노선을 달리는 모든 열차. 시간표가 없는 노선이면 빈 dict.

    예) {"5008": {"updn": "0", "stops": {"군자": 19890, "장한평": 20020, ..., "방화": 23980}, "leaves": {}, "passes": set()}, ...}
    updn   = 방향. 실시간 위치 API의 updnLine과 같다 ("0" 상행, "1" 하행)
    stops  = 지나는 역 → 도착 시각(운행 날짜 0시부터 몇 초). 달리는 순서대로. 첫 역만 출발 시각이다
    leaves = 역 → 출발 시각. 출발 시각까지 저장한 노선(경의중앙선, 1호선, 9호선)에만 있다
    passes = 서지 않고 지나가는 역들 (급행). 여기서는 타거나 내릴 수 없다.
             9호선 급행이 지나가는 시각은 어림값이다 (update_timetable.py의 add_passes). 지연을 구할 때만 쓴다
    """
    saved = load().get("lines", {}).get(line)
    if saved is None:
        return {}
    day = service_day(now)
    tag = "3" if is_holiday(day) else "2" if day.weekday() == 5 else "1"
    if tag not in saved["days"]:
        tag = "3"   # 토요일 시간표가 따로 없는 노선(경의중앙선)은 휴일 시간표로 달린다
    # 1호선은 하루 843대라 펼치는 데 시간이 걸린다. 한 번 펼친 것을 읽어 둔 시간표 옆에 두고 같이 쓴다
    # 그래서 받은 쪽에서 내용을 고치면 안 된다
    ready = load().setdefault("unfolded", {})
    if (line, tag) not in ready:
        ready[line, tag] = unfold(saved, tag)
    return ready[line, tag]


def unfold(saved: dict, tag: str) -> dict[str, dict]:
    """저장된 모양(역 순서 번호 + 시각들)을 line_trains가 돌려주는 모양으로 펼친다"""
    trains = {}
    for no, updn, route, times, *stays in saved["days"][tag]:
        names = saved["routes"][route]
        stays = dict(zip(names, stays[0])) if stays else {}   # 역 → 서 있는 시간(초). 그냥 지나가면 None
        stops = dict(zip(names, times))
        trains[no] = {"updn": updn, "stops": stops,
                      "leaves": {name: stops[name] + stay for name, stay in stays.items() if stay is not None},
                      "passes": {name for name, stay in stays.items() if stay is None}}
    return trains
