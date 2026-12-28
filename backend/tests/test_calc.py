# 계산 규칙(calculator.py)이 맞게 동작하는지 확인하는 테스트.
# 실행(backend 폴더에서): uv run pytest   (API를 부르지 않으니 키가 없어도 된다)

from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

import pytest

import calculator
from calculator import transfer_level, transfer_range, walk_minutes

KST = ZoneInfo("Asia/Seoul")


def t(hhmm: str) -> datetime:
    """ "22:34" → 오늘 22:34 (테스트용 시각 만들기) """
    h, m = map(int, hhmm.split(":"))
    return datetime(2026, 12, 16, h, m, tzinfo=KST)


def g(hhmm: str) -> dict:
    """열차 하나 (테스트용). 열차 번호는 시각으로 만든다. 예) "22:34" → "T2234" """
    return {"at": t(hhmm), "alight_at": None, "station": "마역", "stops_away": 2, "train_no": "T" + hhmm.replace(":", ""),
            "status": "live", "delay_min": None, "gone": False}


# 가짜 경로. 계산은 노선과 역 이름을 몰라도 되므로, 이름은 아무거나 써도 결과가 같다
ROUTE = {
    "id": "test", "from": "가역", "to": "다역", "walk_min": 4,
    "legs": [
        {"options": [{"line": "1번 노선", "line_short": "1번", "icon": "A", "board": "가역", "alight": "나역"}]},
        {"options": [{"line": "2번 노선", "line_short": "2번", "icon": "B", "board": "나역", "alight": "다역"}]},
    ],
    "transfers": [{"station": "나역", "walk_min": 5}],
}


def build_plans(now, first_times, second_trains, *pace):
    """첫 구간은 시각만 적어도 되게 해 주는 도우미 (나역까지는 6분). 진짜 계산은 calculator.build_plans가 한다."""
    first_trains = [{**g("00:00"), "at": at, "alight_at": at + timedelta(minutes=6)} for at in first_times]
    return calculator.build_plans(now, ROUTE, [first_trains, second_trains], *pace)


# 첫 구간 시간표 예시 (보기 쉽게 정각 분으로)
FIRST = [t("22:04"), t("22:10"), t("22:17"), t("22:22"), t("22:30"), t("22:36"), t("22:43")]


def test_basic():
    # G=22:34 → 첫 열차는 22:23까지 가역에 와야 함 → 22:22 열차, 나역 기다림 1분 → 22:17에 나가기
    r = build_plans(t("22:00"), FIRST, [g("22:34")])
    first = r["upcoming"][0]
    assert first["leave_at"] == "22:17" and first["leave_in_min"] == 17, first
    assert first["legs"][0]["board_at"] == "22:22" and first["legs"][0]["alight_at"] == "22:28", first
    assert first["transfers"][0]["wait_min"] == 1 and first["level"] == "촉박", first
    assert first["legs"][1]["train_no"] == "T2234", first


def test_levels():
    assert transfer_level(1) == "촉박"
    assert transfer_level(3) == "적당"
    assert transfer_level(6) == "여유"


def test_list_and_past():
    # 지금 22:20. 두 번째 열차 22:34, 22:45, 22:52
    #   22:34 → 22:22 열차 → 22:17 출발 (이미 지남 → past)
    #   22:45 → 22:30 열차 → 22:25 출발, 기다림 4분 (적당)
    #   22:52 → 22:36 열차 → 22:31 출발, 기다림 5분 (여유)
    r = build_plans(t("22:20"), FIRST, [g("22:34"), g("22:45"), g("22:52")])
    assert r["past"]["leave_at"] == "22:17" and r["past"]["is_past"] is True, r["past"]
    assert r["past"]["leave_in_min"] == -3, r["past"]
    assert [p["leave_at"] for p in r["upcoming"]] == ["22:25", "22:31"], r["upcoming"]
    assert [p["level"] for p in r["upcoming"]] == ["적당", "여유"], r["upcoming"]


