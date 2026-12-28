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
             같은 역을 두 번 지나는 열차(6호선)면 두 번째는 "응암(2)"처럼 적는다. 이것을 이름표라고 부른다 (name_of)
    passes = 서지 않고 지나가는 역들 (급행). 여기서는 타거나 내릴 수 없다.
             9호선 급행이 지나가는 시각은 어림값이다 (update_timetable.py의 add_passes). 지연을 구할 때만 쓴다
    도는 노선(config.LINES의 join)에는 두 가지가 더 있다. 번호만 바꾸어 이어 달리는 열차면 stops에 다음 번호의 역들도 들어 있다
    own    = 이 번호로 달리는 역들의 이름표
    after  = (이어지는 번호, {그 열차의 이름표: 이 열차에서의 이름표}). 이어지지 않으면 없다
    join_stop_sec = 번호를 바꾸는 역에서 서 있는 시간(초). after가 있는 열차에만 있다
    keys, names = stops의 이름표들과, 그 이름표들의 역 이름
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
        ready[line, tag] = unfold(line, saved, tag)
    return ready[line, tag]


def unfold(line: str, saved: dict, tag: str) -> dict[str, dict]:
    """저장된 모양(역 순서 번호 + 시각들)을 line_trains가 돌려주는 모양으로 펼친다"""
    trains = {}
    for no, updn, route, times, *stays in saved["days"][tag]:
        names = saved["routes"][route]
        stays = dict(zip(names, stays[0])) if stays else {}   # 역 → 서 있는 시간(초). 그냥 지나가면 None
        stops = dict(zip(names, times))
        trains[no] = {"updn": updn, "stops": stops,
                      "leaves": {name: stops[name] + stay for name, stay in stays.items() if stay is not None},
                      "passes": {name for name, stay in stays.items() if stay is None}}
    if "links" in saved:
        for t in trains.values():
            t["own"] = list(t["stops"])   # 이 번호로 달리는 역들
        for no, after in saved["links"][tag].items():
            join_trains(trains[no], after, trains[after])
            trains[no]["join_stop_sec"] = config.LINES[line]["join_stop_sec"]
        for t in trains.values():
            t["keys"] = list(t["stops"])
            t["names"] = [name_of(key) for key in t["keys"]]
    return trains


def name_of(key: str) -> str:
    """두 번 지나는 역의 이름표 → 역 이름. 예) "응암(2)" → "응암" """
    return key.split("(")[0]


def join_trains(train: dict, after_no: str, after: dict) -> None:
    """번호만 바꾸어 계속 달리는 두 열차를 잇는다. train의 stops 뒤에 after의 역들을 붙인다.

    예) 6160(신내 → 응암 14:07:00) + 6171(응암 14:07:30 → 역촌 …) → 신내, …, 응암, 역촌, …
    after = 이어지는 열차의 번호와, 그 열차의 역 이름표 → 이 열차에서의 이름표
    """
    stops, first = {}, next(iter(after["own"]))
    for key in train["own"]:
        stops[key] = train["stops"][key]
    last = train["own"][-1]
    names = {first: last}
    train["leaves"] = {**train["leaves"], last: after["stops"][first]}   # 이어 달리는 역에서 떠나는 시각
    for key in after["own"][1:]:
        name, i = name_of(key), 1
        while (new := name if i == 1 else f"{name}({i})") in stops:
            i += 1
        stops[new] = after["stops"][key]
        names[key] = new
    train["stops"], train["after"] = stops, (after_no, names)
