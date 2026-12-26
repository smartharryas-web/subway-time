# 서버(창구) 파일. 화면(frontend)의 요청을 받아서 계산 결과를 돌려준다.
# 실행(backend 폴더에서): uv run fastapi dev

from datetime import datetime
from typing import Annotated

from fastapi import FastAPI, HTTPException, Query

import config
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


@app.get("/api/plans")
def plans(route: str = ROUTES[0]["id"],
          pace: Annotated[int, Query(ge=config.PACE_LOWEST, le=config.PACE_HIGHEST)] = config.PACE_NORMAL):
    """출발 계획 목록. 예) {"past": {...}, "upcoming": [{...}, ...], "error": false}

    route = 경로 id (routes.py). 없으면 첫 번째 경로. 모르는 id면 404 오류 (404 = 찾는 것이 없음)
    pace  = 걸음 속도: 보통 10분 걸리는 길을 몇 분에 걷는지. 예) /api/plans?pace=12 → 느린 걸음. 없으면 10
    5~20을 벗어나거나 숫자가 아니면, FastAPI가 계산하기 전에 422 오류로 막는다. (ge = 이상, le = 이하)
    API 오류가 나면 빈 목록과 error: true → 화면은 --:--
    """
    found = find_route(route)
    if found is None:
        raise HTTPException(status_code=404, detail="없는 경로입니다")

    now = datetime.now(subway.KST)
    # 등급 기준과 막대 범위는 오류일 때도 보낸다. 막대로 거르는 일은 화면이 한다
    rules = {"levels": LEVELS, "transfer_range": transfer_range(found, pace)}
    try:
        # 구간마다 타는 역에 오는 열차들. 달리는 열차는 실시간 위치, 출발 전 열차는 시간표
        trains = [subway.arrivals(leg, now) for leg in found["legs"]]
        result = build_plans(now, found, trains, pace)
    except Exception as e:
        # 오류 내용(e)에는 인증키가 든 주소가 섞일 수 있어서, 오류 종류만 남긴다. 예) ConnectTimeout
        print("계산 실패:", type(e).__name__)
        return {"past": None, "upcoming": [], "delays": [], **rules, "error": True}
    # 노선마다 지금 평균 몇 분 늦는지 (모르면 null)
    delays = [{"line": leg["line"], "delay_min": subway.average_delay(t)} for leg, t in zip(found["legs"], trains)]
    return {**result, "delays": delays, **rules, "error": False}
