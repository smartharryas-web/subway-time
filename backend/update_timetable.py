# 하루 시간표를 받아서 timetable.json으로 저장하는 도구 (서비스와 별개)
# 실행(backend 폴더에서): uv run python update_timetable.py
#
# 시간표는 자주 바뀌지 않으므로, 파일로 저장해 코드와 함께 올린다.
# → 사이트는 이 파일만 읽는다. 시간표 키(RAIL_API_KEY)가 만료돼도 사이트는 계속 돌아간다.
# → 시간표가 개편되면 이 도구를 한 번 다시 실행하고 커밋하면 된다. (이때만 키가 필요)

import json
import os
from concurrent.futures import ThreadPoolExecutor
from datetime import date

import requests

import config
import subway   # .env를 읽어 준다
from timetable import FILE, to_sec

RAIL_KEY = (os.getenv("RAIL_API_KEY") or "").strip()
RAIL_URL = "https://openapi.kric.go.kr/openapi/trainUseInfo/subwayTimetable"
SEOUL_URL = "http://openapi.seoul.go.kr:8088"

# 철도 데이터 포털의 경의중앙선 역 코드: K111 이촌, K112 서빙고, … K138 지평
# 왕십리(K116)와 청량리(K117)는 데이터가 비어 있어서 뺐다. (2026-12-23 확인)
STATIONS = {"K111": "이촌", "K115": "응봉", "K118": "회기", "K119": "중랑", "K120": "상봉", "K121": "망우",
            "K122": "양원", "K123": "구리", "K124": "도농", "K125": "양정", "K126": "덕소", "K127": "도심",
            "K128": "팔당", "K129": "운길산", "K130": "양수", "K131": "신원", "K132": "국수", "K133": "아신",
            "K134": "오빈", "K135": "양평", "K136": "원덕", "K137": "용문", "K138": "지평"}
DAY_CODES = {"평일": "8", "휴일": "9"}   # 토요일("7")은 데이터가 없다 → 휴일 시간표를 쓴다

WANGSIMNI_TO_EUNGBONG = 180   # 왕십리 → 응봉 약 3분 (실측 2.3~3.5분)
NORMAL_STOP = 30              # 보통 역에 서 있는 시간(초). 이보다 오래 서면 늦었을 때 줄일 수 있는 시간이다
HOEGI_TO_EUNGBONG = 630       # 회기 → 응봉 보통 10분 30초


def fetch_rail(job: tuple[str, str]) -> list[dict]:
    station_code, day_code = job
    res = requests.get(RAIL_URL, timeout=20, params={
        "serviceKey": RAIL_KEY, "format": "json", "railOprIsttCd": "KR", "lnCd": "K4",
        "stinCd": station_code, "dayCd": day_code})
    rows = res.json().get("body") or []
    if not rows:
        raise RuntimeError(f"{STATIONS[station_code]} 시간표가 비어 있습니다.")
    return rows


def fetch_line5(tag: str) -> list[list[str]]:
    """장한평 5호선(방화행) 하루치. tag: "1" 평일, "2" 토요일, "3" 휴일"""
    res = requests.get(f"{SEOUL_URL}/{subway.API_KEY}/json/SearchSTNTimeTableByIDService/1/400/2544/{tag}/1/",
                       timeout=20)
    rows = res.json()["SearchSTNTimeTableByIDService"]["row"]
    trains = [[r["TRAIN_NO"], r["ARRIVETIME"], r["SUBWAYSNAME"]] for r in rows]   # 번호, 장한평 도착, 출발역
    return sorted(trains, key=lambda t: to_sec(t[1]))


def make_train(no: str, stops: dict) -> dict | None:
    """역별 시각을 우리가 쓸 모양으로 바꾼다. 왕십리에서 이촌 쪽으로 가는 열차가 아니면 None.

    stops: {"회기": (도착 초, 출발 초), ...}
    """
    if not {"회기", "응봉", "이촌"} <= stops.keys() or stops["회기"][0] > stops["응봉"][0]:
        return None
    wangsimni = stops["응봉"][0] - WANGSIMNI_TO_EUNGBONG
    before = sorted((s for s in stops if s not in ("응봉", "이촌")), key=lambda s: stops[s][0], reverse=True)

    # 각 역에서 왕십리까지 "아무리 빨라도" 걸리는 시간(초)을 왕십리 쪽부터 거꾸로 구한다.
    # 예) 구리에서 5분 서 있기로 한 열차가 늦으면, 30초만 서고 떠나서 지연을 줄일 수 있다
    can_save = max(0, stops["응봉"][0] - stops["회기"][0] - HOEGI_TO_EUNGBONG)
    result = {}
    for s in before:
        arrive, leave = stops[s]
        can_save += max(0, leave - arrive - NORMAL_STOP)
        result[s] = wangsimni - arrive - can_save
    start = before[-1]
    return {"no": no, "wangsimni": wangsimni, "start": start, "start_at": stops[start][1], "left": result}


def fetch_gyeongui(day_code: str) -> list[dict]:
    with ThreadPoolExecutor(4) as pool:
        all_rows = list(pool.map(fetch_rail, [(code, day_code) for code in STATIONS]))
    trains = {}
    for code, rows in zip(STATIONS, all_rows):
        for r in rows:
            arrive, leave = r["arvTm"] or r["dptTm"], r["dptTm"] or r["arvTm"]   # 출발역·종착역은 하나가 비어 있다
            trains.setdefault(r["trnNo"], {})[STATIONS[code]] = (to_sec(arrive), to_sec(leave))
    # 번호 앞의 "K"를 떼면 실시간 위치 API의 번호와 같다. 예) "K5098" → "5098"
    made = [make_train(no.lstrip("K"), stops) for no, stops in trains.items()]
    return sorted((t for t in made if t), key=lambda t: t["wangsimni"])


if __name__ == "__main__":
    try:
        data = {
            "updated": date.today().isoformat(),
            "line5": {tag: fetch_line5(tag) for tag in "123"},
            "gyeongui": {name: fetch_gyeongui(code) for name, code in DAY_CODES.items()},
        }
    except Exception as e:
        # 오류 내용에는 인증키가 든 주소가 섞일 수 있어서 종류만 출력한다. 기존 파일은 그대로 둔다
        raise SystemExit(f"시간표를 받지 못했습니다: {type(e).__name__}") from None
    FILE.write_text(json.dumps(data, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    print("저장:", FILE.name, {k: len(v) for k, v in data["line5"].items()},
          {k: len(v) for k, v in data["gyeongui"].items()})
