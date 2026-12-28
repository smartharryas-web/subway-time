# 서울시 지하철 API에서 데이터를 가져와서, 계산에 쓰기 좋은 "도착 시각 목록"으로 손질하는 파일
# "실시간 위치 API"로 열차가 지금 있는 역을 알아낸 뒤, 그 열차의 시간표와 비교해 얼마나 늦는지 구하고,
# 타는 역의 시간표 시각에 더해서 도착 시각을 추정한다. 노선이 달라도 계산은 같다 → line_arrivals
# 아직 출발하지 않은 열차는 저장해 둔 시간표(timetable.py)에서 가져온다.

import os
import re
import threading
import time
from datetime import date, datetime, timedelta
from urllib.parse import quote
from zoneinfo import ZoneInfo

import requests
from dotenv import load_dotenv

import config
import timetable

# .env 파일을 읽어서 그 안의 값을 환경변수(프로그램 밖에 따로 보관하는 설정값)로 올린다.
load_dotenv()
API_KEY = os.getenv("SEOUL_SUBWAY_KEY")

KST = ZoneInfo(config.TIMEZONE)  # 한국 시간대
BASE_URL = "http://swopenapi.seoul.go.kr/api/subway"   # 실시간 API 주소


# ─────────────────────────────────────────────
# 1) API 호출 (가져오기)
# ─────────────────────────────────────────────
class LiveError(Exception):
    """실시간 위치를 받지 못했다는 오류. "운행 중인 열차가 없음"(빈 목록)과 구분하려고 만들었다.

    reason:    로그에 남길 짧은 이유. 예) "ConnectTimeout", "ERROR-500". 인증키가 섞일 수 있는 글은 넣지 않는다
    pause_sec: 다시 부르기 전에 쉴 시간(초)
    """
    def __init__(self, reason: str, pause_sec: int):
        super().__init__(reason)
        self.reason = reason
        self.pause_sec = pause_sec


# 서울시 서버 쪽의 고장. 금방 나을 수 있다 (500 서버 오류, 600 데이터베이스 연결 오류, 601 SQL 오류)
SHORT_CODES = {"ERROR-500", "ERROR-600", "ERROR-601"}


def fetch_positions(line_name: str) -> list[dict]:
    """[실시간 위치 API] 노선 이름을 넣으면, 그 노선을 달리는 '모든' 열차의 현재 위치를 돌려준다.

    예) fetch_positions("경의중앙선") → [{"trainNo": "5096", "statnNm": "망우", ...}, ...]
    운행 중인 열차가 없으면 빈 목록, 받지 못했으면 LiveError.
    """
    if not API_KEY:
        raise LiveError("인증키 없음", config.PAUSE_LONG_SEC)
    # 200 = 받을 열차 수. 1호선은 퇴근 시간에 94대까지 있어서 넉넉히 받는다
    url = f"{BASE_URL}/{API_KEY}/json/realtimePosition/0/200/{quote(line_name)}"
    try:
        res = requests.get(url, timeout=5)
        body = res.json()
    except (requests.RequestException, ValueError) as e:   # 연결 실패, 또는 응답이 JSON이 아님
        # from None: 원래 오류의 글에는 인증키가 든 주소가 있어서 떼어 낸다
        raise LiveError(type(e).__name__, config.PAUSE_SHORT_SEC) from None
    return read_positions(body)


def read_positions(body: dict) -> list[dict]:
    """응답에 적힌 코드를 보고 열차 목록을 꺼낸다. 오류여도 HTTP 상태는 200이라서, 이 코드로만 알 수 있다.

    정상:      {"errorMessage": {"code": "INFO-000", ...}, "realtimePositionList": [...]}
    그 밖:     {"code": "INFO-200", "message": "해당하는 데이터가 없습니다.", ...}
    """
    found = body if isinstance(body, dict) else {}
    code = str((found.get("errorMessage") or found).get("code"))
    if code == "INFO-000" and "realtimePositionList" in found:
        return found["realtimePositionList"]
    if code == "INFO-200":   # 해당하는 데이터가 없음 = 운행 중인 열차가 없음
        return []
    # 하루 한도를 넘었을 때의 코드는 공식 표에 없다. 그래서 뜻을 모르는 코드는 모두 한도 초과일 수 있다고 보고 오래 쉰다
    pause = config.PAUSE_SHORT_SEC if code in SHORT_CODES else config.PAUSE_LONG_SEC
    raise LiveError(code if re.fullmatch(r"[A-Z]+-\d+", code) else "모르는 응답", pause)