def test_long_wait_excluded():
    # 첫 열차가 22:10만 있음
    #   22:23 조합: 22:10 열차 → 기다림 2분 (7분 이하) → 남김
    #   22:30 조합: 22:10 열차 → 기다림 9분 → 같은 첫 열차라 덜 기다리는 22:23 조합만 남음
    r = build_plans(t("22:00"), [t("22:10")], [g("22:23"), g("22:30")])
    assert [p["legs"][1]["board_at"] for p in r["upcoming"]] == ["22:23"], r


def test_all_over_limit_keep_shortest():
    # 7분 이하 조합이 없으면 기다림이 가장 짧은 하나만 보여 준다 (22:35 조합, 14분)
    r = build_plans(t("22:00"), [t("22:10")], [g("22:35"), g("22:40")])
    assert len(r["upcoming"]) == 1 and r["upcoming"][0]["transfers"][0]["wait_min"] == 14, r


def test_shows_plans_after_60min():
    # 60분이 넘게 남은 23:30 출발도 보여 준다
    r = build_plans(t("22:00"), [t("22:22"), t("23:35")], [g("22:34"), g("23:47")])
    assert [p["leave_at"] for p in r["upcoming"]] == ["22:17", "23:30"], r


def test_nothing():
    # 막차 이후 등 열차가 없으면 빈 목록 → 화면 --:--
    r = build_plans(t("22:00"), [], [])
    assert r == {"past": None, "upcoming": []}, r


@pytest.mark.parametrize("pace, to_station, transfer", [
    (8, 3, 4),     # 빠름: 4 × 0.8 = 3.2 → 3분, 5 × 0.8 = 4분
    (10, 4, 5),    # 보통: 그대로
    (12, 5, 6),    # 느림: 4 × 1.2 = 4.8 → 5분, 5 × 1.2 = 6분
])
def test_pace_changes_walks(pace, to_station, transfer):
    assert walk_minutes(4, pace) == to_station and walk_minutes(5, pace) == transfer

    # 22:22 열차를 타는 계획. 역까지 걷기 + 여유 1분만큼 먼저 나간다
    p = build_plans(t("22:00"), [t("22:22")], [g("22:36")], pace)["upcoming"][0]
    assert (p["walk_to_station_min"], p["transfers"][0]["walk_min"]) == (to_station, transfer)
    assert p["total_walk_min"] == to_station + transfer
    assert p["leave_at"] == (t("22:22") - timedelta(minutes=1 + to_station)).strftime("%H:%M")

    # 여유 1분과 열차 이동 6분은 걸음 속도와 상관없다
    assert p["buffer_min"] == 1 and p["legs"][0]["alight_at"] == "22:28"
    # 첫 열차가 나역에 온 22:28부터 22:36까지 8분 = 갈아타러 걷기 + 기다림. 빨리 걸으면 그만큼 더 기다린다
    assert p["total_transfer_min"] == 8 and p["transfers"][0]["wait_min"] == 8 - transfer

    assert transfer_range(ROUTE, pace) == {"min": transfer, "max": transfer + 7}


def test_walk_minutes_rounding():
    assert walk_minutes(5, 5) == 3     # 2.5 → 3 (0.5는 올림)
    assert walk_minutes(5, 13) == 7    # 6.5 → 7
    assert walk_minutes(1, 5) == 1     # 0.5 → 1
    assert walk_minutes(0, 10) == 1    # 아무리 짧아도 1분


def test_normal_pace_same_as_before():
    # 걸음 속도가 생기기 전(도보 4분, 환승 걷기 5분)에 나오던 결과와 같아야 한다
    trains = [g("22:34"), g("22:45"), g("22:52")]
    r = build_plans(t("22:00"), FIRST, trains, 10)
    assert [(p["leave_at"], p["legs"][0]["board_at"], p["transfers"][0]["wait_min"], p["total_transfer_min"], p["level"])
            for p in r["upcoming"]] == [
        ("22:17", "22:22", 1, 6, "촉박"),
        ("22:25", "22:30", 4, 9, "적당"),
        ("22:31", "22:36", 5, 10, "여유"),
    ]
    assert build_plans(t("22:00"), FIRST, trains) == r   # 속도를 주지 않으면 보통


