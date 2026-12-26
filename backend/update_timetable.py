# 하루 시간표를 받아서 timetable.json으로 저장하는 도구 (서비스와 별개)
# 실행(backend 폴더에서): uv run python update_timetable.py          ← 전부
#                          uv run python update_timetable.py 5호선    ← 5호선만 (약 340번 부르고 5분쯤 걸린다)
# 중간에 끊기면 다시 실행한다. 받아 둔 역은 건너뛰고 이어서 받는다.
#
# 시간표는 자주 바뀌지 않으므로, 파일로 저장해 코드와 함께 올린다.
# → 사이트는 이 파일만 읽는다. 시간표 키(RAIL_API_KEY)가 만료돼도 사이트는 계속 돌아간다.
# → 시간표가 개편되면 이 도구를 한 번 다시 실행하고 커밋하면 된다. (이때만 키가 필요)

import json
import os
import shutil
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import date
from itertools import pairwise
from pathlib import Path
from urllib.parse import quote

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


# ─────────────────────────────────────────────
# 서울교통공사 노선 (지금은 5호선): 역마다 받아서 → 열차별로 묶기
# ─────────────────────────────────────────────
# 노선 이름(실시간 위치 API와 같은 이름) → 시간표 API가 쓰는 노선 이름
SEOUL_LINES = {"5호선": "05호선"}
RAW_DIR = Path(__file__).parent / "data" / "timetable_raw"   # 받는 중인 것을 두는 곳 (깃에 올리지 않음). 다 끝나면 지운다
RAW_KEEP_SEC = 3 * 24 * 3600   # 이보다 오래된 것은 옛 시간표일 수 있어서 다시 받는다
PAUSE_SEC = 0.3                # 한 번 부르고 쉬는 시간. 한꺼번에 몰아서 부르지 않는다


def call_seoul(service: str, *args) -> list[dict]:
    """서울시 시간표 API를 한 번 부른다. 데이터가 없는 역·방향이면 빈 목록."""
    res = requests.get("/".join([SEOUL_URL, subway.API_KEY, "json", service, "1", "1000", *args]) + "/", timeout=20)
    body = res.json()
    found = body.get(service)
    if found is None:
        code = body.get("RESULT", {}).get("CODE")
        if code == "INFO-200":   # 해당하는 데이터가 없습니다
            return []
        raise RuntimeError(f"서울시 API 응답 {code}")   # 하루 한도 초과 등
    if len(found["row"]) != found["list_total_count"]:
        raise RuntimeError("시간표가 잘려서 왔습니다")
    return found["row"]


def fetch_saved(name: str, service: str, *args) -> list[dict]:
    """이미 받아 둔 것이 있으면 그것을 쓰고, 없으면 받아서 파일로 남긴다. → 중간에 끊겨도 이어서 받는다"""
    file = RAW_DIR / f"{name}.json"
    if file.exists() and time.time() - file.stat().st_mtime < RAW_KEEP_SEC:
        return json.loads(file.read_text(encoding="utf-8"))
    for retry in range(3):
        try:
            rows = call_seoul(service, *args)
            break
        except (requests.RequestException, ValueError):   # 연결이 끊기거나 응답이 깨짐 → 쉬었다가 다시
            if retry == 2:
                raise
            time.sleep(5)
    RAW_DIR.mkdir(parents=True, exist_ok=True)
    temp = file.with_suffix(".tmp")   # 다 쓴 다음에 이름을 바꾼다. 쓰다가 끊긴 파일을 "받은 것"으로 착각하지 않게
    temp.write_text(json.dumps(rows, ensure_ascii=False), encoding="utf-8")
    temp.replace(file)
    time.sleep(PAUSE_SEC)
    return rows


def fetch_line(line: str) -> dict[str, list[dict]]:
    """노선 하나의 모든 역 × 요일 3개 × 방향 2개를 받는다. 요일("1" 평일, "2" 토요일, "3" 휴일) → 받은 줄들"""
    api_name = SEOUL_LINES[line]
    stations = fetch_saved(f"{line}_역목록", "SearchSTNBySubwayLineInfo", "%20", "%20", quote(api_name))
    if not stations:
        raise RuntimeError("역 목록이 비어 있습니다")
    days = {tag: [] for tag in "123"}
    jobs = [(s, tag, inout) for s in stations for tag in days for inout in "12"]
    for i, (s, tag, inout) in enumerate(jobs, 1):
        code, name = s["STATION_CD"], s["STATION_NM"]
        rows = fetch_saved(f"{line}_{code}_{tag}_{inout}", "SearchSTNTimeTableByIDService", code, tag, inout)
        # 역 코드가 정말 그 역인지, 받은 시간표에 적힌 노선과 역 이름으로 확인한다
        wrong = {(r["LINE_NUM"], r["STATION_NM"]) for r in rows} - {(api_name, name)}
        if wrong:
            raise RuntimeError(f"역 코드 {code}: {name}이어야 하는데 {wrong}")
        days[tag] += rows
        if i % 28 == 0:
            print(f"{line} {i}/{len(jobs)}", flush=True)
    return days


