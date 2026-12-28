# 지하철끼리 두 번, 세 번 갈아타는 계산(calculator.make_chains) 테스트. 작은 가짜 시간표만 쓴다.

import random
from datetime import datetime, timedelta
from itertools import product
from zoneinfo import ZoneInfo

import pytest

import calculator

START = datetime(2026, 12, 28, 9, 0, tzinfo=ZoneInfo("Asia/Seoul"))
LIMIT = timedelta(minutes=7)


def m(minutes: float) -> datetime:
    """09:00에서 몇 분 뒤. 예) m(5.5) → 09:05:30"""
    return START + timedelta(minutes=minutes)


def train(at: float, alight: float, name="", gone=False, status="live") -> dict:
    return {"at": m(at), "alight_at": m(alight), "train_no": name or f"{at}", "status": status,
            "delay_min": None, "station": None, "stops_away": None, "gone": gone}


def make_route(*transfer_walks, kind="subway") -> dict:
    """역 이름은 0역, 1역, 2역 … 순서. 첫 역까지 걷기 4분"""
    legs = [{"options": [{"kind": kind, "line": f"{i}호선", "line_short": f"{i}", "icon": "", "board": f"{i}역", "alight": f"{i + 1}역"}]}
            for i in range(len(transfer_walks) + 1)]
    return {"walk_min": 4, "legs": legs,
            "transfers": [{"station": f"{i + 1}역", "walk_min": w} for i, w in enumerate(transfer_walks)]}


def plans(route, *trains, now=-60, pace=10):
    return calculator.build_plans(m(now), route, list(trains), pace)


def numbers(plan) -> list[str]:
    return [leg["train_no"] for leg in plan["legs"]]


# ── 모든 조합을 다 따져 본 답과 비교
def every_answer(now, transfer_walks, trains):
    """규칙을 글로 적힌 순서 그대로, 모든 조합을 만들어서 따른다. 느리지만 틀리기 어렵다."""
    chains = []
    for rides in product(*trains):
        waits = [b["at"] - a["alight_at"] - timedelta(minutes=w) for a, b, w in zip(rides, rides[1:], transfer_walks)]
        if min(waits) >= timedelta(0) and not any(x["gone"] for x in rides[1:]):
            chains.append((rides, waits))
    good = [c for c in chains if max(c[1]) <= LIMIT]                                       # 1) 환승마다 7분 이하
    picked = []
    for first in trains[0]:
        mine = [c for c in good if c[0][0] is first]                                       # 2) 가장 일찍 도착, 덜 촉박한 것
        if mine:
            picked.append(min(mine, key=lambda c: (c[0][-1]["alight_at"], -min(c[1]))))
    def latest(part, everything):                                                          # 3) 더 늦게 나가도 같은 마지막 열차를 타면 뺀다
        return [c for c in part if not any(d[0][-1] is c[0][-1] and d[0][0]["at"] > c[0][0]["at"] for d in everything)]
    picked = latest(picked, good)
    shortest = []                                                                          # 7분 이하가 없을 때: 기다림의 합이 가장 짧은 것
    for first in trains[0]:
        mine = [c for c in chains if c[0][0] is first]
        if mine:
            shortest.append(min(mine, key=lambda c: (sum(c[1], timedelta()), c[0][-1]["alight_at"])))
    shortest = latest(shortest, chains)

    def show(part_good, part_all):
        if part_good:
            return sorted((c[0][0]["at"], c[0][-1]["alight_at"], min(c[1])) for c in part_good)
        return min((sum(c[1], timedelta()) for c in part_all), default=None)   # 하나만
    before = timedelta(minutes=5)
    split = lambda cs, past: [c for c in cs if (c[0][0]["at"] - before < now) is past]
    return show(split(picked, True), split(shortest, True)), show(split(picked, False), split(shortest, False))


