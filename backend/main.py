# 서버(창구) 파일. 화면(frontend)의 요청을 받아서 계산 결과를 돌려준다.
# 실행(backend 폴더에서): uv run fastapi dev

from datetime import datetime
from typing import Annotated

from fastapi import FastAPI, Query

import config
import subway                       # ④ 서울시 API에서 가져오기 + 손질
from calculator import build_plans  # ③ 계산 규칙

app = FastAPI()

# 화면에 보여 줄 등급 기준(분). 화면이 숫자를 따로 갖지 않게 여기서 같이 보낸다
LEVELS = {"tight_under_min": config.TIGHT_UNDER_MIN, "relaxed_from_min": config.RELAXED_FROM_MIN}
# 화면 아래 "환승 N분 이하만 보기" 막대의 범위(분). 거르는 일은 화면이 한다
TRANSFER_RANGE = {"min": config.TRANSFER_MIN, "max": config.TRANSFER_MIN + config.MAX_TRANSFER_WAIT_MIN}


@app.get("/api/plans")
def plans(walk: Annotated[int, Query(ge=config.WALK_LOWEST, le=config.WALK_HIGHEST)] = config.WALK_MIN):
    """출발 계획 목록. 예) {"past": {...}, "upcoming": [{...}, ...], "error": false}

    walk = 도보 시간(분). 예) /api/plans?walk=5 → 5분 걸린다고 보고 계산. 없으면 4분
    1~30을 벗어나거나 숫자가 아니면, FastAPI가 계산하기 전에 422 오류로 막는다. (ge = 이상, le = 이하)
    API 오류가 나면 빈 목록과 error: true → 화면은 --:--
    """
    now = datetime.now(subway.KST)
    try:
        # 두 노선 모두: 달리는 열차는 실시간 위치, 출발 전 열차는 시간표
        gyeongui = subway.gyeongui_arrivals(now)
        result = build_plans(now, subway.line5_arrivals(now), gyeongui, walk)
    except Exception as e:
        # 오류 내용(e)에는 인증키가 든 주소가 섞일 수 있어서, 오류 종류만 남긴다. 예) ConnectTimeout
        print("계산 실패:", type(e).__name__)
        return {"past": None, "upcoming": [], "delay_min": None,
                "levels": LEVELS, "transfer_range": TRANSFER_RANGE, "error": True}
    return {**result, "delay_min": subway.average_delay(gyeongui),
            "levels": LEVELS, "transfer_range": TRANSFER_RANGE, "error": False}
