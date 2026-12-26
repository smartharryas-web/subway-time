# 서울시 지하철 API에서 데이터를 가져와서, 계산에 쓰기 좋은 "도착 시각 목록"으로 손질하는 파일
# 모든 노선은 "실시간 위치 API"로 열차가 지금 있는 역을 알아낸 뒤, 타는 역까지 걸리는 시간을 더해서 도착 시각을 추정한다.
#   5호선:     그 열차의 시간표에서 두 역의 차이를 쓴다. 어느 역이든 된다 → line_arrivals
#   경의중앙선: 왕십리 기준 소요시간 표를 쓴다 → gyeongui_arrivals
# 아직 출발하지 않은 열차는 저장해 둔 시간표(timetable.py)에서 가져온다.

import os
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
def fetch_positions(line_name: str) -> list[dict]:
    """[실시간 위치 API] 노선 이름을 넣으면, 그 노선을 달리는 '모든' 열차의 현재 위치를 돌려준다.

    예) fetch_positions("경의중앙선") → [{"trainNo": "5096", "statnNm": "망우", ...}, ...]
    """
    if not API_KEY:
        raise RuntimeError(".env 파일에 SEOUL_SUBWAY_KEY가 없습니다.")
    url = f"{BASE_URL}/{API_KEY}/json/realtimePosition/0/100/{quote(line_name)}"
    res = requests.get(url, timeout=5)
    return res.json().get("realtimePositionList", [])


_cache = {}                      # 노선 이름 → (받은 때, 열차 목록)
_cache_lock = threading.Lock()   # 자물쇠: 여러 요청이 동시에 와도 한 명만 API를 부르고, 나머지는 기다렸다가 같이 쓴다


def get_positions(line_name: str) -> list[dict]:
    """fetch_positions와 같지만, 20초(POSITION_CACHE_SEC) 안에 받은 것이 있으면 API를 다시 부르지 않는다.

    예) 20:00:00에 A가 열면 API 호출 → 20:00:10에 B가 열면 A가 받은 것을 같이 씀
    오류가 나면 저장하지 않으므로, 다음 요청 때 다시 시도한다.
    """
    with _cache_lock:
        saved = _cache.get(line_name)
        if saved and time.monotonic() - saved[0] < config.POSITION_CACHE_SEC:
            return saved[1]
        rows = fetch_positions(line_name)
        _cache[line_name] = (time.monotonic(), rows)
        return rows


# ─────────────────────────────────────────────
# 2) 손질하기 (API 응답 → 도착 시각 목록)
# ─────────────────────────────────────────────
def received_at(train: dict) -> datetime:
    """API가 이 정보를 만든 시각(recptnDt). 남은 시간은 이 시각부터 센다.

    예) "2026-12-16 11:18:41" → 2026-12-16 11:18:41 (한국 시간)
    """
    return datetime.strptime(train["recptnDt"], "%Y-%m-%d %H:%M:%S").replace(tzinfo=KST)


def station_name(raw: str) -> str:
    """역 이름 뒤에 붙는 괄호 설명을 뗀다. 예) "군자(능동)" → "군자" """
    return raw.split("(")[0]


def minutes_left(train: dict, target: str, table: dict) -> float | None:
    """실시간 위치 정보 1건을 보고, target 역까지 몇 분 남았는지 추정한다. 해당 없으면 None.

    target: 우리가 탈 역 (경의중앙선 "왕십리")
    table:  "역 → target 소요시간(분)" 표. 표에 있는 역 = target으로 오는 중인 열차
    statnNm    = 열차가 지금 있는(또는 막 도착하려는) 역
    trainSttus = 상태 ("0" 진입, "1" 도착, "2" 출발, "3" 전역출발)
    예) 경의중앙선 statnNm="운길산", trainSttus="1" → 표에서 운길산 = 35분
                  statnNm="운길산", trainSttus="2" → 35 − 1 = 34분
    """
    station = station_name(train["statnNm"])
    adjust = config.STATUS_ADJUST_MIN.get(train["trainSttus"], 0)
    if station == target:                        # 지금 target 역에 있는 열차
        if train["trainSttus"] == "2":
            return None                          # 이미 출발함 → 못 탐
        return max(adjust, 0)                    # 진입·도착 중 → 0분, 앞 역을 막 떠남 → 1분
    # 표에 없는 역이면 이미 target을 지나간 열차라서 뺀다. (예: 경의중앙선 응봉)
    if station not in table:
        return None
    # target까지 못 가고 끝나는 열차(예: 경의중앙선 청량리행)는 뺀다. statnTnm = 종착역
    if station_name(train.get("statnTnm") or "") in table:
        return None
    # 열차 상태로 보정. 예) 망우 11분인데 "2"(출발) → 11 − 1 = 10분
    return max(table[station] + adjust, 0)


