# 코드 구조를 바꿔도 결과가 그대로인지 확인하는 비교 테스트.
# snapshot.json에는 고정된 시각, 가짜 시간표, 가짜 열차 위치와 그때 나왔던 결과가 저장되어 있다.
# 계산 규칙을 일부러 바꾼 것이 아니라면 snapshot.json을 고치지 않는다.

import json
from datetime import datetime
from pathlib import Path
from unittest.mock import patch

import pytest
from fastapi.testclient import TestClient

import main
import subway
import timetable

SNAPSHOT = json.loads((Path(__file__).parent / "snapshot.json").read_text(encoding="utf-8"))


def simple(p: dict | None) -> dict | None:
    """응답의 계획 하나를, 응답 모양이 바뀌어도 비교할 수 있는 단순한 모양으로 바꾼다."""
    if p is None:
        return None
    first, second = p["legs"]
    [transfer] = p["transfers"]
    assert p["total_transfer_min"] == transfer["transfer_min"]
    return {
        "leave": [p["leave_at"], p["leave_in_min"], p["is_past"]],
        "first_train": [first["board_at"], first["alight_at"]],
        "second_train": [second["board_at"], second["alight_at"], second["train_no"], second["status"],
                         second["delay_min"], second["station"], second["stops_away"]],
        "transfer": [transfer["walk_min"], transfer["wait_min"], transfer["transfer_min"], p["level"]],
        "walk": [p["walk_to_station_min"], p["total_walk_min"], p["buffer_min"]],
    }


def ask(case: dict, pace: int) -> dict:
    """저장된 시각과 열차로 /api/plans를 불러 본다. 진짜 API와 시간표 파일은 쓰지 않는다."""
    def fake_positions(line):
        if case["trains"] is None:
            raise ConnectionError   # 서울시 API가 실패한 상황
        return case["trains"][line]

    subway._cache.clear()
    with (patch.object(main, "datetime") as clock,
          patch.object(subway, "fetch_positions", fake_positions),
          patch.object(timetable, "load", lambda: case["timetable"])):
        clock.now.return_value = datetime.fromisoformat(case["now"]).replace(tzinfo=subway.KST)
        r = TestClient(main.app).get(f"/api/plans?pace={pace}").json()
    subway._cache.clear()
    return {"past": simple(r["past"]), "upcoming": [simple(p) for p in r["upcoming"]],
            "delay_min": r["delays"][-1]["delay_min"] if r["delays"] else None, "levels": r["levels"],
            "transfer_range": r["transfer_range"], "error": r["error"]}


@pytest.mark.parametrize("pace", [8, 10, 12])
@pytest.mark.parametrize("name", SNAPSHOT)
def test_same_as_saved(name, pace):
    case = SNAPSHOT[name]
    assert ask(case, pace) == case["expected"][str(pace)]
