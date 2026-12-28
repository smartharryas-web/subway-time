# 버스 API를 부르는 곳. try_bus.py, record_bus.py, 사이트(bus.py)가 같이 쓴다
# 사이트는 파일을 쓰지 않는 fetch와 arrivals만 쓴다. 횟수를 세는 call과 노선을 저장하는 route_info는 파일을 쓴다
# 서울 버스(502, 540)의 위치는 서울 API, 경기 버스(11-2, 11-5)의 위치는 경기 API에만 있다.
# 도착정보는 경기 API가 정류장 하나에서 네 노선을 한 번에 준다.

import json
import os
import re
import threading
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

import requests
from dotenv import load_dotenv

import config

load_dotenv()
KEY = (os.getenv("BUS_API_KEY") or "").strip()
# 컴퓨터가 어느 나라에 있든 한국 시간으로 계산한다. 지금 시각은 항상 datetime.now(KST)로 얻는다
KST = ZoneInfo(config.TIMEZONE)
# 기록을 두는 폴더. 설정(BUS_DATA_DIR)이 없으면 backend/data (깃에 올리지 않는 폴더)
# "기록"처럼 짧게 적으면 backend 폴더 안을 뜻하고, "/home/me/bus"처럼 전체 주소를 적으면 그곳을 쓴다
DATA = Path(__file__).parent / ((os.getenv("BUS_DATA_DIR") or "").strip() or "data")

SEOUL = "http://ws.bus.go.kr/api/rest/"
GYEONGGI = "https://apis.data.go.kr/6410000/"
# 이름 → (주소, 결과 목록의 이름). 하루 한도는 이름의 앞부분("서울 위치" 등)마다 따로 센다
SERVICES = {
    "서울 위치": (SEOUL + "buspos/getBusPosByRtid", "itemList"),
    "서울 도착": (SEOUL + "arrive/getArrInfoByRouteAll", "itemList"),
    "서울 노선/정류장": (SEOUL + "busRouteInfo/getStaionByRoute", "itemList"),   # Staion: API의 주소에 이렇게 적혀 있다
    "서울 노선/운행": (SEOUL + "busRouteInfo/getRouteInfo", "itemList"),
    "경기 위치": (GYEONGGI + "buslocationservice/v2/getBusLocationListv2", "busLocationList"),
    "경기 도착": (GYEONGGI + "busarrivalservice/v2/getBusArrivalListv2", "busArrivalList"),
    "경기 노선/정류장": (GYEONGGI + "busrouteservice/v2/getBusRouteStationListv2", "busRouteStationList"),
    "경기 노선/운행": (GYEONGGI + "busrouteservice/v2/getBusRouteInfoItemv2", "busRouteInfoItem"),
}


class BusError(Exception):
    """버스 API에서 받지 못함. 글에는 인증키가 섞이지 않게 이유만 짧게 적는다"""


_count_lock = threading.Lock()   # 여러 노선을 동시에 부를 때 횟수가 틀리지 않게 한 번에 하나씩 센다


def calls_today(add: str | None = None) -> dict[str, int]:
    """오늘 API마다 몇 번 불렀는지. add를 주면 그 API를 한 번 더한다. 프로그램을 껐다 켜도 이어서 센다."""
    file, today = DATA / "bus_calls.json", datetime.now(KST).date().isoformat()
    with _count_lock:
        saved = json.loads(file.read_text(encoding="utf-8")) if file.exists() else {}
        counts = saved.get(today, {})
        if add:
            counts[add] = counts.get(add, 0) + 1
            DATA.mkdir(parents=True, exist_ok=True)
            temp = file.with_suffix(".tmp")   # 쓰다가 끊겨도 파일이 깨지지 않게, 다 쓴 다음 이름을 바꾼다
            temp.write_text(json.dumps({today: counts}, ensure_ascii=False), encoding="utf-8")
            temp.replace(file)
        return counts


def call(service: str, **params) -> list[dict]:
    """fetch와 같지만, 부른 횟수를 파일에 세고 하루 한도에 닿으면 부르지 않는다. 컴퓨터에서 돌리는 도구용."""
    if not KEY:
        raise BusError("인증키 없음")
    api = service.split("/")[0]
    if calls_today().get(api, 0) >= config.BUS_DAILY_LIMIT:
        raise BusError("하루 한도에 닿아 부르지 않음")
    calls_today(add=api)   # 실패한 호출도 한도에 들어갈 수 있으니 부르기 전에 센다
    return fetch(service, **params)


def fetch(service: str, timeout: int = 15, **params) -> list[dict]:
    """API를 한 번 부르고 결과 목록을 돌려준다. 결과가 없으면 빈 목록, 실패하면 BusError. 파일은 쓰지 않는다."""
    if not KEY:
        raise BusError("인증키 없음")
    url, name = SERVICES[service]
    kind = "resultType" if service.startswith("서울") else "format"
    try:
        res = requests.get(url, params={"serviceKey": KEY, kind: "json", **params}, timeout=timeout)
        body = res.json()
        body = body.get("response", body)   # 경기는 "response" 안에 한 겹 더 들어 있다
        head = body["msgHeader"]
        code = str(head.get("resultCode", head.get("headerCd")))
    except requests.RequestException as e:
        raise BusError(type(e).__name__) from None   # 원래 오류 글에는 인증키가 든 주소가 있어서 종류만 남긴다
    except (ValueError, KeyError, AttributeError, TypeError):
        # 한도 초과 같은 공통 오류는 다른 모양으로 온다. 숫자 코드만 꺼낸다. 예) 22 = 하루 한도 초과
        found = re.search(r"<returnReasonCode>(\d+)<|\"returnReasonCode\":\s*\"?(\d+)", res.text)
        raise BusError(f"공통 오류 {found[1] or found[2]}" if found else f"모르는 응답 (HTTP {res.status_code})") from None
    if code == "4":   # 결과가 없음 (운행 중인 버스가 없음)
        return []
    if code != "0":
        raise BusError(f"응답 코드 {code if code.isdigit() else '모름'}")
    rows = (body.get("msgBody") or {}).get(name) or []
    return rows if isinstance(rows, list) else [rows]   # 경기는 하나뿐이면 목록이 아니라 그대로 온다


