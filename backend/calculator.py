# "나가야 할 시각" 목록을 계산하는 규칙만 모아 둔 파일.
# API를 부르지 않고, 경로 정보와 도착 시각만 받아서 계산하므로 테스트하기 쉽다.
# 노선과 역 이름도, 지하철인지 버스인지도 여기서 모른다. 이름은 routes.py에 있다.
# "열차"라고 적었지만 버스도 같은 모양으로 들어온다. 다른 점은 하나, 먼 버스는 시각을 모를 수 있다는 것이다 (make_open)

from bisect import bisect_left, bisect_right
from datetime import datetime, timedelta

import config
import timetable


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
    """계산할 수 있는 모양의 경로인지 확인한다. 환승은 세 번까지, 버스가 있으면 한 번까지다."""
    legs, transfers = len(route["legs"]), len(route["transfers"])
    most = 1 if has_bus(route) else config.MAX_TRANSFERS
    if not 0 <= transfers <= most or legs != transfers + 1:
        raise ValueError(f"환승이 {most}번까지인 경로만 계산할 수 있습니다. 받은 경로: 구간 {legs}개, 환승 {transfers}개")


def has_bus(route: dict) -> bool:
    """버스를 타는 구간이 있는지. 버스는 내리는 시각이 어림값이라, 지하철끼리 갈아탈 때와 고르는 규칙이 다르다."""
    return any(option.get("kind") == "bus" for leg in route["legs"] for option in leg["options"])


def transfer_range(route: dict, pace: int) -> dict | None:
    """화면 아래 "환승 N분 이하만 보기" 막대의 범위(분).

    예) 갈아타러 걷기가 5분이면 {"min": 5, "max": 12}  (12 = 5 + 기다림 상한 7)
    여러 번 갈아타면 모두 더한다. 예) 걷기 2분, 3분 → {"min": 5, "max": 19}  (19 = 2 + 3 + 7 × 2)
    환승이 없는 경로는 거를 것이 없어서 None.
    """
    check_route(route)
    if not route["transfers"]:
        return None
    transfer_walks = walks(route, pace)[1]
    return {"min": sum(transfer_walks), "max": sum(transfer_walks) + config.MAX_TRANSFER_WAIT_MIN * len(transfer_walks)}


def transfer_level(wait_min: float) -> str:
    """환승역에서 기다리는 시간(분)으로 환승 여유를 세 단계로 나눈다.

    예) 1분 → "촉박", 3분 → "적당", 6분 → "여유"
    """
    if wait_min < config.TIGHT_UNDER_MIN:
        return "촉박"
    if wait_min < config.RELAXED_FROM_MIN:
        return "적당"
    return "여유"


def walks(route: dict, pace: int) -> tuple[int, list[int], timedelta]:
    """(첫 역까지 걷기, 환승마다 갈아타러 걷기, 처음 타는 시각보다 얼마나 먼저 나가는지). 환승이 없으면 빈 목록"""
    check_route(route)
    # walk_fixed: 사용자가 직접 고친 시간. 이미 내 걸음으로 잰 값이라 걸음 속도를 또 적용하지 않는다
    walk_min = route["walk_min"] if route.get("walk_fixed") else walk_minutes(route["walk_min"], pace)
    transfer_walks = [walk_minutes(t["walk_min"], pace) for t in route["transfers"]]
    return walk_min, transfer_walks, timedelta(minutes=walk_min + buffer_min(route))


def buffer_min(route: dict) -> int:
    """처음 타는 곳에서 미리 기다리는 여유(분). 지하철 1분, 버스 2분"""
    return route.get("buffer_min", config.BUFFER_MIN)


def ride_order(train: dict) -> tuple[datetime, datetime]:
    """먼저 오는 것부터. 같은 시각이면 먼저 내리는 것부터"""
    return train["at"], train["alight_at"] or train["at"]


