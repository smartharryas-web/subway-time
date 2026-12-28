# 길찾기로 찾은 경로를, 나갈 시각을 계산할 수 있는 경로(routes.py와 같은 모양)로 바꾸는 파일.
# 카카오의 항목 이름은 여기서 모른다. kakao.py가 바꿔 준 "우리 모양"만 받는다.
#
# 지켜야 할 것
# - 받은 경로를 저장하거나 출력하지 않는다. 계산이 끝나면 버린다.
# - 노선, 역, 걷는 시간 중 하나라도 확실하지 않으면 짐작하지 않고 이유(Cannot)를 알려 준다.

from datetime import datetime

import config
import timetable
from routes import subway as subway_option
from subway import station_name

# 계산할 수 있는 노선 → (짧은 이름, 그림, 지금 평균 지연을 보여 줄지). 저장한 시간표가 있는 노선만 적는다
LINES = {
    "4호선": ("4호선", "🚇", True),
    "5호선": ("5호선", "🚇", False),
    "경의중앙선": ("경의중앙", "🚆", True),
}


class Cannot(Exception):
    """이 경로의 나갈 시각은 계산할 수 없다. reason = 화면에 보여 줄 이유. 예) "2호선은 아직 지원하지 않아요" """

    def __init__(self, reason: str):
        super().__init__(reason)
        self.reason = reason


def topic(word: str) -> str:
    """받침이 있으면 "은", 없으면 "는"을 붙인다. 예) 2호선 → 2호선은, 공항철도 → 공항철도는"""
    last = ord(word[-1]) - ord("가")
    return word + ("은" if 0 <= last < 11172 and last % 28 else "는")


def connected(line: str, board: str, alight: str, now: datetime) -> bool:
    """오늘 시간표에, 갈아타지 않고 board에서 타 alight에서 내릴 수 있는 열차가 있는지"""
    return any(board in t["stops"] and alight in t["stops"] and t["stops"][board] < t["stops"][alight]
               and not {board, alight} & t["passes"] for t in timetable.line_trains(line, now).values())


def make_leg(leg: dict, now: datetime) -> dict:
    """타는 구간 하나. 노선이 여러 개면 모두 계산할 수 있어야 한다.

    하나라도 빠지면 먼저 오는 열차를 놓쳐서, 기다리는 시간이 실제보다 길게 나오기 때문이다.
    역 이름은 괄호만 떼고, 그 노선의 시간표에 똑같은 이름이 있을 때만 쓴다. 비슷한 이름으로 짐작하지 않는다.
    """
    if leg["kind"] != "subway":
        raise Cannot("버스가 들어 있어요")
    for line in leg["lines"]:
        if line not in LINES:
            raise Cannot(f"{topic(line)} 아직 지원하지 않아요")
    board, alight = station_name(leg["board"]), station_name(leg["alight"])
    if not leg["lines"] or not all(connected(line, board, alight, now) for line in leg["lines"]):
        raise Cannot("시간표에서 역을 찾지 못했어요")
    options = []
    for line in leg["lines"]:
        short, icon, show_delay = LINES[line]
        options.append({**subway_option(line, short, icon, board, alight, show_delay), "express_only": leg["express_only"]})
    return {"options": options}


def make_route(found: dict, now: datetime, my_walk_min: int | None = None) -> dict:
    """찾은 경로 → routes.py와 같은 모양. 계산할 수 없으면 Cannot.

    found: {"legs": [{"kind", "lines", "express_only", "board", "alight"}], "transfers": [{"walk_min"}], "first_walk_min"}
    my_walk_min: 사용자가 직접 고친 첫 역까지의 시간. 내 걸음으로 잰 값이라 걸음 속도를 또 적용하지 않는다
    """
    legs, transfers = found["legs"], found["transfers"]
    if any(leg["kind"] != "subway" for leg in legs):
        raise Cannot("버스가 들어 있어요")
    if len(legs) > 2:
        raise Cannot(f"갈아타는 곳이 {len(legs) - 1}번이에요. 지금은 한 번까지만 볼 수 있어요")
    made = [make_leg(leg, now) for leg in legs]
    # 걷는 시간이 없거나 0분이면 길찾기가 알려 주지 않은 것이다. 짧게 잡으면 열차를 놓치므로 계산하지 않는다
    if len(transfers) != len(legs) - 1 or any(not t["walk_min"] for t in transfers):
        raise Cannot("갈아타며 걷는 시간을 알 수 없어요")
    if my_walk_min is None:
        if found["first_walk_min"] is None:
            raise Cannot("첫 역까지 걷는 시간을 알 수 없어요")
        first = {"walk_min": max(config.FIRST_WALK_LOWEST_MIN, found["first_walk_min"])}
    else:
        first = {"walk_min": my_walk_min, "walk_fixed": True}
    return {**first, "legs": made,
            "transfers": [{"station": made[i]["options"][0]["alight"], "walk_min": t["walk_min"]} for i, t in enumerate(transfers)]}


def check(found: dict, now: datetime) -> dict:
    """추천 목록에 표시할 결과. 시간표만 보고 정하므로 서울시 API를 부르지 않는다.

    예) {"ok": True, "reason": None} 또는 {"ok": False, "reason": "2호선은 아직 지원하지 않아요"}
    """
    try:
        make_route(found, now)
    except Cannot as e:
        return {"ok": False, "reason": e.reason}
    return {"ok": True, "reason": None}