def latest_only(rows: list[dict]) -> list[dict]:
    """같은 번호의 열차가 여러 줄이면 가장 최근 정보 하나만 남긴다.

    열차가 다음 역으로 간 뒤에도 앞 역의 기록이 지워지지 않고 함께 올 때가 있다.
    예) 5122번: 17:30:47 강일 도착, 17:34:57 고덕 진입 → 고덕만 남긴다
    """
    newest = {}
    for r in rows:
        saved = newest.get(r["trainNo"])
        if saved is None or r["recptnDt"] >= saved["recptnDt"]:
            newest[r["trainNo"]] = r
    return list(newest.values())


_cache = {}                      # 노선 이름 → (받은 때, 열차 목록 또는 LiveError)
_cache_lock = threading.Lock()   # 자물쇠: 여러 요청이 동시에 와도 한 명만 API를 부르고, 나머지는 기다렸다가 같이 쓴다


def get_positions(line_name: str) -> list[dict] | None:
    """fetch_positions와 같지만, 받은 결과를 잠시 저장해 두고 같이 쓴다. 받지 못했으면 None.

    받았으면 20초(POSITION_CACHE_SEC) 동안, 실패했으면 그 오류의 pause_sec 동안 API를 다시 부르지 않는다.
    예) 20:00:00에 A가 열면 API 호출 → 20:00:10에 B가 열면 A가 받은 것을 같이 씀
    노선마다 따로 기억한다. 한 노선이 실패해도 다른 노선은 그대로 부른다.
    """
    with _cache_lock:
        if line_name in _cache:
            at, saved = _cache[line_name]
            failed = isinstance(saved, LiveError)
            if time.monotonic() - at < (saved.pause_sec if failed else config.POSITION_CACHE_SEC):
                return None if failed else saved
        try:
            result = latest_only(fetch_positions(line_name))
        except Exception as e:
            # 응답 모양이 갑자기 바뀐 경우 등, 예상하지 못한 오류도 실시간 실패로 본다. 내용은 빼고 종류만 남긴다
            result = e if isinstance(e, LiveError) else LiveError(type(e).__name__, config.PAUSE_SHORT_SEC)
            print(f"실시간 실패: {line_name} {result.reason} ({result.pause_sec}초 쉼)")
        _cache[line_name] = (time.monotonic(), result)
        return None if isinstance(result, LiveError) else result


# ─────────────────────────────────────────────
# 2) 손질하기 (API 응답 → 도착 시각 목록)
# ─────────────────────────────────────────────
def received_at(train: dict) -> datetime:
    """API가 이 정보를 만든 시각(recptnDt). 남은 시간은 이 시각부터 센다.

    예) "2026-12-16 11:18:41" → 2026-12-16 11:18:41 (한국 시간)
    """
    return datetime.strptime(train["recptnDt"], "%Y-%m-%d %H:%M:%S").replace(tzinfo=KST)


def station_name(raw: str) -> str:
    """역 이름을 시간표와 같게 맞춘다. 예) "군자(능동)" → "군자", "서울" → "서울역" """
    name = raw.split("(")[0]
    return config.STATION_ALIASES.get(name, name)


def rename_live(line: str, train: dict) -> dict:
    """한 노선에서만 다르게 적는 역 이름과 번호를 시간표와 같게 바꾼다.

    예) 7호선 "총신대입구(이수)" → "이수", 2호선 3358번 → 2358번
    """
    names = config.LIVE_ALIASES.get(line, {})
    no = train["trainNo"]
    no = config.LINES[line].get("live_first", {}).get(no[:1], no[:1]) + no[1:]
    return {**train, "trainNo": no, **{key: names.get(station_name(train[key]), train[key]) for key in ("statnNm", "statnTnm")}}


