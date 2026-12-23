# 서울시 지하철 API에서 데이터를 가져와서, 계산에 쓰기 좋은 "도착 시각 목록"으로 손질하는 파일
# 5호선과 경의중앙선 모두 "실시간 위치 API"로 열차가 지금 있는 역을 알아낸 뒤,
# config.py의 역별 소요시간 표를 더해서 도착 시각을 추정한다.

import os
import threading
import time
from datetime import datetime, timedelta
from urllib.parse import quote
from zoneinfo import ZoneInfo

import requests
from dotenv import load_dotenv

import config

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


def line5_arrivals(now: datetime) -> list[datetime]:
    """5호선(방화행) 열차들의 장한평 도착 시각. 예) [19:58:00, 20:03:30, 20:10:12, ...]

    이미 장한평을 지난 열차도 넣는다. 그래야 지나간 계획이 목록에서 바로 사라지지 않는다.
    """
    result = []
    for t in get_positions(config.LINE5_LINE_NAME):
        if t["updnLine"] != config.LINE5_POS_UPDN:
            continue
        minutes = line5_minutes(t)
        if minutes is None:
            continue
        start = received_at(t)
        # 출발역(하남검단산, 마천)에 서 있는 열차는 아직 떠나지 않았다.
        # 몇 분 전 정보일 수 있으니, 아무리 빨라도 "지금" 떠난다고 보고 센다.
        if station_name(t["statnNm"]) in config.LINE5_FIRST_STATIONS:
            start = max(start, now)
        result.append(start + timedelta(minutes=minutes))
    return sorted(result)


def stops_away(station: str) -> int:
    """왕십리까지 몇 정거장 남았는지. 표가 청량리(1) → 회기(2) → … 순서로 적혀 있어서 순서로 센다.

    예) "청량리" → 1, "회기" → 2, "왕십리" → 0
    """
    if station == config.GYEONGUI_STATION:
        return 0
    return list(config.GYEONGUI_TO_WANGSIMNI).index(station) + 1


def gyeongui_arrivals() -> list[dict]:
    """왕십리역에 들어올 경의중앙선(이촌 방향) 열차 목록.

    예) [{"at": 20:30:22(시각), "station": "회기", "stops_away": 2, "train_no": "5142"}, ...]
    """
    result = []
    for t in get_positions(config.GYEONGUI_LINE_NAME):
        # 위치 API는 방향을 숫자로 준다: "0" = 상행(왕십리 → 이촌 쪽)
        if t["updnLine"] == config.GYEONGUI_POS_UPDN:
            minutes = minutes_left(t, config.GYEONGUI_STATION, config.GYEONGUI_TO_WANGSIMNI)
            if minutes is not None:
                result.append({
                    "at": received_at(t) + timedelta(minutes=minutes),  # 왕십리 도착 예상 시각
                    "station": t["statnNm"],                             # 지금 있는 역
                    "stops_away": stops_away(t["statnNm"]),              # 왕십리까지 정거장 수
                    "train_no": t["trainNo"],                            # 열차 번호 (예: "5142")
                })
    return sorted(result, key=lambda x: x["at"])


# uv run python subway.py 로 실행하면 지금 실제 데이터를 출력해 본다 (확인용)
if __name__ == "__main__":
    now = datetime.now(KST)
    print("5호선 장한평:", [x.strftime("%H:%M:%S") for x in line5_arrivals(now)])
    print("경의중앙 왕십리:", [(g["at"].strftime("%H:%M:%S"), g["station"], g["stops_away"])
                            for g in gyeongui_arrivals()])