def route_params(route: str) -> tuple[str, dict]:
    r = config.BUS_ROUTES[route]
    return r["area"], {"busRouteId" if r["area"] == "서울" else "routeId": r["id"]}


def positions(route: str) -> list[dict]:
    """노선 하나에서 달리는 모든 버스의 위치 (API가 준 그대로)"""
    area, params = route_params(route)
    return call(f"{area} 위치", **params)


def read_bus(route: str, row: dict, got_at: datetime) -> dict:
    """위치 한 줄을 두 지역이 같은 모양이 되게 바꾼다.

    {"vehicle": 차량 번호, "seq": 마지막으로 도착한 정류장의 순번, "at": 그 위치에 있던 시각}
    서울은 버스가 위치를 보낸 시각(dataTm)이 있다. 경기는 없어서 우리가 받은 시각을 쓴다.
    """
    if config.BUS_ROUTES[route]["area"] == "서울":
        at = datetime.strptime(row["dataTm"], "%Y%m%d%H%M%S").replace(tzinfo=KST)
        return {"vehicle": row["plainNo"], "seq": int(row["sectOrd"]), "at": min(at, got_at)}
    return {"vehicle": row["plateNo"], "seq": int(row["stationSeq"]), "at": got_at}


def arrivals(stop_id: str, ask=None) -> list[dict]:
    """정류장 하나에 오는 버스. 우리 노선만 골라 노선마다 다음 2대까지.

    예) [{"route": "502", "vehicle": "서울70사8947", "sec": 500, "left": 4, "seq": 48}, ...]
    sec = 몇 초 뒤, left = 몇 정류장 전, seq = 이 정류장이 그 노선의 몇 번째인지
    ask = API를 부르는 함수. 안 주면 횟수를 세는 call
    """
    names = {r["id"]: name for name, r in config.BUS_ROUTES.items()}
    found = []
    for x in (ask or call)("경기 도착", stationId=stop_id):
        if str(x["routeId"]) not in names:
            continue
        for i in "12":
            if x.get("plateNo" + i):
                sec = x.get("predictTimeSec" + i) or int(x["predictTime" + i]) * 60
                found.append({"route": names[str(x["routeId"])], "vehicle": x["plateNo" + i], "sec": int(sec),
                              "left": int(x["locationNo" + i]), "seq": int(x["staOrder"])})
    return found


def route_info(route: str) -> dict:
    """노선의 정류장 순서와 첫차·막차·배차간격. 자주 바뀌지 않으므로 하루에 한 번만 받고 파일에 둔다.

    예) {"day": "2026-12-26", "stops": [["226000109", "월암종점"], ...], "turn": 67(회차 정류장의 순번), "raw": {첫차 등 API가 준 그대로}}
    """
    file, today = DATA / "bus_routes.json", datetime.now(KST).date().isoformat()
    saved = json.loads(file.read_text(encoding="utf-8")) if file.exists() else {}
    if saved.get(route, {}).get("day") != today or "turn" not in saved[route]:
        area, params = route_params(route)
        keys = ("station", "stationNm", "seq") if area == "서울" else ("stationId", "stationName", "stationSeq")
        rows = sorted(call(f"{area} 노선/정류장", **params), key=lambda x: int(x[keys[2]]))
        turn = next(int(x[keys[2]]) for x in rows if x["transYn" if area == "서울" else "turnYn"] == "Y")
        saved[route] = {"day": today, "stops": [[str(x[keys[0]]), x[keys[1]]] for x in rows], "turn": turn,
                        "raw": call(f"{area} 노선/운행", **params)[0]}
        DATA.mkdir(parents=True, exist_ok=True)
        file.write_text(json.dumps(saved, ensure_ascii=False), encoding="utf-8")
    return saved[route]


def stop_seqs(route: str, stops: list[list[str]]) -> dict[str, int]:
    """설정에 적은 정류장이 그 노선의 몇 번째인지. {"119000285": 86, ...}

    번호나 방향이 설정과 다르면 멈춘다. 같은 방향의 정류장은 적은 순서대로 지나야 한다.
    """
    seqs = {}
    for i, (stop_id, name) in enumerate(stops, 1):
        for s in config.BUS_STOPS:
            if s["id"] == stop_id:
                if name.split("(")[0] != s["name"]:
                    raise BusError(f"{route}: {stop_id}는 {s['name']}이어야 하는데 {name}입니다")
                seqs[stop_id] = i
    for way in {s["dir"] for s in config.BUS_STOPS}:
        order = [seqs.get(s["id"]) for s in config.BUS_STOPS if s["dir"] == way]
        if None in order or order != sorted(order):
            raise BusError(f"{route}: {way} 정류장이 없거나 순서가 다릅니다 {order}")
    return seqs
