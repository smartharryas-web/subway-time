# 하루 시간표를 받아서 timetable.json으로 저장하는 도구 (서비스와 별개)
# 실행(backend 폴더에서): uv run python update_timetable.py          ← 전부
#                          uv run python update_timetable.py 5호선    ← 5호선만 (약 340번 부른다. 노선마다 역 수 × 6번)
#                          uv run python update_timetable.py 경의중앙선 ← 경의중앙선만 (약 115번 부른다. 철도공단 노선은 역 수 × 2번)
# 중간에 끊기면 다시 실행한다. 받아 둔 역은 건너뛰고 이어서 받는다.
#
# 시간표는 자주 바뀌지 않으므로, 파일로 저장해 코드와 함께 올린다.
# → 사이트는 이 파일만 읽는다. 시간표 키(RAIL_API_KEY)가 만료돼도 사이트는 계속 돌아간다.
# → 시간표가 개편되면 이 도구를 한 번 다시 실행하고 커밋하면 된다. (이때만 키가 필요)

import json
import os
import statistics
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
from rail_stations import RAIL_STATIONS
from timetable import FILE, to_sec

RAIL_KEY = (os.getenv("RAIL_API_KEY") or "").strip()
RAIL_URL = "https://openapi.kric.go.kr/openapi/trainUseInfo/subwayTimetable"
SEOUL_URL = "http://openapi.seoul.go.kr:8088"

RAIL_DAYS = {"1": "8", "3": "9"}   # 우리 요일 → 철도공단 요일. 토요일("7")은 데이터가 없다 → 휴일 시간표를 쓴다


# ─────────────────────────────────────────────
# 서울교통공사 노선 (config.py의 LINES에서 seoul_name이 있는 노선): 역마다 받아서 → 열차별로 묶기
# ─────────────────────────────────────────────
# 노선 이름(실시간 위치 API와 같은 이름) → 시간표 API가 쓰는 노선 이름. 예) "5호선" → "05호선"
SEOUL_LINES = {name: line["seoul_name"] for name, line in config.LINES.items() if line["seoul_name"]}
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


def fetch_saved(name: str, call) -> list[dict]:
    """이미 받아 둔 것이 있으면 그것을 쓰고, 없으면 call()로 받아서 파일로 남긴다. → 중간에 끊겨도 이어서 받는다"""
    file = RAW_DIR / f"{name}.json"
    if file.exists() and time.time() - file.stat().st_mtime < RAW_KEEP_SEC:
        return json.loads(file.read_text(encoding="utf-8"))
    for retry in range(3):
        try:
            rows = call()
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
    stations = fetch_saved(f"{line}_역목록", lambda: call_seoul("SearchSTNBySubwayLineInfo", "%20", "%20", quote(api_name)))
    if not stations:
        raise RuntimeError("역 목록이 비어 있습니다")
    days = {tag: [] for tag in "123"}
    jobs = [(s, tag, inout) for s in stations for tag in days for inout in "12"]
    for i, (s, tag, inout) in enumerate(jobs, 1):
        code, name = s["STATION_CD"], s["STATION_NM"]
        rows = fetch_saved(f"{line}_{code}_{tag}_{inout}", lambda: call_seoul("SearchSTNTimeTableByIDService", code, tag, inout))
        # 역 코드가 정말 그 역인지, 받은 시간표에 적힌 노선과 역 이름으로 확인한다
        wrong = {(r["LINE_NUM"], r["STATION_NM"]) for r in rows} - {(api_name, name)}
        if wrong:
            raise RuntimeError(f"역 코드 {code}: {name}이어야 하는데 {wrong}")
        days[tag] += rows
        if i % 28 == 0:
            print(f"{line} {i}/{len(jobs)}", flush=True)
    return days


def live_no(line: str, no: str) -> str:
    """시간표의 열차 번호를 실시간 위치 API와 같게 맞춘다. 붙는 글자는 config.py의 LINES에 적혀 있다.

    예) 4호선 "K4662" → "4662", 3호선 "3257K" → "3257", 9호선 "E9643" → "9643", 1호선 "S118" → "0118"
    """
    return no.strip(config.LINES[line]["letters"]).zfill(4)   # 실시간 번호는 앞을 0으로 채운 네 자리다