def make_line(days: dict[str, list[dict]]) -> dict:
    """역별로 받은 줄들을 열차별로 묶는다. (모양은 timetable.py의 line_trains 설명 참고)

    같은 역들을 지나는 열차가 많아서, 역 순서는 routes에 한 번만 적고 열차는 그 번호만 가진다.
    """
    routes, made = [], {}
    for tag, rows in days.items():
        trains = {}
        for r in rows:
            # 첫 역에는 도착 시각이, 마지막 역에는 출발 시각이 없다 → 첫 역만 출발, 나머지는 도착 시각을 쓴다
            is_first = r["STATION_NM"] == r["SUBWAYSNAME"]
            t = trains.setdefault(r["TRAIN_NO"], {"inout": r["INOUT_TAG"], "stops": [],
                                                  "ends": (r["SUBWAYSNAME"], r["SUBWAYENAME"])})
            t["stops"].append((to_sec(r["LEFTTIME"] if is_first else r["ARRIVETIME"]), r["STATION_NM"]))
        for no, t in trains.items():
            t["stops"].sort()
            t["route"] = [name for _, name in t["stops"]]
            # 첫 역·마지막 역이 시간표에 적힌 출발역·종착역과 다르거나 같은 역이 두 번 나오면, 잘못 묶인 것이다
            if (t["route"][0], t["route"][-1]) != t["ends"] or len(set(t["route"])) != len(t["route"]):
                raise RuntimeError(f"{no} 열차의 역 순서가 이상합니다")

        # 회송(손님 없이 옮기는 열차)으로 보이는 것을 뺀다. 예) 5902: "상일동 → 강동" 두 역만 적혀 있음
        # 보통 열차가 한 번도 바로 이어 달리지 않는 두 역만 오가면, 중간 역에 서지 않는 열차다
        normal = {hop for t in trains.values() if len(t["route"]) > 2 for hop in pairwise(t["route"])}
        trains = {no: t for no, t in trains.items() if len(t["route"]) > 2 or tuple(t["route"]) in normal}

        made[tag] = []
        for no, t in sorted(trains.items(), key=lambda x: x[1]["stops"]):
            if t["route"] not in routes:
                routes.append(t["route"])
            # 시간표 API의 "1" 상행, "2" 하행 → 실시간 위치 API의 "0" 상행, "1" 하행
            made[tag].append([no, {"1": "0", "2": "1"}[t["inout"]], routes.index(t["route"]),
                              [sec for sec, _ in t["stops"]]])
    return {"routes": routes, "days": made}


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
    wanted = sys.argv[1:] or [*SEOUL_LINES, "경의중앙선"]
    unknown = set(wanted) - {*SEOUL_LINES, "경의중앙선"}
    if unknown:
        raise SystemExit(f"모르는 노선입니다: {', '.join(unknown)}")
    data = json.loads(FILE.read_text(encoding="utf-8"))   # 이번에 받지 않는 노선은 그대로 둔다
    data.setdefault("lines", {})
    data["updated"] = data["updated"] if isinstance(data["updated"], dict) else {}
    try:
        for name in wanted:
            if name in SEOUL_LINES:
                data["lines"][name] = make_line(fetch_line(name))
            else:
                data["gyeongui"] = {day: fetch_gyeongui(code) for day, code in DAY_CODES.items()}
            data["updated"][name] = date.today().isoformat()
    except Exception as e:
        # 오류 내용에는 인증키가 든 주소가 섞일 수 있어서, 직접 적은 안내(RuntimeError)가 아니면 종류만 출력한다.
        # 여기서 멈추면 timetable.json은 예전 그대로다
        reason = e if type(e) is RuntimeError else type(e).__name__
        raise SystemExit(f"시간표를 받지 못했습니다: {reason}. 다시 실행하면 이어서 받습니다") from None
    FILE.write_text(json.dumps(data, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    shutil.rmtree(RAW_DIR, ignore_errors=True)   # 다 저장했으니 받는 중에 쓰던 파일은 지운다
    print("저장:", FILE.name, data["updated"], {name: {tag: len(t) for tag, t in line["days"].items()}
                                               for name, line in data["lines"].items()})