def test_slow_pace_picks_catchable_train():
    # 두 번째 열차 22:33. 22:22 열차를 타면 나역에 22:28 도착
    def plan(pace):
        return build_plans(t("22:00"), FIRST, [g("22:33")], pace)["upcoming"][0]

    # 보통: 5분 걸어서 딱 22:33 → 탈 수 있다 (기다림 0분)
    normal = plan(10)
    assert (normal["legs"][0]["board_at"], normal["transfers"][0]["wait_min"], normal["level"]) == ("22:22", 0, "촉박")

    # 느림: 6분 걸려서 22:34 → 놓친다. 그 앞의 22:17 열차를 골라야 한다
    slow = plan(12)
    assert (slow["legs"][0]["board_at"], slow["transfers"][0]["wait_min"], slow["level"]) == ("22:17", 4, "적당")
    assert slow["total_transfer_min"] == 10 and slow["leave_at"] == "22:11"   # 22:17 − 여유 1분 − 역까지 5분


@pytest.mark.parametrize("minutes, seconds, shown, level, transfer", [
    (1, 59, 1, "촉박", 6),    # 2분이 되기 직전 → 아직 촉박
    (2, 0, 2, "적당", 7),     # 딱 2분 → 적당
    (4, 59, 4, "적당", 9),    # 반올림하면 5분이지만, 초를 버려서 4분 → 등급 "적당"과 맞는다
    (5, 0, 5, "여유", 10),    # 딱 5분 → 여유
])
def test_wait_level_and_transfer(minutes, seconds, shown, level, transfer):
    # 22:22 첫 열차 → 나역 22:28 → 갈아타러 걷기 5분 → 22:33부터 기다림
    train = g("22:33")
    train["at"] += timedelta(minutes=minutes, seconds=seconds)
    p = build_plans(t("22:00"), [t("22:22")], [train])["upcoming"][0]

    [tr] = p["transfers"]
    assert (tr["wait_min"], p["level"], tr["transfer_min"]) == (shown, level, transfer)
    assert tr["walk_min"] + tr["wait_min"] == tr["transfer_min"] == p["total_transfer_min"]   # 화면의 합이 맞는지
    assert p["leave_at"] == "22:17"   # 나갈 시각은 그대로


def test_names_come_from_route():
    # 응답의 노선과 역 이름은 경로 정보에서 온다
    p = build_plans(t("22:00"), FIRST, [g("22:34")])["upcoming"][0]
    assert [(leg["line"], leg["board"], leg["alight"]) for leg in p["legs"]] == [
        ("1번 노선", "가역", "나역"), ("2번 노선", "나역", "다역")]
    assert p["transfers"][0]["station"] == "나역"


@pytest.mark.parametrize("legs, transfers", [(0, 0), (1, 1), (3, 2), (2, 0), (2, 2)])
def test_other_shapes_are_refused(legs, transfers):
    # 환승이 없거나 한 번인 경로가 아니면 조용히 틀리게 계산하지 않고, 이유를 알려 주며 멈춘다
    route = {**ROUTE, "legs": [ROUTE["legs"][0]] * legs, "transfers": ROUTE["transfers"] * transfers}
    with pytest.raises(ValueError, match="환승이 없거나 한 번인 경로"):
        calculator.build_plans(t("22:00"), route, [[]] * legs)
    with pytest.raises(ValueError, match="환승이 없거나 한 번인 경로"):
        transfer_range(route, 10)


def test_transfer_train_that_left_is_not_used():
    # 갈아탈 열차가 이미 떠났으면, 지나간 계획으로도 보여 주지 않는다. 내리는 역 시각은 응답에 그대로 담긴다
    train = {**g("22:34"), "alight_at": t("22:47")}
    r = build_plans(t("22:34"), FIRST, [train])
    assert r["past"]["legs"][1]["alight_at"] == "22:47"
    assert build_plans(t("22:34"), FIRST, [{**train, "gone": True}]) == {"past": None, "upcoming": []}