def make_line(line: str, days: dict[str, list[dict]]) -> dict:
    """역별로 받은 줄들을 열차별로 묶는다. (모양은 timetable.py의 line_trains 설명 참고)

    같은 역들을 지나는 열차가 많아서, 역 순서는 routes에 한 번만 적고 열차는 그 번호만 가진다.
    급행이 있는 노선은 make_rail_line처럼 역마다 서 있는 시간(초)을 하나 더 붙인다. 급행이 지나치는 역은 None
    """
    info = config.LINES[line]
    join = info.get("join")   # 한 열차가 두 번 지나는 역
    routes, made, links = [], {}, {}
    for tag, rows in days.items():
        trains = {}
        for r in rows:
            # 첫 역에는 도착 시각이, 마지막 역에는 출발 시각이 없다 → 첫 역만 출발, 나머지는 도착 시각을 쓴다
            # 첫 역을 두 번 지나는 열차는(6205: 응암 → 역촌 → … → 응암 → 새절) 도착 시각이 있으면 두 번째다
            twice = r["STATION_NM"] == join
            is_first = r["STATION_NM"] == r["SUBWAYSNAME"] and not (twice and r["ARRIVETIME"] != "00:00:00")
            is_end = is_first or (r["STATION_NM"] == r["SUBWAYENAME"] and not (twice and r["LEFTTIME"] != "00:00:00"))
            # 1호선 급행이 지나치는 역은 도착과 출발 중 한 칸에만 시각이 있다. 예) K1002, 구일, 출발 05:42:00
            # "00:00:00"은 빈칸이라는 뜻이다. 진짜 자정은 "24:00:00"으로 온다
            is_pass = (info["express"] and r["EXPRESS_YN"] == "D" and not is_end
                       and (r["ARRIVETIME"] == "00:00:00") != (r["LEFTTIME"] == "00:00:00"))
            if r["ARRIVETIME"] == "00:00:00" and not is_first and not is_pass:
                continue   # 첫 역이 아닌데 도착 시각이 없는 빈 줄. 예) 안산에서 떠나는 4310번에 붙어 있는 "오이도"
            t = trains.setdefault(r["TRAIN_NO"], {"inout": r["INOUT_TAG"], "stops": [],
                                                  "ends": (r["SUBWAYSNAME"], r["SUBWAYENAME"])})
            sec = to_sec(r["LEFTTIME"] if is_first or r["ARRIVETIME"] == "00:00:00" else r["ARRIVETIME"])
            stay = 0 if is_end else None if is_pass else to_sec(r["LEFTTIME"]) - sec
            t["stops"].append((sec, r["STATION_NM"], stay))
            if join:
                t.setdefault("ways", []).append((sec, r["INOUT_TAG"]))
        for no, t in trains.items():
            t["stops"].sort(key=lambda x: x[:2])
            if join:   # 6호선은 한 열차의 방향 숫자가 응암을 돌면서 바뀐다. 실시간은 처음부터 마지막 역의 것을 쓴다
                ways = sorted(t["ways"])
                t["leave_inout"], t["inout"] = ways[0][1], ways[-1][1]
            t["route"] = [name for _, name, _ in t["stops"]]
            if t["route"].count(join) == 2:   # 두 번째는 "응암(2)"로 적는다
                second = len(t["route"]) - 1 - t["route"][::-1].index(join)
                t["stops"][second] = (t["stops"][second][0], f"{join}(2)", t["stops"][second][2])
                t["route"][second] = f"{join}(2)"
            # 첫 역·마지막 역이 시간표에 적힌 출발역·종착역과 다르거나 같은 역이 두 번 나오면, 잘못 묶인 것이다
            if (t["route"][0], t["route"][-1].removesuffix("(2)")) != t["ends"] or len(set(t["route"])) != len(t["route"]):
                raise RuntimeError(f"{no} 열차의 역 순서가 이상합니다")

        # 회송(손님 없이 옮기는 열차)으로 보이는 것을 뺀다. 예) 5902: "상일동 → 강동" 두 역만 적혀 있음
        # 보통 열차가 한 번도 바로 이어 달리지 않는 두 역만 오가면, 중간 역에 서지 않는 열차다
        normal = {hop for t in trains.values() if len(t["route"]) > 2 for hop in pairwise(t["route"])}
        trains = {no: t for no, t in trains.items() if len(t["route"]) > 2 or tuple(t["route"]) in normal}

        if len({live_no(line, no) for no in trains}) != len(trains):
            raise RuntimeError("글자를 떼면 번호가 겹치는 열차가 있습니다")
        if info["express"]:
            add_passes(trains)

        if join:
            links[tag] = find_links(line, trains)

        made[tag] = []
        for no, t in sorted(trains.items(), key=lambda x: [stop[:2] for stop in x[1]["stops"]]):
            route = [name for _, name, _ in t["stops"]]
            if route not in routes:
                routes.append(route)
            made[tag].append([live_no(line, no), info["updn"][t["inout"]], routes.index(route), [sec for sec, _, _ in t["stops"]],
                              *([[stay for _, _, stay in t["stops"]]] if info["express"] else [])])
    return {"routes": routes, "days": made, **({"links": links} if join else {})}