@pytest.mark.parametrize("transfers", [1, 2, 3])
def test_same_as_trying_everything(transfers):
    pick = random.Random(transfers)   # 숫자를 정해 두면 언제 돌려도 같은 시간표가 나온다
    seen_good = seen_long = 0
    for _ in range(400):
        transfer_walks = [pick.randint(1, 5) for _ in range(transfers)]
        gap = pick.choice([4, 8, 20])   # 열차가 자주 오는 때와 드문 때
        trains = []
        for i in range(transfers + 1):
            ats = sorted({round(i * 12 + pick.uniform(0, gap * 6), 1) for _ in range(6)})
            # 이동 시간이 열차마다 달라서, 늦게 온 급행이 앞지르기도 한다
            trains.append([train(at, at + pick.choice([5, 9, 10]) + pick.random() / 100, f"{i}-{at}", gone=pick.random() < .15) for at in ats])
        now = m(pick.uniform(-5, gap * 6))
        good, short = calculator.make_chains(make_route(*transfer_walks), trains, 10)
        past_answer, upcoming_answer = every_answer(now, transfer_walks, trains)
        for answer, is_past in ((past_answer, True), (upcoming_answer, False)):
            mine = [c for c in good if (c["leave"] < now) is is_past]
            if isinstance(answer, list):
                seen_good += 1
                assert sorted((c["rides"][0]["at"], c["rides"][-1]["alight_at"], min(c["waits"])) for c in mine) == answer
            else:
                assert mine == []
                rest = [c["wait"] for c in short if (c["leave"] < now) is is_past]
                assert min(rest, default=None) == answer
                seen_long += answer is not None
        shown = calculator.build_plans(now, make_route(*transfer_walks), trains)
        assert len(shown["upcoming"]) == (len(upcoming_answer) if isinstance(upcoming_answer, list) else upcoming_answer is not None)
    assert seen_good > 50 and seen_long > 50   # 두 경우를 모두 충분히 해 보았는지


# ── 규칙 하나씩
def test_leaving_earlier_for_the_same_train_is_not_shown():
    # A로도 B로도 같은 마지막 열차를 탄다 → 늦게 나가도 되는 B만. A가 이미 지났어도 "지난 계획"으로 다시 나오지 않는다
    firsts, last = [train(0, 10, "A"), train(4, 14, "B")], [train(18, 40, "C")]
    r = plans(make_route(3), firsts, last, now=-3)
    assert [numbers(p) for p in r["upcoming"]] == [["B", "C"]] and r["past"] is None


def test_two_transfers():
    route = make_route(3, 2)
    r = plans(route, [train(0, 10, "A")], [train(14, 20, "B")], [train(28, 40, "C")])
    [p] = r["upcoming"]
    # A 09:10 도착 → 3분 걸어 13분, B 14분(기다림 1) → 20분 도착, 2분 걸어 22분, C 28분(기다림 6)
    assert numbers(p) == ["A", "B", "C"] and p["leave_at"] == "08:55" and p["legs"][-1]["alight_at"] == "09:40"
    assert [(t["station"], t["walk_min"], t["wait_min"], t["transfer_min"], t["level"]) for t in p["transfers"]] == [
        ("1역", 3, 1, 4, "촉박"), ("2역", 2, 6, 8, "여유")]
    assert p["level"] == "촉박"   # 전체 등급은 가장 촉박한 환승을 따른다
    assert p["total_transfer_min"] == 12 and p["total_walk_min"] == 4 + 3 + 2
    assert calculator.transfer_range(route, 10) == {"min": 5, "max": 19}


def test_three_transfers_and_pace():
    route = make_route(3, 2, 5)
    trains = [train(0, 10, "A")], [train(14, 20, "B"), train(17, 23, "B2")], [train(25, 30, "C")], [train(37, 50, "D")]
    [p] = plans(route, *trains)["upcoming"]
    assert numbers(p) == ["A", "B", "C", "D"] and len(p["transfers"]) == 3
    # 느린 걸음(12): 환승마다 따로 4분, 2분, 6분. B2는 25분에 닿아 C를 딱 맞게 탈 수 있지만, B(기다림 0분)와 똑같이 촉박하다
    [p] = plans(route, *trains, pace=12)["upcoming"]
    assert [t["walk_min"] for t in p["transfers"]] == [4, 2, 6]
    assert calculator.transfer_range(route, 12) == {"min": 12, "max": 12 + 21}


def test_express_that_arrives_first():
    local, express = train(14, 60, "일반"), train(16, 45, "급행")
    [p] = plans(make_route(3), [train(0, 10, "A")], [local, express])["upcoming"]
    assert numbers(p) == ["A", "급행"]
    assert p["transfers"][0]["slower"] == {"board_at": ["09:14"], "late_min": 15}   # 먼저 온 일반을 타지 않게 알려 준다


