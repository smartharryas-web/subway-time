# 서울시 지하철 API에서 데이터를 가져와서, 계산에 쓰기 좋은 "도착 시각 목록"으로 손질하는 파일
#   5호선     → 역별 시간표 API (시간표대로 온다고 본다)
#   경의중앙선 → 실시간 위치 API (자주 늦어서 실제 위치로 추정)

import os
from datetime import date, datetime, timedelta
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
TIMETABLE_URL = "http://openapi.seoul.go.kr:8088"          # 시간표 API 주소


# ─────────────────────────────────────────────
# 1) API 호출 (가져오기)
# ─────────────────────────────────────────────
def fetch_timetable(station_cd: str, week_tag: str, inout: str) -> list[dict]:
    """[역별 시간표 API] 역 코드, 요일 종류, 방향을 넣으면 그 역의 하루치 시간표를 돌려준다.

    week_tag: "1" 평일, "2" 토요일, "3" 일요일·공휴일
    inout:    "1" 상행, "2" 하행
    예) fetch_timetable("2544", "1", "1") → [{"ARRIVETIME": "20:03:30", "SUBWAYENAME": "방화", ...}, ...]
    """
    if not API_KEY:
        raise RuntimeError(".env 파일에 SEOUL_SUBWAY_KEY가 없습니다.")
    # 이 API는 주소가 다르다: openapi.seoul.go.kr:8088 (하루 약 200건이라 400건까지 받는다)
    url = (f"{TIMETABLE_URL}/{API_KEY}/json/SearchSTNTimeTableByIDService/"
           f"1/400/{station_cd}/{week_tag}/{inout}/")
    res = requests.get(url, timeout=10)
    return res.json()["SearchSTNTimeTableByIDService"]["row"]


def fetch_positions(line_name: str) -> list[dict]:
    """[실시간 위치 API] 노선 이름을 넣으면, 그 노선을 달리는 '모든' 열차의 현재 위치를 돌려준다.

    예) fetch_positions("경의중앙선") → [{"trainNo": "5096", "statnNm": "망우", ...}, ...]
    """
    if not API_KEY:
        raise RuntimeError(".env 파일에 SEOUL_SUBWAY_KEY가 없습니다.")
    url = f"{BASE_URL}/{API_KEY}/json/realtimePosition/0/100/{quote(line_name)}"
    res = requests.get(url, timeout=5)
    return res.json().get("realtimePositionList", [])


# ─────────────────────────────────────────────
# 2) 손질하기 (API 응답 → 도착 시각 목록)
# ─────────────────────────────────────────────
def received_at(train: dict) -> datetime:
    """API가 이 정보를 만든 시각(recptnDt). 남은 시간은 이 시각부터 센다.

    예) "2026-12-16 11:18:41" → 2026-12-16 11:18:41 (한국 시간)
    """
    return datetime.strptime(train["recptnDt"], "%Y-%m-%d %H:%M:%S").replace(tzinfo=KST)


def service_day(now: datetime) -> date:
    """지하철 운행 기준 날짜. 새벽 4시 전이면 아직 '어제' 운행이 이어지는 중이다.

    예) 12월 21일 00:30 → 12월 20일 (막차는 어제 시간표에 "24:30"처럼 적혀 있음)
    """
    if now.hour < 4:
        return (now - timedelta(days=1)).date()
    return now.date()


def week_tag(day: date) -> str:
    """그날 쓸 시간표 종류. 평일 "1", 토요일 "2", 일요일·공휴일 "3"."""
    if day.isoformat() in config.HOLIDAYS or day.weekday() == 6:  # weekday(): 월0 … 일6
        return "3"
    if day.weekday() == 5:
        return "2"
    return "1"


_timetable_cache = {}  # 시간표는 하루 동안 안 바뀌니까, 한 번 받아 오면 저장해 두고 다시 쓴다


def line5_arrivals(now: datetime) -> list[datetime]:
    """장한평역 5호선(방화행) 시간표상 도착 시각 목록 (오늘 운행분 전체)."""
    day = service_day(now)
    tag = week_tag(day)
    key = (day, tag)
    if key not in _timetable_cache:
        rows = fetch_timetable(config.LINE5_STATION_CD, tag, config.LINE5_INOUT)
        _timetable_cache.clear()      # 지난 날짜 것은 버린다
        _timetable_cache[key] = rows

    result = []
    midnight = datetime(day.year, day.month, day.day, tzinfo=KST)  # 운행 날짜 0시
    for r in _timetable_cache[key]:
        # "20:03:30" → 20시간 3분 30초. 자정 넘은 열차는 "24:15:50"처럼 24를 넘겨 적혀 있다.
        h, m, sec = map(int, r["ARRIVETIME"].split(":"))
        result.append(midnight + timedelta(hours=h, minutes=m, seconds=sec))
    return sorted(result)


def gyeongui_minutes(train: dict) -> float | None:
    """실시간 위치 정보 1건을 보고, 왕십리까지 몇 분 남았는지 추정한다. 해당 없으면 None.

    statnNm    = 열차가 지금 있는(또는 막 도착하려는) 역
    trainSttus = 상태 ("0" 진입, "1" 도착, "2" 출발, "3" 전역출발)
    예) statnNm="운길산", trainSttus="1" → 표에서 운길산 = 35분
        statnNm="운길산", trainSttus="2" → 35 − 1 = 34분
    """
    station = train["statnNm"]
    if station == config.GYEONGUI_STATION:      # 지금 왕십리에 있는 열차
        if train["trainSttus"] == "2":
            return None                          # 이미 출발함 → 못 탐
        return 0                                 # 진입·도착 중 → 지금 와 있음
    # 표에 있는 역(청량리~용문)에 있을 때만 왕십리로 오는 중이다.
    # 표에 없는 역(응봉, 옥수 …)이면 이미 왕십리를 지나간 열차라서 뺀다.
    if station not in config.GYEONGUI_TO_WANGSIMNI:
        return None
    # 왕십리까지 못 가고 끝나는 열차(예: 청량리행)는 뺀다. statnTnm = 종착역
    if train.get("statnTnm") in config.GYEONGUI_TO_WANGSIMNI:
        return None
    # 열차 상태로 보정. 예) 망우 11분인데 "2"(출발) → 11 − 1 = 10분
    minutes = config.GYEONGUI_TO_WANGSIMNI[station] + config.STATUS_ADJUST_MIN.get(train["trainSttus"], 0)
    return max(minutes, 0)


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
    for t in fetch_positions(config.GYEONGUI_LINE_NAME):
        # 위치 API는 방향을 숫자로 준다: "0" = 상행(왕십리 → 이촌 쪽)
        if t["updnLine"] == config.GYEONGUI_POS_UPDN:
            minutes = gyeongui_minutes(t)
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
    upcoming = [x for x in line5_arrivals(now) if x >= now][:5]  # 지금 이후 5대만
    print("5호선 장한평(시간표):", [x.strftime("%H:%M:%S") for x in upcoming])
    print("경의중앙 왕십리:", [(g["at"].strftime("%H:%M:%S"), g["station"], g["stops_away"])
                            for g in gyeongui_arrivals()])