def find_links(line: str, trains: dict[str, dict]) -> dict[str, str]:
    """도는 역(join)에서 끝난 뒤 번호만 바꾸어 계속 달리는 열차. 끝난 번호 → 떠나는 번호. 예) {"6160": "6171"}

    같은 방향의 승강장에서는 먼저 온 열차가 먼저 떠난다. 그래서 한 열차가 도착하고 다음 열차가 도착하기 전에
    떠나는 번호가 딱 하나 있고, 그것이 join_max_min 안이면 그 열차가 번호를 바꾼 것으로 본다.
    하나라도 아니면 잇지 않는다: 떠나는 번호가 없으면 정말 끝나는 열차이고, 둘 이상이면 어느 것인지 모른다.
    """
    info = config.LINES[line]
    trains = {no: t for no, t in trains.items() if live_no(line, no).startswith(info["join_no"])}
    at_join = []   # (시각, 도착은 0·출발은 1, 번호, 방향)
    for no, t in trains.items():
        if t["route"][-1].removesuffix("(2)") == info["join"]:
            at_join.append((t["stops"][-1][0], 0, live_no(line, no), t["inout"]))   # 마지막 역의 방향 숫자
        if t["route"][0] == info["join"]:
            at_join.append((t["stops"][0][0], 1, live_no(line, no), t["leave_inout"]))
    links = {}
    for way in {x[3] for x in at_join}:
        here = sorted(x for x in at_join if x[3] == way)
        for i, (sec, leaving, no, _) in enumerate(here):
            if leaving:
                continue
            until = next((j for j in range(i + 1, len(here)) if not here[j][1]), len(here))   # 다음 열차가 도착하는 때
            after = here[i + 1:until]
            if len(after) == 1 and after[0][0] - sec <= info["join_max_min"] * 60:
                links[no] = after[0][2]
    return links


def add_passes(trains: dict[str, dict]) -> None:
    """급행이 지나치는데 시간표에 줄이 없는 역을 끼워 넣는다 (9호선). 서 있는 시간은 None = 서지 않음.

    지나가는 시각은 진짜가 아니라 어림값이다. 두 정차역 사이 시간을, 일반 열차가 역 사이를 달리는 시간의 비율로 나눈다.
    예) 급행이 염창 → 당산을 4분에 가고, 일반이 염창-신목동-선유도-당산을 2분, 1분, 1분에 달리면 → 신목동은 2분 뒤, 선유도는 3분 뒤
    그래서 이 시각은 실시간 위치로 얼마나 늦는지 구할 때만 쓴다. 타거나 내리는 시각으로는 쓰지 않는다 (timetable.py의 passes).
    """
    runs = {}   # (역, 다음 역) → 모든 열차가 달린 시간들
    for t in trains.values():
        for (a_sec, a, a_stay), (b_sec, b, _) in pairwise(t["stops"]):
            runs.setdefault((a, b), []).append(b_sec - a_sec - (a_stay or 0))
    full = sorted((t["route"] for t in trains.values()), key=len, reverse=True)   # 역이 많은 것부터 = 모든 역에 서는 열차
    between = {}   # (역, 다음에 서는 역) → 그 사이 역까지 넣은 순서
    for a, b in runs:
        path = next(r for r in full if a in r and b in r and r.index(a) < r.index(b))
        between[a, b] = path[path.index(a):path.index(b) + 1]
    for t in trains.values():
        stops = t["stops"][:1]
        for (a_sec, a, a_stay), last in pairwise(t["stops"]):
            hops = [statistics.median(runs[hop]) for hop in pairwise(between[a, last[1]])]
            left = a_sec + (a_stay or 0)
            for i, name in enumerate(between[a, last[1]][1:-1], 1):
                stops.append((round(left + (last[0] - left) * sum(hops[:i]) / sum(hops)), name, None))
            stops.append(last)
        t["stops"] = stops


