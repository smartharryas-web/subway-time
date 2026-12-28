# 길찾기 파일. 카카오맵 API를 부르고, 받은 것을 "우리 모양"으로 바꾼다.
#
# 카카오의 주소와 항목 이름(place_name, totalTime 등)은 이 파일에만 나온다.
# 다른 길찾기로 바꾸려면, 아래 세 가지를 똑같이 갖춘 파일을 만들고 main.py의 import 한 줄만 고치면 된다.
#   SearchError            실패한 이유를 kind(종류)로 알려 주는 오류
#   find_places(검색어)     → 장소 후보 목록
#   find_routes(출발, 도착) → 추천 경로 목록
#
# 지켜야 할 것
# - 받은 결과를 저장하지 않는다 (변수에 모아 두기, 파일, 로그 모두). 카카오가 다시 쓰려는 저장을 허용하지 않는다.
# - 좌표는 이 파일 밖으로 내보내지 않는다. 걷는 시간(분)을 나누는 데만 쓰고 버린다.
# - 카카오 결과로 서울시 API를 불러도 되는지는 아직 허락을 받지 못했다. 그래서 잇는 기능은 기본으로 꺼져 있다 (main.py의 connect_on).
# 문서: https://developers.kakao.com/docs/ko/kakaomap/rest-api

import math
import os

import requests
from dotenv import load_dotenv

load_dotenv()
BASE_URL = "https://dapi.kakao.com/v2"
TIMEOUT_SEC = 8
PLACE_COUNT = 8   # 장소 후보를 몇 개까지 받을지 (카카오는 15개까지 준다)
LIMIT_CODE = -10  # 카카오가 "한도 초과"일 때 보내는 번호 (상태 코드는 400)


class SearchError(Exception):
    """검색 실패. kind = 실패한 종류. 검색어, 좌표, 키는 절대 넣지 않는다.

    "none" 결과 없음 / "same" 출발과 도착이 같음 / "limit" 한도 초과 / "failed" 연결 실패나 그 밖의 오류
    """

    def __init__(self, kind: str):
        super().__init__(kind)
        self.kind = kind


# ─────────────────────────────────────────────
# 1) 부르기
# ─────────────────────────────────────────────
def _call(path: str, params: dict) -> dict:
    """카카오 API를 딱 한 번 부른다. 실패해도 다시 부르지 않는다 (한도를 아끼려고)."""
    key = os.getenv("KAKAO_REST_API_KEY")
    if not key:
        print("길찾기 키 없음")   # .env나 배포 설정에 KAKAO_REST_API_KEY가 없을 때
        raise SearchError("failed")
    try:
        res = requests.get(BASE_URL + path, params=params,
                           headers={"Authorization": f"KakaoAK {key}"}, timeout=TIMEOUT_SEC)
        body = res.json()
    except requests.RequestException:
        # 원래 오류에는 검색어와 좌표가 든 주소가 섞여 있다. from None = 원래 오류를 떼어 내고 보낸다
        raise SearchError("failed") from None
    if res.status_code == 200:
        return body
    # 오류 글에는 키가 그대로 들어 있을 때가 있어서, 번호만 보고 글은 버린다
    code = body.get("code") if isinstance(body, dict) else None
    raise SearchError("limit" if code == LIMIT_CODE else "failed")


# ─────────────────────────────────────────────
# 2) 장소 검색
# ─────────────────────────────────────────────
def find_places(query: str) -> list[dict]:
    """장소 이름 → 후보 목록. id = 같은 장소인지 알아볼 때 쓰는 번호. 예) [{"id": "8", "name": "서울역", "address": "서울 중구 ...", "lat": 37.55, "lng": 126.97}]"""
    found = _call("/local/search/keyword.json", {"query": query, "size": PLACE_COUNT})["documents"]
    if not found:
        raise SearchError("none")
    return [{"id": p["id"], "name": p["place_name"],
             "address": p["road_address_name"] or p["address_name"],   # 도로명 주소가 없으면 지번 주소
             "lat": float(p["y"]), "lng": float(p["x"])} for p in found]


# ─────────────────────────────────────────────
# 3) 경로 찾기
# ─────────────────────────────────────────────
STATUS_KIND = {"EQUAL_POINTS": "same", "NO_RESULTS": "none", "STARTNODES_NULL": "none", "ENDNODES_NULL": "none"}


def find_routes(start: dict, end: dict) -> list[dict]:
    """출발·도착(lat, lng) → 추천 경로 목록. 순서는 카카오가 추천한 순서 그대로다. 모양은 _to_route 참고."""
    body = _call("/routing/publictraffic", {"start_x": start["lng"], "start_y": start["lat"],
                                            "end_x": end["lng"], "end_y": end["lat"]})
    if body["status"] != "OK":
        raise SearchError(STATUS_KIND.get(body["status"], "failed"))
    routes = [_to_route(r, start, end) for r in body["routes"]]
    routes = [r for r in routes if r["legs"]]   # 타는 구간이 하나도 없는 경로는 뺀다
    if not routes:
        raise SearchError("none")
    return routes


