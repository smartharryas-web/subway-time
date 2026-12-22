# 서버(창구) 파일. 화면(frontend)의 요청을 받아서 계산 결과를 돌려준다.
# 실행(backend 폴더에서): uv run fastapi dev

from datetime import datetime

from fastapi import FastAPI

import subway                       # ④ 서울시 API에서 가져오기 + 손질
from calculator import build_plans  # ③ 계산 규칙

app = FastAPI()


@app.get("/api/plans")
def plans():
    """출발 계획 목록. 예) {"past": {...}, "upcoming": [{...}, ...], "error": false}
    API 오류가 나면 빈 목록과 error: true → 화면은 --:--
    """
    now = datetime.now(subway.KST)
    try:
        result = build_plans(now,
                             subway.line5_arrivals(now),   # 5호선: 실시간 위치
                             subway.gyeongui_arrivals())   # 경의중앙선: 실시간 위치
    except Exception as e:
        # 오류 내용(e)에는 인증키가 든 주소가 섞일 수 있어서, 오류 종류만 남긴다. 예) ConnectTimeout
        print("계산 실패:", type(e).__name__)
        return {"past": None, "upcoming": [], "error": True}
    return {**result, "error": False}
