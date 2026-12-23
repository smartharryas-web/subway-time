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


def line5_today(now: datetime) -> dict[str, dict]:
    """오늘 장한평에 오는 5호선(방화행). 예) {"5008": {"at": 05:33:40, "start": "군자"}, ...}"""
    day = service_day(now)
    tag = "3" if is_holiday(day) else "2" if day.weekday() == 5 else "1"
    return {no: {"at": at(day, to_sec(time)), "start": start} for no, time, start in load()["line5"][tag]}


def gyeongui_today(now: datetime) -> dict[str, dict]:
    """오늘 왕십리에 오는 경의중앙선(이촌 방향).

    예) {"5098": {"at": 왕십리 시각, "start": "용문", "start_at": 용문 출발 시각, "left": {"회기": 450, ...}}, ...}
    left = 그 역에서 왕십리까지 아무리 빨라도 걸리는 시간(초)
    """
    day = service_day(now)
    name = "휴일" if is_holiday(day) or day.weekday() == 5 else "평일"
    return {t["no"]: {"at": at(day, t["wangsimni"]), "start": t["start"],
                      "start_at": at(day, t["start_at"]), "left": t["left"]}
            for t in load()["gyeongui"][name]}
