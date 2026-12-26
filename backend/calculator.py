# "나가야 할 시각" 목록을 계산하는 규칙만 모아 둔 파일.
# API를 부르지 않고 시각 목록만 받아서 계산하므로, 테스트하기 쉽다.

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


def transfer_range(pace: int) -> dict:
    """화면 아래 "환승 N분 이하만 보기" 막대의 범위(분). 예) 보통 걸음 → {"min": 5, "max": 12}"""
    walk = walk_minutes(config.TRANSFER_MIN, pace)
    return {"min": walk, "max": walk + config.MAX_TRANSFER_WAIT_MIN}


def transfer_level(wait_min: float) -> str:
    """왕십리 기다림(분)으로 환승 여유를 세 단계로 나눈다.

    예) 1분 → "촉박", 3분 → "적당", 6분 → "여유"
    """
    if wait_min < config.TIGHT_UNDER_MIN:
        return "촉박"
    if wait_min < config.RELAXED_FROM_MIN:
        return "적당"
    return "여유"


def make_combos(line5: list[datetime], gyeongui: list[dict], pace: int = config.PACE_NORMAL) -> list[dict]:
    """경의중앙선 열차마다 '가장 덜 기다리는 5호선'을 짝지어 조합(출발 계획)을 만든다.

    line5:    5호선 장한평 도착 시각들 (이미 지난 열차도 들어 있다)
    gyeongui: [{"at": 왕십리 도착 시각, "station": 지금 역, "stops_away": 정거장 수}, ...]
    pace:     걸음 속도 (walk_minutes 설명 참고)
    """
    walk_min = walk_minutes(config.WALK_MIN, pace)               # 역까지 걷기 (보통 4분)
    transfer_walk_min = walk_minutes(config.TRANSFER_MIN, pace)  # 갈아타러 걷기 (보통 5분)

    ride = timedelta(minutes=config.LINE5_RIDE_MIN)          # 5호선 이동 6분
    transfer = timedelta(minutes=transfer_walk_min)
    walk = timedelta(minutes=walk_min)
    buffer = timedelta(minutes=config.BUFFER_MIN)            # 여유 1분

    combos = []
    for g in sorted(gyeongui, key=lambda x: x["at"]):
        must_arrive = g["at"] - ride - transfer   # 5호선이 장한평에 이 시각까지 와야 환승이 된다
        ok_trains = [f for f in line5 if f <= must_arrive]
        if not ok_trains:
            continue
        f = max(ok_trains)                        # 마감 전 가장 늦은 5호선 → 왕십리에서 가장 덜 기다림
        wait = g["at"] - (f + ride + transfer)    # 왕십리에서 경의중앙선 기다리는 시간
        combos.append({
            "leave": f - buffer - walk,           # 캠퍼스에서 나갈 시각
            "line5": f,                           # 5호선 장한평 도착
            "line5_wangsimni": f + ride,          # 5호선 왕십리 도착
            "gyeongui": g,                        # 경의중앙선 정보
            "wait": wait,
            "walk_min": walk_min,
            "transfer_walk_min": transfer_walk_min,
        })

    # 같은 5호선을 타는 조합이 여러 개면(경의중앙선이 연달아 올 때) 덜 기다리는 하나만 남긴다
    best_by_line5 = {}
    for c in combos:
        if c["line5"] not in best_by_line5 or c["wait"] < best_by_line5[c["line5"]]["wait"]:
            best_by_line5[c["line5"]] = c
    return sorted(best_by_line5.values(), key=lambda c: c["leave"])


def pick_good(combos: list[dict]) -> list[dict]:
    """왕십리 기다림이 7분(MAX_TRANSFER_WAIT_MIN) 이하인 조합만 남긴다.
    하나도 없으면 기다림이 가장 짧은 조합 하나를 남긴다.
    """
    max_wait = timedelta(minutes=config.MAX_TRANSFER_WAIT_MIN)
    good = [c for c in combos if c["wait"] <= max_wait]
    if good or not combos:
        return good
    return [min(combos, key=lambda c: (c["wait"], c["leave"]))]


def to_json(c: dict, now: datetime, is_past: bool) -> dict:
    """조합 하나를 화면에 보내기 좋은 모양(글자·숫자)으로 바꾼다."""
    # 왕십리에서 기다리는 시간. 초는 버린다. 예) 4분 40초 → 4분
    # 반올림하면 "5분"인데 등급은 "적당"(5분 미만)이 되어 기준과 안 맞아 보인다
    wait_g = int(c["wait"].total_seconds() // 60)
    return {
        "leave_at": c["leave"].strftime("%H:%M"),
        "leave_in_min": int((c["leave"] - now).total_seconds() // 60),  # 몇 분 뒤 (지났으면 음수)
        "line5_at_jangpyeong": c["line5"].strftime("%H:%M"),
        "line5_at_wangsimni": c["line5_wangsimni"].strftime("%H:%M"),
        "gyeongui_at_wangsimni": c["gyeongui"]["at"].strftime("%H:%M"),
        "gyeongui_station": c["gyeongui"]["station"],
        "gyeongui_stops_away": c["gyeongui"]["stops_away"],
        "gyeongui_train_no": c["gyeongui"].get("train_no"),  # 열차 번호: 화면이 "어떤 계획을 열었는지" 기억할 때 쓴다
        "gyeongui_status": c["gyeongui"].get("status", "live"),  # live 실시간 / timetable 시간표 / unknown 확인 안 됨
        "gyeongui_delay_min": c["gyeongui"].get("delay_min"),    # 시간표보다 늦은 분 (모르면 None)
        "wait_line5_min": config.BUFFER_MIN,       # 여유 1분 = 장한평 승강장에서 기다리는 시간
        # 환승 = 5호선이 왕십리에 도착한 때부터 경의중앙선이 왕십리에 도착할 때까지 (갈아타러 걷기 + 기다림)
        # 화면에 보이는 두 숫자를 더해서, 합이 항상 맞게 한다
        "transfer_walk_min": c["transfer_walk_min"],
        "wait_gyeongui_min": wait_g,
        "transfer_min": c["transfer_walk_min"] + wait_g,
        # 이 계획에서 걷는 시간: 역까지 + 갈아타러
        "walk_to_station_min": c["walk_min"],
        "total_walk_min": c["walk_min"] + c["transfer_walk_min"],
        "level": transfer_level(c["wait"].total_seconds() / 60),
        "is_past": is_past,
    }


def build_plans(now: datetime, line5: list[datetime], gyeongui: list[dict],
                pace: int = config.PACE_NORMAL) -> dict:
    """화면에 보여 줄 출발 계획 목록을 만든다.

    past:     이미 지나간 시각 중 가장 최근의 좋은 계획 1개 (뛰면 탈 수도 있으니까)
    upcoming: 오늘 앞으로 나갈 수 있는 좋은 계획 전부, 막차까지 (빠른 순)
    """
    combos = make_combos(line5, gyeongui, pace)

    past = pick_good([c for c in combos if c["leave"] < now])
    upcoming = pick_good([c for c in combos if c["leave"] >= now])

    return {
        "past": to_json(past[-1], now, True) if past else None,   # 지난 것 중 가장 최근
        "upcoming": [to_json(c, now, False) for c in upcoming],
    }
