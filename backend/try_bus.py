# 버스 API 시험용 스크립트 (사이트와 별개)
#
# 정류장에 곧 오는 버스를 네 노선 합쳐서 빠른 순서로 보여 준다. 그 뒤에 오는 버스는 위치로 추정한다.
#   uv run python try_bus.py          ← 이수역·과천지식정보타운 양방향
#   uv run python try_bus.py 이수역   ← 이름에 "이수역"이 든 정류장만
# 부르는 횟수: 정류장마다 도착정보 1번 + 노선마다 위치 1번 (첫차·막차는 하루에 한 번만 받아 파일에 둔다)

import sys
from datetime import datetime, timedelta

import bus_api
import config


def later_buses(route: str, positions: list[dict], arrivals: list[dict], now: datetime, turn: int) -> list[dict]:
    """도착정보(다음 2대)보다 뒤에 오는 버스의 도착을 추정한다.

    2번째 버스가 "10정류장 전, 900초 뒤"라면 한 정류장에 90초꼴이다.
    그보다 5정류장 뒤에 있는 버스는 900 + 5 × 90 = 1350초 뒤로 본다.
    위치에 나온 버스만 다룬다. 언제 떠날지 모르는 버스는 지어내지 않고 "sec"을 None으로 둔다.
    - 첫 정류장(차고지)에 있는 버스는 아예 뺀다.
    - 회차 지점(turn)을 지나야 오는 버스: 540번은 회차 지점에서 13분 넘게 쉬기도 했다.
    - 너무 먼 버스(BUS_GUESS_MAX_MIN 넘게)
    """
    known = [a for a in arrivals if a["route"] == route]
    if len(known) < 2:
        return []
    second = max(known, key=lambda a: a["sec"])
    if second["left"] < 1:
        return []
    second_seq = second["seq"] - second["left"]
    pace = second["sec"] / second["left"]
    found = []
    for row in positions:
        bus = bus_api.read_bus(route, row, now)
        if 1 < bus["seq"] < second_seq and bus["vehicle"] not in {a["vehicle"] for a in known}:
            behind = second_seq - bus["seq"]
            sec = round(second["sec"] + behind * pace)
            unknown = bus["seq"] <= turn < second["seq"] or sec > config.BUS_GUESS_MAX_MIN * 60
            found.append({"route": route, "vehicle": bus["vehicle"], "sec": None if unknown else sec, "left": second["left"] + behind})
    return sorted(found, key=lambda x: x["left"])


def service_hours(route: str) -> str:
    """첫차·막차·배차간격. 우리 정류장이 아니라 차고지와 회차 지점에서 떠나는 시각이다."""
    raw = bus_api.route_info(route)["raw"]
    if config.BUS_ROUTES[route]["area"] == "서울":   # 예) "20261226041000" → "04:10"
        first, last = (f"{raw[k][8:10]}:{raw[k][10:12]}" for k in ("firstBusTm", "lastBusTm"))
        return f"{raw['stStationNm']} 출발 {first}~{last}, 배차 {raw['term']}분 (오늘)"
    return (f"{raw['startStationName']} 출발 {raw['upFirstTime']}~{raw['upLastTime']}, "
            f"{raw['endStationName']} 출발 {raw['downFirstTime']}~{raw['downLastTime']}, "
            f"배차 평일 {raw['peekAlloc']}~{raw['nPeekAlloc']}분, 토 {raw['satPeekAlloc']}~{raw['satNPeekAlloc']}분, "
            f"일 {raw['sunPeekAlloc']}~{raw['sunNPeekAlloc']}분")


def main() -> None:
    word = sys.argv[1] if len(sys.argv) > 1 else ""
    stops = [s for s in config.BUS_STOPS if word in s["name"]]
    if not stops:
        raise SystemExit("config.py의 BUS_STOPS에 그런 정류장이 없습니다: " + word)
    before = bus_api.calls_today()
    try:
        for route in config.BUS_ROUTES:
            bus_api.stop_seqs(route, bus_api.route_info(route)["stops"])   # 정류장 번호와 방향이 맞는지 확인
            print(f"{route:5} {service_hours(route)}")
        positions = {route: bus_api.positions(route) for route in config.BUS_ROUTES}
        for s in stops:
            now = datetime.now(bus_api.KST)
            soon = bus_api.arrivals(s["id"])
            later = [x for route in config.BUS_ROUTES for x in later_buses(route, positions[route], soon, now, bus_api.route_info(route)["turn"])]
            print(f"\n[{s['dir']}] {s['name']} ({s['id']})")
            for x in sorted((x for x in [*soon, *later] if x["sec"] is not None), key=lambda x: x["sec"]):
                mark = " (위치로 추정)" if x in later else ""
                print(f"  {now + timedelta(seconds=x['sec']):%H:%M} {x['route']:5} {x['sec'] // 60:3}분 뒤, {x['left']}정류장 전{mark}")
            print(f"  그 뒤에 {sum(x['sec'] is None for x in later)}대가 더 다니지만, 회차 지점에서 쉬거나 멀어서 시각을 알 수 없음")
    except bus_api.BusError as e:
        raise SystemExit(f"버스 API 오류: {e}")
    after = bus_api.calls_today()
    print("\n이번에 부른 횟수:", {k: n - before.get(k, 0) for k, n in after.items() if n != before.get(k, 0)})
    print("오늘 합계:", after, "· API마다 공식 한도 1,000번")


if __name__ == "__main__":
    main()