def _minutes(sec: float) -> int:
    """초 → 분 (반올림). 1초라도 있으면 최소 1분. 예) 342 → 6, 10 → 1"""
    return max(1, int(sec / 60 + 0.5)) if sec > 0 else 0


def _meters(a: dict, point: list[float]) -> float:
    """두 곳의 직선거리(미터). point = 카카오가 주는 [경도, 위도]"""
    east = (point[0] - a["lng"]) * math.cos(math.radians(a["lat"]))   # 경도 1도는 위도가 높을수록 짧다
    return math.hypot(east, point[1] - a["lat"]) * 111195             # 위도 1도 = 약 111195미터


def _first_walk(outer_sec: int, steps: list[dict], start: dict, end: dict) -> int | None:
    """앞뒤가 합쳐진 걷기(초)에서 "첫 정류장까지"의 몫(분). 직선거리의 비율로 나눈다. 알 수 없으면 None.

    첫 단계의 첫 점이 첫 정류장, 마지막 단계의 마지막 점이 마지막 정류장이다 (12-28에 역 위치와 비교해 확인).
    예) 합쳐서 27분, 앞 629m와 뒤 608m → 27 × 629 ÷ (629 + 608) = 14분
    승강장까지 가는 시간은 들어 있지 않다. 최소 시간은 trip.py가 정한다.
    """
    try:
        before = _meters(start, steps[0]["path"]["points"][0])
        after = _meters(end, steps[-1]["path"]["points"][-1])
    except (KeyError, IndexError, TypeError):   # 좌표가 없음
        return None
    return _minutes(outer_sec * before / (before + after)) if before + after else 0


def _to_route(raw: dict, start: dict, end: dict) -> dict:
    """카카오 경로 하나 → 우리 모양. 환승 i는 구간 i와 구간 i+1 사이다 (routes.py와 같은 규칙).

    {"total_min": 24, "outer_walk_min": 3, "first_walk_min": 2,
     "legs": [{"kind": "subway", "lines": ["5호선"], "express_only": False,
               "board": "장한평", "alight": "왕십리", "via": ["답십리", "마장"], "ride_min": 6}, ...],
     "transfers": [{"walk_min": 5}]}

    outer_walk_min = 첫 정류장까지 걷기 + 마지막 정류장에서 걷기. 카카오가 나눠 주지 않아서 합친 값만 안다.
    first_walk_min = 그중 첫 정류장까지의 몫. 거리로 나눈 어림값이다 (_first_walk)
    """
    legs, walks = [], []   # walks[i] = 구간 i를 타기 바로 전에 걸은 시간(초). 걷기 정보가 없으면 None
    walk = None
    for step in raw["steps"]:
        s = step["properties"]
        if s["type"] == "WALKING":
            walk = (walk or 0) + s["time"]
            continue
        legs.append((_to_leg(s), s["time"]))
        walks.append(walk)
        walk = None

    transfers = []
    for i, sec in enumerate(walks[1:]):
        if sec is not None:
            walk_min = _minutes(sec)
        else:
            # 걷기 단계가 없을 때: 내린 곳에서 그대로 타면 0분, 다른 곳이면 모름(None)
            walk_min = 0 if legs[i][0]["alight"] == legs[i + 1][0]["board"] else None
        transfers.append({"walk_min": walk_min})

    # 앞뒤 걷기 = 총 시간에서 탄 시간과 환승 걷기를 뺀 나머지
    total = raw["properties"]["totalTime"]
    outer = total - sum(sec for _, sec in legs) - sum(sec or 0 for sec in walks[1:])
    # 걷는 시간을 모르는 환승이 있으면 그 시간도 섞여 있으므로, 앞뒤 걷기라고 말할 수 없다
    unknown = outer < 0 or any(t["walk_min"] is None for t in transfers)
    return {"total_min": _minutes(total), "outer_walk_min": None if unknown else _minutes(outer),
            "first_walk_min": None if unknown else _first_walk(outer, raw["steps"], start, end),
            "legs": [leg for leg, _ in legs], "transfers": transfers}


def _to_leg(s: dict) -> dict:
    """타는 구간 하나. 같은 구간을 다니는 노선이 여러 개면 lines에 모두 넣는다 (겹치는 이름은 한 번만)."""
    return {
        "kind": "subway" if s["type"] == "SUBWAY" else "bus",
        "lines": list(dict.fromkeys(v["name"] for v in s["vehicles"])),
        "express_only": bool(s["vehicles"]) and all(v["type"] == "급행" for v in s["vehicles"]),
        "board": s["stops"][0]["name"],
        "alight": s["stops"][-1]["name"],
        "via": [x["name"] for x in s["stops"][1:-1]],   # 그 사이에 지나는 역들. 도는 노선에서 방향을 정할 때 쓴다
        "ride_min": _minutes(s["time"]),
    }