def line_arrivals(line: str, board: str, alight: str, now: datetime) -> list[dict]:
    """시간표에 모든 역이 있는 노선(지금은 5호선)에서, board에서 타 alight에서 내릴 수 있는 열차 목록. 오늘 막차까지.

    방향은 시간표에서 저절로 정해진다: board를 먼저, alight를 나중에 지나는 열차만 고른다.
    그래서 alight 전에 끝나는 열차와 다른 갈래로 가는 열차도 함께 빠진다.
    이미 board를 지난 열차도 넣는다. 그래야 지나간 계획이 목록에서 바로 사라지지 않는다.
    열차 하나의 모양은 arrivals 설명 참고.
    """
    rides = {no: t for no, t in timetable.line_trains(line, now).items()
             if board in t["stops"] and alight in t["stops"] and t["stops"][board] < t["stops"][alight]}
    if not rides:
        raise ValueError(f"갈아타지 않고 갈 수 없는 구간입니다: {line} {board} → {alight}")

    day = timetable.service_day(now)
    result = []
    seen = set()   # 실시간 위치로 계산한 열차 번호
    for t in get_positions(line):
        # 시간표에 없는 열차는 뺀다. 어느 역에 언제 서는지 몰라서 시각을 지어내야 하기 때문이다.
        # 틀린 시각을 보면 열차를 놓치지만, 한 대가 안 보이면 다음 열차를 타면 된다
        ride = rides.get(t["trainNo"])
        if ride is None or ride["updn"] != t["updnLine"]:
            continue
        late = lateness(t, ride["stops"], day, now)
        if late is None:
            continue
        seen.add(t["trainNo"])
        # 종착역이 시간표와 다르면(도중에 끝나게 바뀐 열차) 내리는 역까지 가는지 확인한다
        end = ride["stops"].get(station_name(t["statnTnm"]))
        if end is None or end < ride["stops"][alight]:
            continue
        order = list(ride["stops"])
        away = order.index(board) - order.index(station_name(t["statnNm"]))
        result.append({
            "at": timetable.at(day, ride["stops"][board]) + late,
            "alight_at": timetable.at(day, ride["stops"][alight]) + late,
            "train_no": t["trainNo"], "status": "live",
            "delay_min": max(0, round(late.total_seconds() / 60)),
            "station": t["statnNm"], "stops_away": away if away >= 0 else None,   # 이미 지났으면 None
        })

    # 아직 출발하지 않은 열차는 시간표대로 넣는다.
    # 이미 출발했어야 하는데 안 보이는 열차는, 없을 수도 있으니 뺀다.
    grace = timedelta(minutes=config.NOT_SEEN_AFTER_MIN)
    for no, ride in rides.items():
        start = timetable.at(day, next(iter(ride["stops"].values())))
        if no not in seen and start + grace >= now:
            result.append({"at": timetable.at(day, ride["stops"][board]),
                           "alight_at": timetable.at(day, ride["stops"][alight]),
                           "train_no": no, "status": "timetable", "delay_min": None,
                           "station": None, "stops_away": None})
    return sorted(result, key=lambda x: x["at"])


def lateness(train: dict, stops: dict[str, int], day: date, now: datetime) -> timedelta | None:
    """달리는 열차가 시간표보다 얼마나 늦는지 (빠르면 음수). 실시간 위치를 쓸 수 없으면 None.

    지금 있는 역에 온 시각 − 그 역의 시간표 시각. 뒤에 오는 역들도 똑같이 늦는다고 본다.
    → "지금 있는 역에서 타는 역까지, 그 열차의 시간표상 차이"를 더하는 것과 같다.
    예) 군자에 20:01 도착, 시간표는 군자 20:00 · 장한평 20:02 → 1분 늦음 → 장한평 20:03
    """
    first = next(iter(stops))
    station = station_name(train["statnNm"])
    start = timetable.at(day, stops[first])
    if station not in stops or now < start:
        return None   # 시간표에 없는 역이거나, 아직 떠날 시각이 아님 (종점에서 다음 번호를 달고 기다리는 열차)
    if station == first and train["trainSttus"] != "2":
        return now - start   # 떠날 시각이 지났는데 아직 첫 역에 있다 → 아무리 빨라도 "지금" 떠난다
    came = received_at(train) + timedelta(minutes=config.STATUS_ADJUST_MIN.get(train["trainSttus"], 0))
    late = came - timetable.at(day, stops[station])
    return late if late >= -timedelta(minutes=config.TOO_EARLY_MIN) else None


def stops_away(station: str) -> int:
    """왕십리까지 몇 정거장 남았는지. 표가 청량리(1) → 회기(2) → … 순서로 적혀 있어서 순서로 센다.

    예) "청량리" → 1, "회기" → 2, "왕십리" → 0
    """
    if station == config.GYEONGUI_STATION:
        return 0
    stations = list(config.GYEONGUI_TO_WANGSIMNI) + ["지평"]   # 지평 = 용문 다음 역 (소요시간 표에는 없음)
    return stations.index(station) + 1