def find_rides(line: str, board: str, alight: str, now: datetime, via: list[str] | None = None) -> dict[str, tuple]:
    """board에서 타 alight에서 내릴 수 있는 오늘의 열차들. 번호 → (열차, 타는 역 이름표, 내리는 역 이름표)

    via = 길찾기가 알려 준, 두 역 사이에 지나는 역들. 도는 노선(config.LINES의 join)에서는 꼭 있어야 하고,
          똑같은 역들을 똑같은 순서로 지나는 열차만 고른다. 먼 쪽으로 돌아가는 열차가 이때 빠진다.
    이름표는 보통 역 이름과 같다. 같은 역을 두 번 지나는 열차에서만 "응암(2)"처럼 다르다.
    """
    trains = timetable.line_trains(line, now)
    if not config.LINES[line].get("join"):
        return {no: (t, board, alight) for no, t in trains.items()
                if board in t["stops"] and alight in t["stops"] and t["stops"][board] < t["stops"][alight]
                and not {board, alight} & t.get("passes", set())}
    if via is None:
        raise ValueError(f"어느 쪽으로 도는지 알 수 없습니다: {line} {board} → {alight}")
    want, found = [board, *map(station_name, via), alight], {}
    for no, t in trains.items():
        keys, names = t["keys"], t["names"]
        # 이 번호로 달리는 역에서 타는 것만. 번호가 바뀐 뒤에 타는 것은 바뀐 번호의 열차로 찾는다
        for i in range(len(t["own"]) - ("after" in t)):
            if names[i] == board and names[i:i + len(want)] == want:
                found[no] = (t, keys[i], keys[i + len(want) - 1])
    return found


def line_arrivals(line: str, board: str, alight: str, now: datetime, live: list[dict] | None,
                  express_only: bool = False, via: list[str] | None = None) -> list[dict]:
    """시간표를 저장해 둔 노선(config.LINES)에서, board에서 타 alight에서 내릴 수 있는 열차 목록. 오늘 막차까지.

    방향은 시간표에서 저절로 정해진다: board를 먼저, alight를 나중에 지나는 열차만 고른다.
    그래서 alight 전에 끝나는 열차와 다른 갈래로 가는 열차도 함께 빠진다. 두 역 중 하나라도 서지 않는 급행도 뺀다.
    이미 board를 지난 열차도 넣는다. 그래야 지나간 계획이 목록에서 바로 사라지지 않는다.
    via = 두 역 사이에 지나는 역들 (find_rides 설명 참고)
    express_only = 두 역 사이에서 한 역이라도 건너뛰는 급행만. 오늘 급행이 없으면 빈 목록이다.
    live = 실시간 위치. 받지 못했으면 None → 달리고 있을 열차도 시간표 시각으로 넣는다.
    열차 하나의 모양은 arrivals 설명 참고.
    """
    rides = find_rides(line, board, alight, now, via)
    if not rides:
        raise ValueError(f"갈아타지 않고 갈 수 없는 구간입니다: {line} {board} → {alight}")
    if express_only:
        rides = {no: (t, a, b) for no, (t, a, b) in rides.items()
                 if any(t["stops"][a] < t["stops"][x] < t["stops"][b] for x in t.get("passes", set()))}

    day = timetable.service_day(now)
    result = []
    seen = set()   # 실시간 위치로 계산한 열차 번호
    trains = timetable.line_trains(line, now)
    live = None if live is None else [rename_live(line, t) for t in live]
    numbers = {t["trainNo"] for t in live or []}
    for t in live or []:
        # 시간표에 없는 열차는 뺀다. 어느 역에 언제 서는지 몰라서 시각을 지어내야 하기 때문이다.
        # 틀린 시각을 보면 열차를 놓치지만, 한 대가 안 보이면 다음 열차를 타면 된다
        # 종점에서 번호만 바꾸어 계속 달리는 열차면, 바뀔 번호의 열차에도 이 열차의 지연을 쓴다
        after = trains.get(t["trainNo"], {}).get("after", (None, {}))
        for no in (t["trainNo"], after[0]):
            if no not in rides or no in seen or (no == after[0] and no in numbers):   # 바뀐 번호가 이미 실시간에 있으면 그 위치를 쓴다
                continue
            now_ride = trains[t["trainNo"]]   # 지금 달리는 번호의 열차
            ride, board_key, alight_key = rides[no]
            if now_ride["updn"] != t["updnLine"]:
                continue
            late = lateness(t, now_ride, day, now)
            if late is None:
                continue
            seen.add(no)
            order = list(now_ride["stops"])
            here = live_key(t, now_ride, day)
            # 종착역이 시간표와 다르면(도중에 끝나게 바뀐 열차) 내리는 역까지 가는지 확인한다
            if not reaches(now_ride, station_name(t["statnTnm"]), alight_key if no == t["trainNo"] else None):
                continue
            # 이어질 번호가 벌써 다른 열차에 붙어 달리고 있으면, 이 열차가 어느 번호로 이어질지 모른다 → 번호가 바뀐 뒤까지 타는 계산에서 뺀다
            # 예) 12-28 저녁 2호선: 2411번이 빠진 날이라, 2363번이 2411 대신 2413이 되어 떠났다 → 2365번은 2413이 될 수 없다
            if (no == t["trainNo"] and after[0] in numbers and here != now_ride["own"][-1]
                    and alight_key not in now_ride["own"]):
                continue
            come_key = board_key if no == t["trainNo"] else after[1][board_key]
            away = order.index(come_key) - order.index(here)
            board_late = late_at(now_ride, here, late, come_key)   # 타는 역에 올 때는 얼마나 늦을지
            # 이미 지난 역에서 탄 열차면, 지금 있는 곳부터 내리는 역까지의 지연을 쓴다
            alight_late = late_at(now_ride, here, late, alight_key) if no == t["trainNo"] else late_at(ride, board_key, board_late, alight_key)
            result.append({
                "at": timetable.at(day, ride["stops"][board_key]) + board_late,
                "alight_at": timetable.at(day, ride["stops"][alight_key]) + alight_late,
                "train_no": no, "status": "live",
                "delay_min": max(0, round(board_late.total_seconds() / 60)),
                "station": t["statnNm"], "stops_away": away if away >= 0 else None,   # 이미 지났으면 None
                "gone": away < 0 or (away == 0 and t["trainSttus"] == "2"),
            })

    # 아직 출발하지 않은 열차는 시간표대로 넣는다.
    # 이미 출발했어야 하는데 안 보이는 열차는, 없을 수도 있으니 뺀다. (열차가 드문 노선은 타는 역에 올 시각까지 "unknown")
    # 단, 실시간을 받지 못했으면 안 보이는 것이 당연하니, 종착역에 닿을 시각 전인 열차는 모두 넣는다.
    grace = timedelta(minutes=config.NOT_SEEN_AFTER_MIN)
    show_not_seen = config.LINES[line]["show_not_seen"]
    for no, (ride, board_key, alight_key) in rides.items():
        times = [ride["stops"][key] for key in ride.get("own", ride["stops"])]
        waiting = timetable.at(day, times[0]) + grace >= now
        come = timetable.at(day, ride["stops"][board_key])
        if no in seen:
            continue
        if waiting:
            status = "timetable"
        elif live is None and timetable.at(day, times[-1]) >= now:
            status = "no_live"
        elif live is not None and show_not_seen and come >= now:
            status = "unknown"
        else:
            continue
        result.append({"at": come, "alight_at": timetable.at(day, ride["stops"][alight_key]),
                       "train_no": no, "status": status, "delay_min": None,
                       "station": None, "stops_away": None, "gone": not waiting and come < now})
    return sorted(result, key=lambda x: x["at"])


