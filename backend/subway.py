# 서울시 지하철 API에서 데이터를 가져와서, 계산에 쓰기 좋은 "도착 시각 목록"으로 손질하는 파일
# 5호선과 경의중앙선 모두 "실시간 위치 API"로 열차가 지금 있는 역을 알아낸 뒤,
# 역별 소요시간을 더해서 도착 시각을 추정한다.
# 아직 출발하지 않은 열차는 저장해 둔 시간표(timetable.py)에서 가져온다.

import os
import threading
import time
from datetime import datetime, timedelta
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

    target: 우리가 탈 역 (5호선은 "장한평", 경의중앙선은 "왕십리")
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


def line5_minutes(train: dict) -> float | None:
    """5호선 열차가 장한평에 오기까지 몇 분 남았는지. 이미 지났으면 음수, 해당 없으면 None.

    예) 군자에 도착 → 2.5 (2.5분 뒤 도착)
        답십리에 도착 → −2 (2분 전에 장한평을 지남)
    """
    station = station_name(train["statnNm"])
    adjust = config.STATUS_ADJUST_MIN.get(train["trainSttus"], 0)
    if station == config.LINE5_STATION and train["trainSttus"] == "2":
        return adjust                            # 장한평을 막 떠남 → 약 1분 전에 도착했음
    if station in config.LINE5_FROM_JANGHANPYEONG:
        # 답십리 "전역출발"이면 아직 답십리에 닿기 전이라 덜 지났다 → −2 + 1 = −1분
        return -config.LINE5_FROM_JANGHANPYEONG[station] + adjust
    return minutes_left(train, config.LINE5_STATION, config.LINE5_TO_JANGHANPYEONG)


def line5_arrivals(now: datetime) -> list[dict]:
    """장한평역에 오는 5호선(방화행) 열차 목록, 오늘 막차까지. 열차 하나의 모양은 arrivals 설명 참고.

    이미 장한평을 지난 열차도 넣는다. 그래야 지나간 계획이 목록에서 바로 사라지지 않는다.
    """
    planned = timetable.line5_today(now)
    result = []
    seen = set()   # 실시간으로 보이는 열차 번호
    for t in get_positions(config.LINE5_LINE_NAME):
        if t["updnLine"] != config.LINE5_POS_UPDN:
            continue
        seen.add(t["trainNo"])
        minutes = line5_minutes(t)
        if minutes is None:
            continue
        arrive = received_at(t) + timedelta(minutes=minutes)
        # 출발역(하남검단산, 마천)에 서 있는 열차는 아직 떠나지 않았다.
        # 아무리 빨라도 "지금" 떠난다고 보고, 시간표보다 일찍 오지도 않는다고 본다.
        if station_name(t["statnNm"]) in config.LINE5_FIRST_STATIONS:
            arrive = max(arrive, now + timedelta(minutes=minutes))
            if t["trainNo"] in planned:
                arrive = max(arrive, planned[t["trainNo"]]["at"])
        # 5호선은 지연과 남은 정거장을 계산하지 않는다 → None
        result.append({"at": arrive, "station": t["statnNm"], "stops_away": None, "train_no": t["trainNo"],
                       "status": "live", "delay_min": None})

    # 아직 출발하지 않은 열차는 시간표대로 넣는다.
    # 이미 출발했어야 하는데 안 보이는 열차는, 없을 수도 있으니 뺀다.
    grace = timedelta(minutes=config.NOT_SEEN_AFTER_MIN)
    for no, p in planned.items():
        ride = timedelta(minutes=config.LINE5_TO_JANGHANPYEONG.get(p["start"], 0))
        if no not in seen and p["at"] - ride + grace >= now:
            result.append({"at": p["at"], "station": None, "stops_away": None, "train_no": no,
                           "status": "timetable", "delay_min": None})
    return sorted(result, key=lambda x: x["at"])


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
        result.append({"at": p["at"], "station": None, "stops_away": None, "train_no": no,
                       "status": "timetable" if p["start_at"] + grace >= now else "unknown", "delay_min": None})
    return sorted(result, key=lambda x: x["at"])


def arrivals(leg: dict, now: datetime) -> list[dict]:
    """경로의 구간(leg) 하나를 받아, 그 구간의 타는 역에 오는 열차 목록을 돌려준다.

    노선마다 지연을 계산하는 방법이 달라서, 노선에 맞는 함수를 골라 부른다.
    어느 함수든 열차 하나의 모양은 같다:
        at          타는 역 도착 (예상) 시각
        train_no    열차 번호. 예) "5142"
        status      "live" 실시간 / "timetable" 시간표 / "unknown" 확인 안 됨
        delay_min   시간표보다 몇 분 늦는지. 모르면 None
        station     열차가 지금 있는 역. 모르면 None
        stops_away  타는 역까지 남은 정거장 수. 모르면 None
    """
    place = (leg["line"], leg["board"], leg["direction"])
    if place == (config.LINE5_LINE_NAME, config.LINE5_STATION, config.LINE5_POS_UPDN):
        return line5_arrivals(now)
    if place == (config.GYEONGUI_LINE_NAME, config.GYEONGUI_STATION, config.GYEONGUI_POS_UPDN):
        return gyeongui_arrivals(now)
    # 소요시간 표가 없는 역이나 방향이면, 틀린 시각을 보여 주지 않고 멈춘다
    raise ValueError(f"도착 시각을 계산할 수 없는 구간입니다: {place}")


def average_delay(trains: list[dict]) -> int | None:
    """지금 오는 중인 열차들이 평균 몇 분 늦는지. 알 수 없으면 None."""
    delays = [t["delay_min"] for t in trains if t["delay_min"] is not None]
    return round(sum(delays) / len(delays)) if delays else None


# uv run python subway.py 로 실행하면 지금 실제 데이터를 출력해 본다 (확인용)
if __name__ == "__main__":
    now = datetime.now(KST)
    print("5호선 장한평:", [x["at"].strftime("%H:%M:%S") for x in line5_arrivals(now)])
    print("경의중앙 왕십리:", [(g["at"].strftime("%H:%M:%S"), g["station"], g["stops_away"])
                            for g in gyeongui_arrivals(now)])