def make_chains(route: dict, trains: list[list[dict]], pace: int) -> tuple[list[dict], list[dict]]:
    """지하철끼리 갈아타는 경로의 계획 (환승 1~3번). (환승마다 7분 이하로 기다리는 계획들, 가장 덜 기다리는 계획들)

    route, trains, pace: make_combos와 같다. 이미 떠난 열차로 갈아타는 계획은 만들지 않는다

    [첫 번째 목록] 고르는 순서가 중요하다
    1) 환승마다 기다림이 7분 이하인 것만 남긴다
    2) 첫 열차가 같으면 가장 일찍 도착하는 것. 도착이 같으면 가장 촉박한 환승이 덜 촉박한 것
       예) 09:01 일반은 09:53 도착, 09:03 급행은 09:36 도착 → 급행
    3) 더 늦은 첫 열차로도 같은 마지막 열차를 탈 수 있으면 뺀다 → 가장 늦게 나가도 되는 것만 남는다
    [두 번째 목록] 첫 열차마다 기다림의 합이 가장 짧은 것 (3은 똑같다). 7분 이하인 계획이 하나도 없을 때만 쓴다

    마지막 구간부터 거꾸로, 열차마다 "이 열차를 타면 그다음은 무엇이 가장 좋은지"를 적어 둔다.
    그러면 모든 조합을 만들어 보지 않아도 되어서, 여러 번 갈아타도 빨리 끝난다.
    """
    walk_min, transfer_walks, before = walks(route, pace)
    limit = timedelta(minutes=config.MAX_TRANSFER_WAIT_MIN)

    # 열차 뒤에 이어질 길 하나 = {"arrive": 마지막 역 도착, "tight": 가장 짧은 기다림, "total": 기다림의 합, "rides": 탄 열차들}
    def join(train: dict, wait: timedelta, rest: dict) -> dict:
        return {"arrive": rest["arrive"], "tight": min(wait, rest["tight"]), "total": wait + rest["total"],
                "waits": [wait, *rest["waits"]], "rides": [train, *rest["rides"]]}

    good, short = [], []   # 뒤 구간의 열차마다 (타는 시각, 그 열차부터의 가장 좋은 길). 타는 시각 순서
    for i in range(len(trains) - 1, -1, -1):
        ordered = sorted((x for x in trains[i] if i == 0 or not x["gone"]), key=ride_order)
        if i == len(trains) - 1:
            good = short = [(x["at"], {"arrive": x["alight_at"] or x["at"], "tight": timedelta.max, "total": timedelta(),
                                       "waits": [], "rides": [x]}) for x in ordered]
            continue
        # least[k] = k번째 열차부터 뒤에서 기다림의 합이 가장 짧아지는 것. 뒤에서부터 채워 두면 한 번에 찾는다
        least = []
        for at, rest in reversed(short):
            here = (at + rest["total"], rest["arrive"])
            least.append((here, at, rest) if not least or here <= least[-1][0] else least[-1])
        least.reverse()
        good_at, short_at = [at for at, _ in good], [at for at, _ in short]
        next_good, next_short = [], []
        for train in ordered:
            ready = train["alight_at"] + timedelta(minutes=transfer_walks[i])   # 갈아타는 곳에 닿는 시각
            best = None
            for at, rest in good[bisect_left(good_at, ready):]:
                if at - ready > limit:
                    break
                key = (rest["arrive"], -min(at - ready, rest["tight"]))
                if best is None or key < best[0]:
                    best = key, at - ready, rest
            if best:
                next_good.append((train["at"], join(train, *best[1:])))
            k = bisect_left(short_at, ready)
            if k < len(short):
                _, at, rest = least[k]
                next_short.append((train["at"], join(train, at - ready, rest)))
        good, short = next_good, next_short

    # 같은 시각에 첫 열차가 두 대 오면 그중 좋은 것 하나만
    first_best = {}
    for at, x in good:
        if at not in first_best or (x["arrive"], -x["tight"]) < (first_best[at]["arrive"], -first_best[at]["tight"]):
            first_best[at] = x
    def keep(pairs, wait_limit) -> list:
        latest = latest_first(trains, transfer_walks, wait_limit)
        return [(at, x) for at, x in pairs if latest[id(x["rides"][-1])] == at]

    def plan(pair) -> dict:
        at, x = pair
        return {"leave": at - before, "start": at - before, "walk_min": walk_min, "transfer_walks": transfer_walks,
                "rides": x["rides"], "waits": x["waits"], "wait": x["total"],
                "slower": [slower_json(x["rides"][i], transfer_walks[i], x["rides"][i + 1], trains[i + 1])
                           for i in range(len(transfer_walks))]}
    return [plan(x) for x in keep(first_best.items(), limit)], [plan(x) for x in keep(short, None)]