def live_key(train: dict, ride: dict, day: date) -> str | None:
    """실시간 열차가 있는 역의 이름표. 시간표에 없는 역이면 None.

    같은 역을 두 번 지나는 열차면, 시간표 시각이 실시간 시각과 가까운 쪽으로 본다.
    예) 6205번이 16:34에 응암에 있음 → 응암 16:22:30이 아니라 응암(2) 16:35:00
    """
    station = station_name(train["statnNm"])
    keys = [key for key in ride.get("own", ride["stops"]) if timetable.name_of(key) == station]
    return min(keys, key=lambda key: abs(timetable.at(day, ride["stops"][key]) - received_at(train)), default=None)


def reaches(ride: dict, end_station: str, alight_key: str | None) -> bool:
    """실시간의 종착역이 end_station인 열차가 alight_key까지 가는지. alight_key가 None이면 이 번호의 마지막 역까지 가는지"""
    own = ride.get("own", list(ride["stops"]))
    ends = [key for key in own if timetable.name_of(key) == end_station]
    if not ends:
        return False
    if ends[-1] == own[-1]:
        return True   # 시간표대로 끝까지 간다 → 번호만 바꾸어 계속 달리는 구간도 간다
    return alight_key is not None and ride["stops"][ends[-1]] >= ride["stops"][alight_key]


def lateness(train: dict, ride: dict, day: date, now: datetime) -> timedelta | None:
    """달리는 열차가 지금 있는 역에 시간표보다 얼마나 늦게 왔는지 (빠르면 음수). 실시간 위치를 쓸 수 없으면 None.

    예) 군자에 20:01 도착, 시간표는 군자 20:00 → 1분 늦음
    """
    stops = ride["stops"]
    first = next(iter(stops))
    station = live_key(train, ride, day)
    start = timetable.at(day, stops[first])
    if station is None or now < start:
        return None   # 시간표에 없는 역이거나, 아직 떠날 시각이 아님 (종점에서 다음 번호를 달고 기다리는 열차)
    if station == first and train["trainSttus"] != "2":
        return now - start   # 떠날 시각이 지났는데 아직 첫 역에 있다 → 아무리 빨라도 "지금" 떠난다
    came = received_at(train) + timedelta(minutes=config.STATUS_ADJUST_MIN.get(train["trainSttus"], 0))
    late = came - timetable.at(day, stops[station])
    return late if late >= -timedelta(minutes=config.TOO_EARLY_MIN) else None


