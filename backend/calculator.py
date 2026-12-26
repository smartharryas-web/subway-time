# "나가야 할 시각" 목록을 계산하는 규칙만 모아 둔 파일.
# API를 부르지 않고, 경로 정보와 열차 도착 시각만 받아서 계산하므로 테스트하기 쉽다.
# 노선과 역 이름은 여기서 모른다. 이름은 routes.py에 있다.

from datetime import datetime, timedelta

import config


def walk_minutes(normal_min: int, pace: int) -> int:
    """걸음 속도에 맞춘 도보 시간(분). 모든 도보 시간은 이 함수로 계산한다.

    normal_min: 보통 걸음으로 걸리는 시간(분)
    pace:       보통 10분 걸리는 길을 나는 몇 분에 걷는지 (8 빠름, 10 보통, 12 느림)
    예) 보통 5분 거리를 느린 걸음(12)으로 → 5 × 12 ÷ 10 = 6분

    분 단위로 반올림하고(0.5는 올림), 아무리 짧아도 1분이다.
    파이썬의 round()는 2.5를 2로 만들어서(짝수 쪽으로 반올림) 쓰지 않는다. 0.5를 더하고 소수점을 버린다.
    """
    return max(1, int(normal_min * pace / config.PACE_NORMAL + 0.5))


def check_route(route: dict) -> None:
    """계산할 수 있는 모양의 경로인지 확인한다. 지금은 환승이 한 번인 경로만 계산한다."""
    legs, transfers = len(route["legs"]), len(route["transfers"])
    if legs != 2 or transfers != 1:
        raise ValueError(f"환승이 한 번인 경로(구간 2개, 환승 1개)만 계산할 수 있습니다. 받은 경로: 구간 {legs}개, 환승 {transfers}개")


def transfer_range(route: dict, pace: int) -> dict:
    """화면 아래 "환승 N분 이하만 보기" 막대의 범위(분).

    예) 갈아타러 걷기가 5분이면 {"min": 5, "max": 12}  (12 = 5 + 기다림 상한 7)
    """
    check_route(route)
    walk = walk_minutes(route["transfers"][0]["walk_min"], pace)
    return {"min": walk, "max": walk + config.MAX_TRANSFER_WAIT_MIN}


def transfer_level(wait_min: float) -> str:
    """환승역에서 기다리는 시간(분)으로 환승 여유를 세 단계로 나눈다.

    예) 1분 → "촉박", 3분 → "적당", 6분 → "여유"
    """
    if wait_min < config.TIGHT_UNDER_MIN:
        return "촉박"
    if wait_min < config.RELAXED_FROM_MIN:
        return "적당"
    return "여유"


def make_combos(route: dict, trains: list[list[dict]], pace: int) -> list[dict]:
    """두 번째 열차마다 '환승역에서 가장 덜 기다리는 첫 번째 열차'를 짝지어 조합(출발 계획)을 만든다.

    route:  routes.py의 경로 하나
    trains: 구간마다 "타는 역에 오는 열차 목록". 구간 순서와 같다. 이미 지난 열차도 들어 있다
            예) [[첫 구간 열차들], [두 번째 구간 열차들]]
            열차 하나 = {"at": 타는 역 시각, "alight_at": 내리는 역 시각, "train_no": ..., ...}
    pace:   걸음 속도 (walk_minutes 설명 참고)
    """
    check_route(route)
    first_trains, second_trains = trains

    walk_min = walk_minutes(route["walk_min"], pace)                           # 첫 역까지 걷기
    transfer_walk_min = walk_minutes(route["transfers"][0]["walk_min"], pace)  # 갈아타러 걷기

    transfer = timedelta(minutes=transfer_walk_min)
    walk = timedelta(minutes=walk_min)
    buffer = timedelta(minutes=config.BUFFER_MIN)            # 여유 1분

    combos = []
    for second in sorted(second_trains, key=lambda x: x["at"]):
        if second["gone"]:   # 갈아탈 열차가 이미 떠났으면, 뛰어도 탈 수 없는 계획이다
            continue
        must_arrive = second["at"] - transfer          # 첫 열차가 환승역에 이 시각까지 와야 환승이 된다
        ok_trains = [x for x in first_trains if x["alight_at"] <= must_arrive]
        if not ok_trains:
            continue
        first = max(ok_trains, key=lambda x: x["alight_at"])  # 마감 전 가장 늦은 열차 → 환승역에서 가장 덜 기다림
        arrive = first["alight_at"]                    # 첫 열차가 환승역에 도착
        combos.append({
            "leave": first["at"] - buffer - walk,      # 나갈 시각
            "first": first,
            "second": second,
            "arrive": arrive,
            "wait": second["at"] - (arrive + transfer),   # 환승역에서 두 번째 열차를 기다리는 시간
            "walk_min": walk_min,
            "transfer_walk_min": transfer_walk_min,
        })

    # 같은 첫 열차를 타는 조합이 여러 개면(두 번째 열차가 연달아 올 때) 덜 기다리는 하나만 남긴다
    best = {}
    for c in combos:
        at = c["first"]["at"]
        if at not in best or c["wait"] < best[at]["wait"]:
            best[at] = c
    return sorted(best.values(), key=lambda c: c["leave"])