# ─────────────────────────────────────────────
# 국가철도공단 노선 (config.py의 LINES에서 rail이 있는 노선). 역 목록은 rail_stations.py에 있다
# ─────────────────────────────────────────────
RAIL_LINES = [name for name, line in config.LINES.items() if line.get("rail")]


def rail_paths(line: str) -> list[list[str]]:
    """열차가 달리는 순서대로 적은 역 이름들. 첫 번째가 본선이고, 갈래가 있으면 그 뒤에 붙는다"""
    info = RAIL_STATIONS[line]
    branches = info.get("branches", [])
    apart = {name for branch in branches for name in branch[1:]}   # 갈래의 첫 역은 본선에도 있는 역이다
    return [[name for name in info["stations"].values() if name not in apart], *branches]


def neighbors(line: str) -> set[tuple[str, str]]:
    """바로 이웃한 두 역. 열차가 역을 건너뛴 채로 묶이지 않았는지 볼 때 쓴다"""
    pairs = [pair for path in rail_paths(line) for pair in pairwise(path)]
    return {*pairs, *((b, a) for a, b in pairs)}


def call_rail(line: str, code: str, day_code: str) -> list[dict]:
    rail = config.LINES[line]["rail"]
    res = requests.get(RAIL_URL, timeout=20, params={
        "serviceKey": RAIL_KEY, "format": "json", "railOprIsttCd": rail["company"], "lnCd": rail["code"],
        "stinCd": code, "dayCd": day_code})
    rows = res.json().get("body") or []
    if not rows:
        raise RuntimeError(f"{line} {RAIL_STATIONS[line]['stations'][code]} 시간표가 비어 있습니다")
    if {(r["lnCd"], r["stinCd"], r["dayCd"]) for r in rows} != {(rail["code"], code, day_code)}:
        raise RuntimeError(f"{line} {code}: 다른 역이나 다른 요일의 시간표가 왔습니다")
    return rows


def check_names(line: str) -> None:
    """rail_stations.py의 이름과 번호를 서울시 역 목록과 비교한다. 다르면 멈춘다."""
    list_name = config.LINES[line]["rail"]["list_name"]
    rows = fetch_saved(f"{line}_역목록", lambda: call_seoul("SearchSTNBySubwayLineInfo", "%20", "%20", quote(list_name)))
    official = {r["STATION_NM"]: r["FR_CODE"] for r in rows}
    stations, list_no = RAIL_STATIONS[line]["stations"], RAIL_STATIONS[line].get("list_no", {})
    if official.keys() != set(stations.values()):
        raise RuntimeError(f"{line} 역 목록이 다릅니다: {official.keys() ^ set(stations.values())}")
    different = {name for code, name in stations.items() if official[name] != list_no.get(name, code)}
    if different:
        raise RuntimeError(f"{line} 역 번호가 다릅니다: {different}")


def fetch_rail(line: str) -> dict[str, list[dict]]:
    """한 노선의 모든 역 × 평일·휴일을 받는다. 요일("1" 평일, "3" 휴일) → 받은 줄들"""
    check_names(line)

    def one(job: tuple[str, str]) -> list[dict]:
        code, tag = job
        return fetch_saved(f"{line}_{code}_{tag}", lambda: call_rail(line, code, RAIL_DAYS[tag]))
    days = {}
    with ThreadPoolExecutor(3) as pool:   # 응답이 느려서 세 역씩 같이 받는다
        for tag in RAIL_DAYS:
            days[tag] = [r for rows in pool.map(one, [(code, tag) for code in RAIL_STATIONS[line]["stations"]]) for r in rows]
            print(f"{line} {tag} 받음", flush=True)
    return days