def latest_first(trains: list[list[dict]], transfer_walks: list[int], limit: timedelta | None) -> dict[int, datetime]:
    """마지막 구간의 열차마다, 그 열차를 탈 수 있는 가장 늦은 첫 열차의 시각. limit = 환승마다 기다림의 상한 (없으면 None)

    첫 구간부터 차례로 "여기까지 올 수 있는 가장 늦은 첫 열차"를 이어 간다. 예) {마지막 열차: 09:06}
    """
    latest = {id(x): x["at"] for x in trains[0]}
    for before, after, walk_min in zip(trains, trains[1:], transfer_walks):
        # 갈아타는 곳에 닿는 순서대로 (닿는 시각, 가장 늦은 첫 열차)
        arrived = sorted((x["alight_at"] + timedelta(minutes=walk_min), latest[id(x)]) for x in before if id(x) in latest)
        ready_at = [ready for ready, _ in arrived]
        latest = {}
        for x in after:
            start = 0 if limit is None else bisect_left(ready_at, x["at"] - limit)
            ok = [first for _, first in arrived[start:bisect_right(ready_at, x["at"])]]
            if ok and not x["gone"]:
                latest[id(x)] = max(ok)
    return latest


def slower_json(before: dict, walk_min: int, chosen: dict, trains: list[dict]) -> dict | None:
    """갈아타는 곳에 먼저 오지만 더 늦게 도착하는 열차들. 모르고 먼저 온 열차를 타지 않게 알려 준다. 없으면 None

    예) {"board_at": ["09:01"], "late_min": 17} → 09:01 열차는 먼저 와도 17분 늦게 도착한다
    """
    ready = before["alight_at"] + timedelta(minutes=walk_min)
    slow = sorted((x for x in trains if not x["gone"] and ready <= x["at"] < chosen["at"]
                   and x["alight_at"] and x["alight_at"] - chosen["alight_at"] >= timedelta(minutes=1)), key=ride_order)
    if not slow:
        return None
    late = min(x["alight_at"] for x in slow) - chosen["alight_at"]
    return {"board_at": [x["at"].strftime("%H:%M") for x in slow], "late_min": int(late.total_seconds() // 60)}


def make_combos(route: dict, trains: list[list[dict]], pace: int) -> list[dict]:
    """버스가 있는 경로의 계획 (환승 한 번). 지하철끼리는 make_chains가 한다.

    두 번째 열차마다 '환승역에서 가장 덜 기다리는 첫 번째 열차'를 짝지어 조합(출발 계획)을 만든다.

    route:  routes.py의 경로 하나
    trains: 구간마다 "타는 역에 오는 열차 목록". 구간 순서와 같다. 이미 지난 열차도 들어 있다
            예) [[첫 구간 열차들], [두 번째 구간 열차들]]
            열차 하나 = {"at": 타는 역 시각, "alight_at": 내리는 역 시각, "train_no": ...,
                         "option": 구간의 options 중 몇 번째인지 (없으면 0), ...}
    pace:   걸음 속도 (walk_minutes 설명 참고)
    """
    walk_min, [transfer_walk_min], before = walks(route, pace)   # 계산할 수 있는 모양인지도 여기서 확인한다
    transfer = timedelta(minutes=transfer_walk_min)
    first_trains, second_trains = trains

    combos = []
    for second in sorted(second_trains, key=ride_order):
        if second["gone"]:   # 갈아탈 열차가 이미 떠났으면, 뛰어도 탈 수 없는 계획이다
            continue
        must_arrive = second["at"] - transfer          # 첫 열차가 환승역에 이 시각까지 와야 환승이 된다
        ok_trains = [x for x in first_trains if x["alight_at"] <= must_arrive]
        if not ok_trains:
            continue
        # 마감에 맞는 것 중 가장 늦게 타는 것 → 가장 늦게 나가도 된다. 같은 시각에 두 대가 오면 먼저 내리는 것
        first = max(ok_trains, key=lambda x: (x["at"], -x["alight_at"].timestamp()))
        arrive = first["alight_at"]                    # 첫 열차가 환승역에 도착
        combos.append({
            "leave": first["at"] - before,             # 나갈 시각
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


def make_single(route: dict, trains: list[dict], pace: int) -> list[dict]:
    """갈아타지 않는 경로의 계획. 열차 한 대가 계획 하나다. 이미 떠난 열차는 뺀다.

    예) 장한평 14:18 열차, 역까지 4분, 여유 1분 → 14:13에 나감
    """
    walk_min, _, before = walks(route, pace)
    return [{"leave": train["at"] - before, "start": train["at"] - before, "first": train, "walk_min": walk_min}
            for train in trains if not train["gone"]]


def single_json(c: dict, route: dict, now: datetime, is_past: bool) -> dict:
    """갈아타지 않는 계획 하나를 화면에 보내는 모양으로. 환승이 없어서 등급과 환승 시간은 None, transfers는 빈 목록이다."""
    return {
        "leave_at": c["leave"].strftime("%H:%M"),
        "leave_in_min": int((c["leave"] - now).total_seconds() // 60),
        "is_past": is_past,
        "level": None,
        "buffer_min": buffer_min(route),
        "walk_to_station_min": c["walk_min"],
        "total_walk_min": c["walk_min"],
        "total_transfer_min": None,
        "legs": [leg_json(route["legs"][0], c["first"])],
        "transfers": [],
    }


def make_open(now: datetime, route: dict, trains: list[list[dict]], combos: list[dict], pace: int,
              known_until: tuple) -> list[dict]:
    """버스가 언제 올지 아직 모르는 계획들. 버스 시각은 지어내지 않고 비워 둔다.

    known_until: 구간마다 "언제까지 오는 것을 다 아는지". 끝까지 다 알면(지하철) None

    1) 두 번째가 버스: 지하철은 시각을 아니까 나갈 시각이 나온다. 버스만 모른다
       예) 10:32에 정류장에 닿는데 버스는 10:20까지만 안다 → "약 3분마다"
    2) 첫 번째가 버스: 나갈 시각을 모른다. 대신 두 번째 열차를 타려면 버스를 언제까지 타야 하는지 거꾸로 센다
       예) 10:45 열차 − 갈아타러 걷기 4분 − 가장 오래 걸리는 버스 29분 → 10:12까지
    """
    first_trains, second_trains = trains
    first_until, second_until = known_until
    walk_min, [transfer_walk_min], before = walks(route, pace)
    transfer, limit = timedelta(minutes=transfer_walk_min), timedelta(minutes=config.MAX_TRANSFER_WAIT_MIN)
    base = {"walk_min": walk_min, "transfer_walk_min": transfer_walk_min, "wait": None}
    result = []
    if second_until is not None:
        for first in first_trains:
            ready = first["alight_at"] + transfer   # 정류장에 닿는 시각
            soon = any(ready <= x["at"] <= ready + limit for x in second_trains)   # 아는 버스를 타면 된다
            if first["gone"] or ready <= second_until or soon:
                continue
            result.append({**base, "leave": first["at"] - before, "start": first["at"] - before, "ready": ready,
                           "first": first, "second": None, "arrive": first["alight_at"]})
    elif first_until is not None:
        used = {id(c["second"]) for c in combos if c["wait"] <= limit}
        longest = timedelta(minutes=max(option["ride_min"] for option in route["legs"][0]["options"]))
        for second in second_trains:
            board_by = second["at"] - transfer - longest
            if second["gone"] or id(second) in used or board_by <= first_until or board_by - before < now:
                continue
            result.append({**base, "leave": None, "start": board_by - before, "ready": board_by,
                           "first": None, "second": second, "arrive": None})
    return result


def usual_wait(leg: dict, ready: datetime) -> dict | None:
    """기록으로 알아낸 "평소" 모습. 시각을 모르는 버스에 쓴다. 아직 자료가 없어서 지금은 항상 None이다.

    나중에 routes.py의 usual에 둘 중 하나를 적으면, 환승 시간과 등급이 저절로 붙는다.
        {"times": ["10:21", "10:33"]}  날마다 비슷한 시각에 올 때 → 정류장에 닿은 뒤 처음 오는 시각까지 기다린다
        {"wait_min": 2}                시각은 들쭉날쭉할 때 → 보통 기다리는 시간
    예) 10:28에 닿음 → {"at": 10:33, "wait": 5분} 또는 {"at": None, "wait": 2분}
    """
    usual = leg.get("usual")
    if not usual:
        return None
    if "wait_min" in usual:
        return {"at": None, "wait": timedelta(minutes=usual["wait_min"])}
    times = [datetime.combine(ready.date(), datetime.strptime(x, "%H:%M").time(), ready.tzinfo) for x in usual["times"]]
    later = [x for x in times if x >= ready]
    return {"at": min(later), "wait": min(later) - ready} if later else None


def every_json(leg: dict, when: datetime) -> dict:
    """시각을 모르는 버스 대신 보여 줄 "약 N분마다".

    check_hours = 첫차 전이거나 막차 뒤일 수 있는 시간이면 True → "약 N분마다" 대신 "버스 운행 확인 필요"
    """
    every, day = leg["every"], timetable.service_day(when)
    rest = day.weekday() == 5 or timetable.is_holiday(day)
    start, end = every["hours"]
    return {
        "every_min": every["holiday_min"] if rest else every["weekday_min"],
        "check_hours": not start <= when.strftime("%H:%M") <= end,
        "lines": [{"line": option["line"], "every_min": option["every_min"]} for option in leg["options"]],
    }


def pick_good(combos: list[dict]) -> list[dict]:
    """환승역 기다림이 7분(MAX_TRANSFER_WAIT_MIN) 이하인 조합만 남긴다.
    하나도 없으면 기다림이 가장 짧은 조합 하나를 남긴다.
    """
    max_wait = timedelta(minutes=config.MAX_TRANSFER_WAIT_MIN)
    good = [c for c in combos if c["wait"] <= max_wait]
    if good or not combos:
        return good
    return [min(combos, key=lambda c: (c["wait"], c["leave"]))]


def leg_json(leg: dict, train: dict) -> dict:
    """타는 구간 하나를 화면에 보내기 좋은 모양으로 바꾼다. 역과 노선 이름은 고른 탈 것의 정보를 그대로 옮긴다."""
    option = leg["options"][train.get("option", 0)]
    alight_at = train["alight_at"]
    return {
        "kind": option.get("kind"),           # subway 지하철 / bus 버스
        "line": option["line"],
        "line_short": option["line_short"],
        "icon": option["icon"],
        "board": option["board"],
        "alight": option["alight"],
        "board_at": train["at"].strftime("%H:%M"),
        "alight_at": alight_at.strftime("%H:%M") if alight_at else None,   # 이동 시간을 모르면 None
        "alight_estimated": train.get("alight_estimated", False),   # 내리는 시각이 어림한 값인지 (버스)
        "train_no": train["train_no"],        # 열차 번호 또는 버스 차량 번호
        "status": train["status"],            # live 실시간 / timetable 시간표 / unknown 확인 안 됨
        "delay_min": train["delay_min"],      # 시간표보다 늦은 분 (모르면 None)
        "station": train["station"],          # 열차가 지금 있는 역 (모르면 None)
        "stops_away": train["stops_away"],    # 타는 역까지 남은 정거장 수 (모르면 None)
    }


def open_leg_json(leg: dict, when: datetime, **more) -> dict:
    """언제 올지 모르는 구간. 어느 노선이 올지도 몰라서 line은 None이고, 대신 every에 모든 노선이 있다."""
    option = leg["options"][0]
    return {
        "kind": option.get("kind"), "line": None, "line_short": None, "icon": option["icon"],
        "board": option["board"], "alight": option["alight"],
        "board_at": None, "alight_at": None, "alight_estimated": False,
        "train_no": None, "status": "every", "delay_min": None, "station": None, "stops_away": None,
        "every": every_json(leg, when), **more,
    }


def chain_json(c: dict, route: dict, now: datetime, is_past: bool) -> dict:
    """지하철끼리 갈아타는 계획(make_chains) 하나를 화면에 보내기 좋은 모양으로 바꾼다. 모양은 to_json과 같다."""
    transfers = []
    for info, walk_min, wait, slower in zip(route["transfers"], c["transfer_walks"], c["waits"], c["slower"]):
        wait_min = int(wait.total_seconds() // 60)   # 초는 버린다 (to_json 설명 참고)
        transfers.append({
            "station": info["station"], "walk_min": walk_min, "wait_min": wait_min, "transfer_min": walk_min + wait_min,
            "wait_kind": "known", "level": transfer_level(wait.total_seconds() / 60), "slower": slower,
        })
    total_walk = c["walk_min"] + sum(c["transfer_walks"])
    return {
        "leave_at": c["leave"].strftime("%H:%M"),
        "leave_in_min": int((c["leave"] - now).total_seconds() // 60),
        "is_past": is_past,
        "level": transfer_level(min(c["waits"]).total_seconds() / 60),   # 가장 촉박한 환승을 따른다
        "buffer_min": buffer_min(route),
        "walk_to_station_min": c["walk_min"],
        "total_walk_min": total_walk,
        "total_transfer_min": sum(t["transfer_min"] for t in transfers),
        "legs": [leg_json(leg, train) for leg, train in zip(route["legs"], c["rides"])],
        "transfers": transfers,
    }


def to_json(c: dict, route: dict, now: datetime, is_past: bool) -> dict:
    """버스가 있는 경로의 조합 하나를 화면에 보내기 좋은 모양(글자·숫자)으로 바꾼다."""
    first_leg, second_leg = route["legs"]
    wait, kind, usual_at = c["wait"], "known", None
    if c["second"] is None:
        # 버스 시각을 모른다. 기록으로 알아낸 평소 모습이 있으면 그것으로, 없으면 비워 둔다
        usual = usual_wait(second_leg, c["ready"])
        kind = "usual" if usual else "every"
        if usual:
            wait, usual_at = usual["wait"], usual["at"]
    elif c["first"] is None:
        kind = "every"
    elif c["first"].get("alight_estimated"):
        kind = "estimated"
    # 환승역에서 기다리는 시간. 초는 버린다. 예) 4분 40초 → 4분
    # 반올림하면 "5분"인데 등급은 "적당"(5분 미만)이 되어 기준과 안 맞아 보인다
    wait_min = None if wait is None else int(wait.total_seconds() // 60)
    # 환승 = 먼저 탄 열차가 환승역에 도착한 때부터 다음 열차가 환승역에 올 때까지 (갈아타러 걷기 + 기다림)
    # 화면에 보이는 두 숫자를 더해서, 합이 항상 맞게 한다
    transfer_min = None if wait is None else c["transfer_walk_min"] + wait_min
    return {
        "leave_at": c["leave"].strftime("%H:%M") if c["leave"] else None,   # 처음 타는 버스의 시각을 모르면 None
        "leave_in_min": int((c["leave"] - now).total_seconds() // 60) if c["leave"] else None,  # 몇 분 뒤 (지났으면 음수)
        "is_past": is_past,
        # 등급은 갈아탈 것의 시각을 알 때만 붙인다. 어림한 도착 시각(estimated)은 이미 넉넉히 잡은 값이라 붙이지 않는다
        "level": transfer_level(wait.total_seconds() / 60) if kind in ("known", "usual") else None,
        "buffer_min": buffer_min(route),           # 여유 = 처음 타는 곳에서 기다리는 시간
        "walk_to_station_min": c["walk_min"],
        "total_walk_min": c["walk_min"] + c["transfer_walk_min"],   # 이 계획에서 걷는 시간 전부
        "total_transfer_min": transfer_min,        # 환승 시간 전부 (버스가 있으면 환승이 한 번이라 아래와 같다). 모르면 None
        "legs": [
            leg_json(first_leg, c["first"]) if c["first"]
            else open_leg_json(first_leg, c["ready"], board_by=c["ready"].strftime("%H:%M")),   # 이 시각까지 타면 된다
            leg_json(second_leg, c["second"]) if c["second"]
            else open_leg_json(second_leg, c["ready"], usual_at=usual_at.strftime("%H:%M") if usual_at else None),
        ],
        "transfers": [{
            "station": route["transfers"][0]["station"],
            "walk_min": c["transfer_walk_min"],
            "wait_min": wait_min,
            "transfer_min": transfer_min,
            "wait_kind": kind,   # known 시각을 앎 / estimated 내리는 시각을 어림함 / every 모름 / usual 평소 기록
        }],
    }


def build_plans(now: datetime, route: dict, trains: list[list[dict]], pace: int = config.PACE_NORMAL,
                known_until: tuple = (None, None)) -> dict:
    """화면에 보여 줄 출발 계획 목록을 만든다.

    past:     이미 지나간 시각 중 가장 최근의 좋은 계획 1개 (뛰면 탈 수도 있으니까)
    upcoming: 오늘 앞으로 나갈 수 있는 좋은 계획 전부, 막차까지 (빠른 순)
    known_until: make_open 설명 참고. 지하철만 타는 경로는 주지 않아도 된다
    """
    check_route(route)
    order = lambda c: c["start"]   # 나갈 시각. 모르면 "늦어도 이때는 나가야 하는 시각"
    if not route["transfers"]:
        plans = sorted(make_single(route, trains[0], pace), key=order)
        past = [c for c in plans if c["leave"] < now]
        return {"past": single_json(past[-1], route, now, True) if past else None,
                "upcoming": [single_json(c, route, now, False) for c in plans if c["leave"] >= now]}

    if not has_bus(route):
        good, short = make_chains(route, trains, pace)
        def choose(ok) -> list[dict]:   # 7분 이하인 계획들. 하나도 없으면 가장 덜 기다리는 계획 하나
            return [c for c in good if ok(c)] or sorted((c for c in short if ok(c)), key=lambda c: (c["wait"], c["leave"]))[:1]
        past, upcoming = choose(lambda c: c["leave"] < now), choose(lambda c: c["leave"] >= now)
        return {"past": chain_json(max(past, key=order), route, now, True) if past else None,
                "upcoming": [chain_json(c, route, now, False) for c in sorted(upcoming, key=order)]}

    combos = make_combos(route, trains, pace)
    opened = make_open(now, route, trains, combos, pace, known_until)
    # 버스를 모르는 계획으로 보여 줄 지하철은, 한참 뒤의 아는 버스와 짝지은 계획으로 또 보여 주지 않는다
    shown = {id(c["first"] or c["second"]) for c in opened}
    combos = [{**c, "start": c["leave"]} for c in combos if not {id(c["first"]), id(c["second"])} & shown]

    past = pick_good([c for c in combos if c["leave"] < now]) + [c for c in opened if c["start"] < now]
    upcoming = pick_good([c for c in combos if c["leave"] >= now]) + [c for c in opened if c["start"] >= now]

    return {
        "past": to_json(max(past, key=order), route, now, True) if past else None,   # 지난 것 중 가장 최근
        "upcoming": [to_json(c, route, now, False) for c in sorted(upcoming, key=order)],
    }