def late_at(ride: dict, here: str, late: timedelta, target: str) -> timedelta:
    """here역에 late만큼 늦게 온 열차가, target역에는 얼마나 늦게 올지.

    출발 시각을 저장하지 않은 노선(급행이 없는 서울교통공사 노선)은 끝까지 똑같이 늦는다고 본다.
    출발 시각을 아는 노선은 역을 하나씩 지나며 두 가지를 따진다.
      1) 오래 서는 역에서는 보통 시간(30초)만 서고 떠나 지연을 줄일 수 있다
         예) 5분 서는 역에 6분 늦게 옴 → 30초만 서고 떠남 → 1분 30초 늦음
         번호를 바꾸는 역(2호선 성수)은 30초 대신 실제로 잰 시간(join_stop_sec)만큼 선다고 본다
      2) 시간표보다 일찍 떠나지는 않는다. 예) 2분 일찍 옴 → 시간표 시각까지 기다림 → 0분
    """
    order = list(ride["stops"])
    for name in order[order.index(here):order.index(target)]:   # target을 이미 지났으면 도는 역이 없다
        leave = ride.get("leaves", {}).get(name)
        if leave is not None:
            stay = leave - ride["stops"][name]
            if "after" in ride and name == ride["own"][-1]:
                can_save = stay - ride["join_stop_sec"]   # 번호를 바꾸는 역. 모자라면 음수 → 그만큼 더 늦는다
            else:
                can_save = max(0, stay - config.NORMAL_STOP_SEC)
            late = max(timedelta(0), late - timedelta(seconds=can_save))
    return late


def arrivals(leg: dict, now: datetime, live: list[dict] | None) -> list[dict]:
    """경로의 구간(leg) 하나를 받아, 그 구간의 타는 역에 오는 열차 목록을 돌려준다.

    live = 그 노선의 get_positions 결과. None(받지 못함)이면 시간표만으로 계산한다.
    방향은 적지 않아도 된다. 타는 역과 내리는 역으로 알아낸다. 역 이름에 괄호가 붙어 있어도 된다.
    열차 하나의 모양:
        at          타는 역 도착 (예상) 시각
        alight_at   내리는 역 도착 (예상) 시각. 모르면 None
        train_no    열차 번호. 예) "5142"
        status      "live" 실시간 / "timetable" 출발 전이라 시간표 / "unknown" 확인 안 됨 /
                    "no_live" 실시간을 받지 못해서 시간표
        delay_min   시간표보다 몇 분 늦는지. 모르면 None
        station     열차가 지금 있는 역. 모르면 None
        stops_away  타는 역까지 남은 정거장 수. 모르면 None
        gone        타는 역을 이미 떠났는지
    """
    line, board, alight = leg["line"], station_name(leg["board"]), station_name(leg["alight"])
    if line in config.LINES and timetable.line_trains(line, now):
        return line_arrivals(line, board, alight, now, live, leg.get("express_only", False), leg.get("via"))
    # 시간표가 없는 노선이나 역이면, 틀린 시각을 보여 주지 않고 멈춘다
    raise ValueError(f"도착 시각을 계산할 수 없는 구간입니다: {line} {board} → {alight}")


def average_delay(trains: list[dict]) -> int | None:
    """지금 오는 중인 열차들이 평균 몇 분 늦는지. 알 수 없으면 None."""
    delays = [t["delay_min"] for t in trains if t["delay_min"] is not None and not t["gone"]]
    return round(sum(delays) / len(delays)) if delays else None


# uv run python subway.py 로 실행하면 지금 실제 데이터를 출력해 본다 (확인용)
if __name__ == "__main__":
    now = datetime.now(KST)
    for line, board, alight in (("5호선", "장한평", "왕십리"), ("경의중앙선", "왕십리", "이촌")):
        print(line, board, "→", alight)
        for x in line_arrivals(line, board, alight, now, get_positions(line))[:12]:
            print("  ", x["at"].strftime("%H:%M:%S"), x["alight_at"].strftime("%H:%M:%S"), x["train_no"], x["status"], x["station"], x["delay_min"])