def make_rail_line(line: str, days: dict[str, list[dict]]) -> dict:
    """역별로 받은 줄들을 열차별로 묶는다. make_line과 모양이 같고, 열차마다 역에 서 있는 시간(초)이 하나 더 붙는다.

    서 있는 시간: 첫 역과 마지막 역은 0, 급행이 서지 않고 지나가는 역은 None
    """
    stations, fix, near = RAIL_STATIONS[line]["stations"], RAIL_STATIONS[line].get("fix", {}), neighbors(line)
    extra_fare = config.LINES[line].get("extra_fare")
    routes, made = [], {}
    for tag, rows in days.items():
        trains = {}
        for r in rows:
            code = fix.get((r["dayCd"], r["trnNo"], r["arvTm"]), r["stinCd"])
            trains.setdefault(r["trnNo"], []).append((to_sec(r["arvTm"] or r["dptTm"]), stations[code], r))
        made[tag] = []
        for no, stops in sorted(trains.items(), key=lambda x: min(x[1])[:2]):
            stops.sort(key=lambda x: x[:2])
            route = [name for _, name, _ in stops]
            if len(set(route)) != len(route) or not set(pairwise(route)) <= near:
                raise RuntimeError(f"{no} 열차의 역 순서가 이상합니다")
            stays = []
            for i, (sec, _, r) in enumerate(stops):
                if i in (0, len(stops) - 1):
                    stays.append(0)
                elif r["arvTm"] is None:   # 도착 시각 없이 지나는 시각만 있다 → 서지 않는 역
                    stays.append(None)
                else:
                    stays.append(to_sec(r["dptTm"]) - sec)
            # 따로 표를 사야 하는 열차는 저장하지 않는다. 번호가 아니라 서는 역으로 알아낸다
            # 예) 공항철도 직통열차 A1001: 서울역, 인천공항1터미널, 인천공항2터미널에만 선다
            if extra_fare and None in stays and {name for name, stay in zip(route, stays) if stay is not None} <= set(extra_fare["stops"]):
                continue
            if route not in routes:
                routes.append(route)
            # 짝수 = 상행("0"), 홀수 = 하행("1"). 예) 경의중앙선 5142 = 문산 쪽
            made[tag].append([live_no(line, no), str(int(no[-1]) % 2), routes.index(route), [sec for sec, _, _ in stops], stays])
        if len({t[0] for t in made[tag]}) != len(made[tag]):
            raise RuntimeError("글자를 떼면 번호가 겹치는 열차가 있습니다")
    return {"routes": routes, "days": made}


if __name__ == "__main__":
    wanted = sys.argv[1:] or [*SEOUL_LINES, *RAIL_LINES]
    unknown = set(wanted) - {*SEOUL_LINES, *RAIL_LINES}
    if unknown:
        raise SystemExit(f"모르는 노선입니다: {', '.join(unknown)}")
    data = json.loads(FILE.read_text(encoding="utf-8"))   # 이번에 받지 않는 노선은 그대로 둔다
    data.setdefault("lines", {})
    data.pop("gyeongui", None)   # 예전 모양의 경의중앙선 시간표
    data["updated"] = data["updated"] if isinstance(data["updated"], dict) else {}
    try:
        for name in wanted:
            if name in SEOUL_LINES:
                data["lines"][name] = make_line(name, fetch_line(name))
            else:
                data["lines"][name] = make_rail_line(name, fetch_rail(name))
            data["updated"][name] = date.today().isoformat()
    except Exception as e:
        # 오류 내용에는 인증키가 든 주소가 섞일 수 있어서, 직접 적은 안내(RuntimeError)가 아니면 종류만 출력한다.
        # 여기서 멈추면 timetable.json은 예전 그대로다
        reason = e if type(e) is RuntimeError else type(e).__name__
        raise SystemExit(f"시간표를 받지 못했습니다: {reason}. 다시 실행하면 이어서 받습니다") from None
    FILE.write_text(json.dumps(data, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    for name in wanted:   # 다 저장했으니 받는 중에 쓰던 파일은 지운다. 아직 받고 있는 다른 노선의 것은 둔다
        for file in RAW_DIR.glob(f"{name}_*.json"):
            file.unlink()
    print("저장:", FILE.name, data["updated"], {name: {tag: len(t) for tag, t in line["days"].items()}
                                               for name, line in data["lines"].items()})