def gyeongui_live(train: dict, planned: dict | None) -> dict | None:
    """달리는 경의중앙선 열차 1대의 왕십리 도착 예상. 탈 수 없는 열차면 None.

    planned: 같은 번호 열차의 오늘 시간표 (없으면 None)
    """
    minutes = minutes_left(train, config.GYEONGUI_STATION, config.GYEONGUI_TO_WANGSIMNI)
    station = station_name(train["statnNm"])
    in_plan = planned is not None and station in planned["left"]
    if in_plan and station_name(train.get("statnTnm") or "") not in config.GYEONGUI_TO_WANGSIMNI:
        # 시간표에 있는 열차면, 어림값 표보다 정확한 "그 열차의" 소요시간을 쓴다.
        # 시간표보다 일찍 떠나지는 않으므로, 둘 중 늦은 쪽이 도착 예상 시각이다.
        adjust = timedelta(minutes=config.STATUS_ADJUST_MIN.get(train["trainSttus"], 0))
        arrive = max(received_at(train) + adjust + timedelta(seconds=planned["left"][station]), planned["at"])
    elif minutes is not None:
        arrive = received_at(train) + timedelta(minutes=minutes)
    else:
        return None
    return {
        "at": arrive,                          # 왕십리 도착 예상 시각
        "alight_at": None,                     # 내리는 역 도착 시각은 아직 계산하지 않는다
        "station": train["statnNm"],           # 지금 있는 역
        "stops_away": stops_away(station),     # 왕십리까지 정거장 수
        "train_no": train["trainNo"],          # 열차 번호 (예: "5142")
        "status": "live",                      # 실시간 위치로 계산함
        # 시간표보다 몇 분 늦는지. 예) 시간표 20:30, 예상 20:36 → 6
        "delay_min": max(0, round((arrive - planned["at"]).total_seconds() / 60)) if planned else None,
    }


def gyeongui_arrivals(now: datetime) -> list[dict]:
    """왕십리역에 들어올 경의중앙선(이촌 방향) 열차 목록, 오늘 막차까지.

    status: "live"      달리는 중 → 실시간 위치로 계산
            "timetable" 아직 출발 전 → 시간표 그대로 (지연을 알 수 없다)
            "unknown"   출발했어야 하는데 안 보임 → 시간표 시각이지만 늦거나 안 올 수 있다
    """
    planned = timetable.gyeongui_today(now)
    result = []
    seen = set()
    for t in get_positions(config.GYEONGUI_LINE_NAME):
        # 위치 API는 방향을 숫자로 준다: "0" = 상행(왕십리 → 이촌 쪽)
        if t["updnLine"] == config.GYEONGUI_POS_UPDN:
            seen.add(t["trainNo"])
            live = gyeongui_live(t, planned.get(t["trainNo"]))
            if live:
                result.append(live)

    grace = timedelta(minutes=config.NOT_SEEN_AFTER_MIN)
    for no, p in planned.items():
        if no in seen or p["at"] < now:
            continue
        result.append({"at": p["at"], "alight_at": None, "station": None, "stops_away": None, "train_no": no,
                       "status": "timetable" if p["start_at"] + grace >= now else "unknown", "delay_min": None})
    return sorted(result, key=lambda x: x["at"])


def arrivals(leg: dict, now: datetime) -> list[dict]:
    """경로의 구간(leg) 하나를 받아, 그 구간의 타는 역에 오는 열차 목록을 돌려준다.

    노선마다 가진 시간표가 달라서, 노선에 맞는 함수를 골라 부른다.
    방향은 적지 않아도 된다. 타는 역과 내리는 역으로 알아낸다. 역 이름에 괄호가 붙어 있어도 된다.
    어느 함수든 열차 하나의 모양은 같다:
        at          타는 역 도착 (예상) 시각
        alight_at   내리는 역 도착 (예상) 시각. 모르면 None
        train_no    열차 번호. 예) "5142"
        status      "live" 실시간 / "timetable" 시간표 / "unknown" 확인 안 됨
        delay_min   시간표보다 몇 분 늦는지. 모르면 None
        station     열차가 지금 있는 역. 모르면 None
        stops_away  타는 역까지 남은 정거장 수. 모르면 None
    """
    line, board, alight = leg["line"], station_name(leg["board"]), station_name(leg["alight"])
    if timetable.line_trains(line, now):
        return line_arrivals(line, board, alight, now)
    if (line, board, alight) == (config.GYEONGUI_LINE_NAME, config.GYEONGUI_STATION, "이촌"):
        return gyeongui_arrivals(now)
    # 시간표가 없는 노선이나 역이면, 틀린 시각을 보여 주지 않고 멈춘다
    raise ValueError(f"도착 시각을 계산할 수 없는 구간입니다: {line} {board} → {alight}")


def average_delay(trains: list[dict]) -> int | None:
    """지금 오는 중인 열차들이 평균 몇 분 늦는지. 알 수 없으면 None."""
    delays = [t["delay_min"] for t in trains if t["delay_min"] is not None]
    return round(sum(delays) / len(delays)) if delays else None


# uv run python subway.py 로 실행하면 지금 실제 데이터를 출력해 본다 (확인용)
if __name__ == "__main__":
    now = datetime.now(KST)
    print("5호선 장한평:", [x["at"].strftime("%H:%M:%S") for x in line_arrivals("5호선", "장한평", "왕십리", now)])
    print("경의중앙 왕십리:", [(g["at"].strftime("%H:%M:%S"), g["station"], g["stops_away"])
                            for g in gyeongui_arrivals(now)])