def pick_good(combos: list[dict]) -> list[dict]:
    """환승역 기다림이 7분(MAX_TRANSFER_WAIT_MIN) 이하인 조합만 남긴다.
    하나도 없으면 기다림이 가장 짧은 조합 하나를 남긴다.
    """
    max_wait = timedelta(minutes=config.MAX_TRANSFER_WAIT_MIN)
    good = [c for c in combos if c["wait"] <= max_wait]
    if good or not combos:
        return good
    return [min(combos, key=lambda c: (c["wait"], c["leave"]))]


def leg_json(leg: dict, train: dict, alight_at: datetime | None) -> dict:
    """타는 구간 하나를 화면에 보내기 좋은 모양으로 바꾼다. 역과 노선 이름은 경로 정보를 그대로 옮긴다."""
    return {
        "line": leg["line"],
        "line_short": leg["line_short"],
        "icon": leg["icon"],
        "board": leg["board"],
        "alight": leg["alight"],
        "board_at": train["at"].strftime("%H:%M"),
        "alight_at": alight_at.strftime("%H:%M") if alight_at else None,   # 이동 시간을 모르면 None
        "train_no": train["train_no"],
        "status": train["status"],            # live 실시간 / timetable 시간표 / unknown 확인 안 됨
        "delay_min": train["delay_min"],      # 시간표보다 늦은 분 (모르면 None)
        "station": train["station"],          # 열차가 지금 있는 역 (모르면 None)
        "stops_away": train["stops_away"],    # 타는 역까지 남은 정거장 수 (모르면 None)
    }


def to_json(c: dict, route: dict, now: datetime, is_past: bool) -> dict:
    """조합 하나를 화면에 보내기 좋은 모양(글자·숫자)으로 바꾼다."""
    # 환승역에서 기다리는 시간. 초는 버린다. 예) 4분 40초 → 4분
    # 반올림하면 "5분"인데 등급은 "적당"(5분 미만)이 되어 기준과 안 맞아 보인다
    wait_min = int(c["wait"].total_seconds() // 60)
    # 환승 = 먼저 탄 열차가 환승역에 도착한 때부터 다음 열차가 환승역에 올 때까지 (갈아타러 걷기 + 기다림)
    # 화면에 보이는 두 숫자를 더해서, 합이 항상 맞게 한다
    transfer_min = c["transfer_walk_min"] + wait_min
    first_leg, second_leg = route["legs"]
    return {
        "leave_at": c["leave"].strftime("%H:%M"),
        "leave_in_min": int((c["leave"] - now).total_seconds() // 60),  # 몇 분 뒤 (지났으면 음수)
        "is_past": is_past,
        "level": transfer_level(c["wait"].total_seconds() / 60),
        "buffer_min": config.BUFFER_MIN,           # 여유 1분 = 첫 역 승강장에서 기다리는 시간
        "walk_to_station_min": c["walk_min"],
        "total_walk_min": c["walk_min"] + c["transfer_walk_min"],   # 이 계획에서 걷는 시간 전부
        "total_transfer_min": transfer_min,        # 환승 시간 전부 (지금은 환승이 한 번이라 아래와 같다)
        "legs": [
            leg_json(first_leg, c["first"], c["arrive"]),
            leg_json(second_leg, c["second"], c["second"]["alight_at"]),
        ],
        "transfers": [{
            "station": route["transfers"][0]["station"],
            "walk_min": c["transfer_walk_min"],
            "wait_min": wait_min,
            "transfer_min": transfer_min,
        }],
    }


def build_plans(now: datetime, route: dict, trains: list[list[dict]], pace: int = config.PACE_NORMAL) -> dict:
    """화면에 보여 줄 출발 계획 목록을 만든다.

    past:     이미 지나간 시각 중 가장 최근의 좋은 계획 1개 (뛰면 탈 수도 있으니까)
    upcoming: 오늘 앞으로 나갈 수 있는 좋은 계획 전부, 막차까지 (빠른 순)
    """
    combos = make_combos(route, trains, pace)

    past = pick_good([c for c in combos if c["leave"] < now])
    upcoming = pick_good([c for c in combos if c["leave"] >= now])

    return {
        "past": to_json(past[-1], route, now, True) if past else None,   # 지난 것 중 가장 최근
        "upcoming": [to_json(c, route, now, False) for c in upcoming],
    }
