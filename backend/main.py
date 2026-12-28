# 서버(창구) 파일. 화면(frontend)의 요청을 받아서 계산 결과를 돌려준다.
# 실행(backend 폴더에서): uv run fastapi dev

from datetime import datetime
from typing import Annotated

from fastapi import FastAPI, HTTPException, Query, Response
from pydantic import BaseModel, Field

import bus                                          # 버스 도착정보
import config
import kakao as finder                              # 길찾기. 다른 길찾기로 바꿀 때는 이 줄만 고친다
import subway                                       # ④ 서울시 API에서 가져오기 + 손질
from calculator import build_plans, transfer_range  # ③ 계산 규칙
from routes import ROUTES, find_route               # 경로 정보

app = FastAPI()

# 화면에 보여 줄 등급 기준(분). 화면이 숫자를 따로 갖지 않게 여기서 같이 보낸다
LEVELS = {"tight_under_min": config.TIGHT_UNDER_MIN, "relaxed_from_min": config.RELAXED_FROM_MIN}


@app.get("/api/routes")
def route_list():
    """고를 수 있는 경로 목록 (시작 화면용). 예) [{"id": "...", "from": "장한평", "to": "이촌"}]"""
    return [{"id": r["id"], "from": r["from"], "to": r["to"]} for r in ROUTES]


def subway_options(route: dict) -> list[dict]:
    """경로에서 타는 지하철들"""
    return [o for leg in route["legs"] for o in leg["options"] if o["kind"] == "subway"]


def leg_rides(leg: dict, now: datetime, live: dict) -> tuple[list[dict], datetime | None, bool]:
    """구간 하나에서 탈 수 있는 것들: (목록, 언제까지 다 아는지, 받았는지). 한 구간에는 지하철만 있거나 버스만 있다.

    지하철은 시간표가 있어서 막차까지 다 안다(None). 달리는 열차는 실시간 위치, 나머지는 시간표로 계산한다.
    """
    if leg["options"][0]["kind"] == "bus":
        return bus.arrivals(leg, now)
    found = [{**train, "option": i} for i, option in enumerate(leg["options"])
             for train in subway.arrivals(option, now, live[option["line"]])]
    return found, None, True


@app.get("/api/plans")
def plans(route: str = ROUTES[0]["id"],
          pace: Annotated[int, Query(ge=config.PACE_LOWEST, le=config.PACE_HIGHEST)] = config.PACE_NORMAL):
    """출발 계획 목록. 예) {"past": {...}, "upcoming": [{...}, ...], "error": false}

    route = 경로 id (routes.py). 없으면 첫 번째 경로. 모르는 id면 404 오류 (404 = 찾는 것이 없음)
    pace  = 걸음 속도: 보통 10분 걸리는 길을 몇 분에 걷는지. 예) /api/plans?pace=12 → 느린 걸음. 없으면 10
    5~20을 벗어나거나 숫자가 아니면, FastAPI가 계산하기 전에 422 오류로 막는다. (ge = 이상, le = 이하)
    실시간을 받지 못한 노선은 시간표로 계산하고 live_failed에 적는다.
    계산할 수 없으면(시간표가 없는 구간 등) 빈 목록과 error: true → 화면은 --:--
    """
    found = find_route(route)
    if found is None:
        raise HTTPException(status_code=404, detail="없는 경로입니다")

    now = datetime.now(subway.KST)
    # 등급 기준과 막대 범위는 오류일 때도 보낸다. 막대로 거르는 일은 화면이 한다
    rules = {"levels": LEVELS, "transfer_range": transfer_range(found, pace)}
    try:
        # 지하철 노선마다 실시간 위치. 받지 못한 노선은 None
        live = {line: subway.get_positions(line) for line in dict.fromkeys(o["line"] for o in subway_options(found))}
        # 구간마다 (타는 곳에 오는 것들, 언제까지 다 아는지, 실시간을 받았는지)
        rides = [leg_rides(leg, now, live) for leg in found["legs"]]
        trains = [x[0] for x in rides]
        result = build_plans(now, found, trains, pace, tuple(x[1] for x in rides))
    except Exception as e:
        # 오류 내용(e)에는 인증키가 든 주소가 섞일 수 있어서, 오류 종류만 남긴다. 예) ConnectTimeout
        print("계산 실패:", type(e).__name__)
        return {"past": None, "upcoming": [], "delays": [], "live_failed": [], "bus_failed": False, **rules, "error": True}
    # 노선마다 지금 평균 몇 분 늦는지 (모르거나, 아직 화면에 보여 주지 않기로 한 노선이면 null)
    delays = [{"line": o["line"], "delay_min": subway.average_delay(t) if o["show_delay"] else None}
              for leg, t in zip(found["legs"], trains) for o in leg["options"] if o["kind"] == "subway"]
    # 실시간을 받지 못해 시간표로 보여 주는 노선들. 예) ["5호선"]. 모두 받았으면 빈 목록
    live_failed = [line for line, rows in live.items() if rows is None]
    return {**result, "delays": delays, "live_failed": live_failed,
            "bus_failed": not all(x[2] for x in rides), **rules, "error": False}   # bus_failed: 버스를 못 받아 "약 N분마다"로만 보여 준다


# ─────────────────────────────────────────────
# 출발·도착으로 길찾기 (위의 /api/plans와는 이어져 있지 않다)
# ─────────────────────────────────────────────
# 검색어와 좌표는 집 위치일 수 있다. 주소(URL)는 접속 기록에 남으므로, POST로 받아서 요청의 본문에 담는다.
class PlaceQuery(BaseModel):
    query: str = Field(min_length=1, max_length=100)


class Place(BaseModel):
    lat: float = Field(ge=-90, le=90)     # 위도
    lng: float = Field(ge=-180, le=180)   # 경도


class Trip(BaseModel):
    start: Place
    end: Place


def search(response: Response, name: str, work) -> dict:
    """길찾기 일(work)을 한 번 하고 {name: 결과, "error": 실패 종류 또는 None}으로 돌려준다.

    결과는 서버에 저장하지 않고, 로그에는 실패한 종류만 남긴다.
    """
    response.headers["Cache-Control"] = "no-store"   # 브라우저나 중간 서버도 저장하지 말라는 표시
    try:
        return {name: work(), "error": None}
    except finder.SearchError as e:
        kind = e.kind
        print("길찾기 실패:", kind)
    except Exception as e:   # 응답 모양이 갑자기 바뀐 경우 등. 내용은 빼고 종류만 남긴다
        kind = "failed"
        print("길찾기 실패:", type(e).__name__)
    return {name: [], "error": kind}


@app.post("/api/places")
def places(body: PlaceQuery, response: Response):
    """장소 후보. 예) {"places": [{"name", "address", "lat", "lng"}], "error": null}"""
    query = body.query.strip()
    if not query:
        return {"places": [], "error": "none"}
    return search(response, "places", lambda: finder.find_places(query))


@app.post("/api/directions")
def directions(body: Trip, response: Response):
    """추천 경로. 예) {"directions": [{"total_min", "outer_walk_min", "legs", "transfers"}], "error": null}

    error: "none" 결과 없음, "same" 출발과 도착이 같음, "limit" 한도 초과, "failed" 연결 실패
    """
    a, b = body.start, body.end
    if max(abs(a.lat - b.lat), abs(a.lng - b.lng)) < config.SAME_PLACE_DEG:
        return {"directions": [], "error": "same"}   # 물어볼 필요가 없으니 한도를 쓰지 않는다
    return search(response, "directions", lambda: finder.find_routes(a.model_dump(), b.model_dump()))