def test_seven_minutes_comes_before_arrival():
    # 급행이 먼저 도착하지만 8분을 기다린다 → 7분 이하인 일반을 보여 준다. 계획이 통째로 사라지면 안 된다
    local, express = train(14, 60, "일반"), train(21, 45, "급행")
    [p] = plans(make_route(3), [train(0, 10, "A")], [local, express])["upcoming"]
    assert numbers(p) == ["A", "일반"] and p["transfers"][0]["slower"] is None
    # 두 번째 환승만 길어질 때도 같다. X를 타면 다음에 9분, Y를 타면 다음에 3분을 기다린다
    [p] = plans(make_route(3, 1), [train(0, 10, "A")], [train(14, 20, "X"), train(16, 26, "Y")], [train(30, 40, "C")])["upcoming"]
    assert numbers(p) == ["A", "Y", "C"]


def test_middle_train_makes_the_tightest_transfer_looser():
    # 첫 열차와 마지막 열차는 같다. X는 1분 + 6분, Y는 3분 + 4분, Z는 6분 + 1분 → 가장 촉박한 환승이 3분인 Y
    middle = [train(14, 20, "X"), train(16, 22, "Y"), train(19, 25, "Z")]
    [p] = plans(make_route(3, 1), [train(0, 10, "A")], middle, [train(27, 40, "C")])["upcoming"]
    assert numbers(p) == ["A", "Y", "C"] and p["level"] == "적당"


def test_middle_train_is_late():
    route, first, last = make_route(3, 2), [train(0, 10, "A")], [train(24, 40, "C"), train(29, 45, "C2")]
    on_time = plans(route, first, [train(14, 20, "B")], last)["upcoming"][0]
    late = plans(route, first, [train(18, 24, "B")], last)["upcoming"][0]   # B가 4분 늦음 → C를 놓치고 C2
    assert numbers(on_time) == ["A", "B", "C"] and numbers(late) == ["A", "B", "C2"]


def test_middle_train_that_left_is_not_used():
    route, first, last = make_route(3, 2), [train(0, 10, "A")], [train(24, 40, "C")]
    assert len(plans(route, first, [train(14, 20, "B")], last)["upcoming"]) == 1
    assert plans(route, first, [train(14, 20, "B", gone=True)], last) == {"past": None, "upcoming": []}
    # 첫 열차만 떠났으면 지난 계획으로 남는다 (뛰면 탈 수도 있으니까)
    assert plans(route, [train(0, 10, "A", gone=True)], [train(14, 20, "B")], last, now=1)["past"]["is_past"]


def test_last_trains():
    # 막차 무렵: 마지막 구간의 막차(C)를 탈 수 있는 첫 열차까지만 나온다. 그 뒤의 첫 열차는 집에 못 간다
    firsts = [train(0, 10, "A1"), train(5, 15, "A2"), train(10, 20, "A3")]
    middles = [train(14, 20, "B1"), train(19, 25, "B2"), train(24, 30, "B3")]
    r = plans(make_route(3, 2), firsts, middles, [train(29, 40, "C")])
    assert [numbers(p) for p in r["upcoming"]] == [["A2", "B2", "C"]]
    # 하나도 7분 안에 이어지지 않으면 기다림의 합이 가장 짧은 하나
    r = plans(make_route(3, 2), firsts, middles, [train(50, 60, "C")])
    assert [numbers(p) for p in r["upcoming"]] == [["A3", "B3", "C"]] and r["upcoming"][0]["transfers"][1]["wait_min"] == 18


def test_bus_keeps_the_old_rule():
    # 버스가 내리는 시각은 어림값이라, 먼저 도착하는 버스가 아니라 먼저 오는 버스를 탄다
    route, first = make_route(3), [train(0, 10, "A")]
    route["legs"][1]["options"][0]["kind"] = "bus"
    [p] = plans(route, first, [train(14, 60, "먼저 옴"), train(16, 45, "먼저 도착")])["upcoming"]
    assert numbers(p) == ["A", "먼저 옴"]
    with pytest.raises(ValueError, match="1번까지"):
        calculator.check_route(make_route(3, 2, kind="bus"))
