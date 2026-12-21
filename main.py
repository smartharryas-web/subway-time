# 서버(창구) 파일. 브라우저의 요청을 받아서 화면이나 계산 결과를 돌려준다.
# 실행: uvicorn main:app --host 0.0.0.0 --port 8000

from datetime import datetime
from pathlib import Path

from fastapi import FastAPI
from fastapi.responses import FileResponse

import subway                       # ④ 서울시 API에서 가져오기 + 손질
from calculator import build_plans  # ③ 계산 규칙

BASE_DIR = Path(__file__).parent  # 이 파일이 있는 폴더

app = FastAPI()


@app.get("/")
def home():
    # 브라우저가 첫 화면을 달라고 하면 index.html 파일을 그대로 보내 준다.
    return FileResponse(BASE_DIR / "index.html")


@app.get("/api/plans")
def plans():
    """출발 계획 목록. 예) {"past": {...}, "upcoming": [{...}, ...], "error": false}
    API 오류가 나면 빈 목록과 error: true → 화면은 --:--
    """
    now = datetime.now(subway.KST)
    try:
        result = build_plans(now,
                             subway.line5_arrivals(now),   # 5호선: 시간표
                             subway.gyeongui_arrivals())   # 경의중앙선: 실시간 위치
    except Exception as e:
        print("계산 실패:", e)
        return {"past": None, "upcoming": [], "error": True}
    return {**result, "error": False}
