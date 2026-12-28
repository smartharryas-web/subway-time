# 경로 정보를 모아 두는 곳. 계산(calculator.py)과 화면은 여기 적힌 대로만 움직인다.
# 새 경로는 여기에 자료만 추가하면 된다. 버스 노선은 config.py의 BUS_ROUTES에도 있어야 한다.

import config

# 경로 하나의 모양
#   walk_min   출발지 → 첫 역 승강장(정류장)까지 "보통 걸음"으로 걷는 시간(분)
#   buffer_min 처음 타는 곳에서 미리 기다리는 여유(분). 안 적으면 1분(BUFFER_MIN)
#   legs       타는 구간들 (타는 순서대로)
#   transfers  갈아타는 곳들. 환승 = 대중교통에서 대중교통으로 갈아타는 것만 뜻한다
#              → 출발지에서 첫 역까지 걷는 것은 환승이 아니라서 walk_min에 따로 둔다
#   구간이 2개면 그 사이의 환승은 1개다: 구간 1 → 환승 1 → 구간 2
#
# 구간 하나의 모양
#   options    그 구간에서 탈 수 있는 것들. 이 중 먼저 오는 것을 탄다. 지하철은 보통 하나, 버스는 여러 개
#   every      (버스) 도착 시각을 모를 때 대신 보여 줄 "약 N분마다"
#   usual      (버스) 기록으로 알아낸 평소 모습. 아직 없어서 None. 적는 방법은 calculator.usual_wait 설명 참고


def subway(line: str, short: str, icon: str, board: str, alight: str, show_delay: bool) -> dict:
    """지하철 하나. 방향과 이동 시간은 적지 않는다. subway.py가 시간표로 알아낸다.

    short = 좁은 카드에 쓰는 짧은 이름, board = 타는 역, alight = 내리는 역
    show_delay = 목록 맨 위에 "지금 평균 N분 지연"을 보여 줄지
    """
    return {"kind": "subway", "line": line, "line_short": short, "icon": icon,
            "board": board, "alight": alight, "show_delay": show_delay}


def bus(line: str, board: tuple[str, str], alight: tuple[str, str], ride_min: int, every_min: int) -> dict:
    """버스 하나. 정류장은 (번호, 이름)으로 적는다. 맞은편 정류장과 이름이 같아서 번호로 찾는다.

    ride_min  = 타서 내릴 때까지 걸리는 시간(분). 기록에서 가장 오래 걸린 것을 올린 값
    every_min = 노선 안내에 나온 배차간격(분). 평일 값
    """
    return {"kind": "bus", "line": line, "line_short": line, "icon": "🚌",
            "board_id": board[0], "board": board[1], "alight_id": alight[0], "alight": alight[1],
            "ride_min": ride_min, "every_min": every_min}


# 네 노선을 합친 간격. 12-28 오전 기록은 평균 2.2분이지만 몰려서 오기도 해서 3분으로 적는다. 노선 안내의 배차간격을 합쳐도 약 3분이다
# hours: 네 노선이 모두 다니는 것이 확실한 시간. 이 밖(첫차 무렵, 막차 무렵)에는 "운행 확인 필요"라고 보여 준다
#   22:50 = 502번이 차고지에서 마지막으로 떠나는 시각. 07:00은 첫차가 이 정류장까지 오는 시간을 넉넉히 잡은 값
FOUR_BUSES = {"weekday_min": 3, "holiday_min": 4, "hours": ("07:00", "22:50")}   # holiday = 토, 일, 공휴일

CHONGSHIN_TO_GWACHEON = ("119000286", "총신대입구역.남성사계시장입구앞")   # 과천 쪽으로 가는 정류장
CHONGSHIN_TO_SEOUL = ("121000532", "총신대입구역.남성사계시장입구앞")      # 서울 쪽으로 가는 정류장
GWACHEON_TO_GWACHEON = ("220000029", "과천지식정보타운")
GWACHEON_TO_SEOUL = ("220000028", "과천지식정보타운")

ROUTES = [
    {
        "id": "janghanpyeong-ichon",   # 주소에 쓰는 이름. 예) /api/plans?route=janghanpyeong-ichon
        "from": "장한평",
        "to": "이촌",
        "walk_min": 4,                 # 캠퍼스 → 장한평역 승강장
        "legs": [
            {"options": [subway("5호선", "5호선", "🚇", "장한평", "왕십리", show_delay=False)]},
            {"options": [subway("경의중앙선", "경의중앙", "🚆", "왕십리", "이촌", show_delay=True)]},
        ],
        "transfers": [
            {"station": "왕십리", "walk_min": 5},   # 갈아타러 "보통 걸음"으로 걷는 시간(분)
        ],
    },
    {
        "id": "ichon-gwacheon",
        "from": "이촌",
        "to": "과천지식정보타운",
        "walk_min": 10,
        "legs": [
            {"options": [subway("4호선", "4호선", "🚇", "이촌", "총신대입구", show_delay=True)]},
            {
                # 걸리는 시간은 12-26 밤과 12-28 오전 기록 7대에서 가장 긴 값을 올린 것. 내리는 시각을 보여 줄 때만 쓴다
                "options": [
                    bus("502", CHONGSHIN_TO_GWACHEON, GWACHEON_TO_GWACHEON, ride_min=26, every_min=11),
                    bus("540", CHONGSHIN_TO_GWACHEON, GWACHEON_TO_GWACHEON, ride_min=28, every_min=16),
                    bus("11-2", CHONGSHIN_TO_GWACHEON, GWACHEON_TO_GWACHEON, ride_min=26, every_min=11),
                    bus("11-5", CHONGSHIN_TO_GWACHEON, GWACHEON_TO_GWACHEON, ride_min=24, every_min=11),
                ],
                "every": FOUR_BUSES,
                "usual": None,
            },
        ],
        "transfers": [{"station": "총신대입구", "walk_min": 4}],
    },
    {
        "id": "gwacheon-ichon",
        "from": "과천지식정보타운",
        "to": "이촌",
        "walk_min": 4,
        "buffer_min": config.BUS_BUFFER_MIN,   # 처음 타는 것이 버스라서 2분 먼저 나간다
        "legs": [
            {
                # 걸리는 시간은 사용자가 정한 값 (12-28 오전 기록 9대). 짧게 잡으면 4호선을 놓치는 계획이 나온다
                # 기록이 쌓이면 노선마다 다시 계산한다
                "options": [
                    bus("502", GWACHEON_TO_SEOUL, CHONGSHIN_TO_SEOUL, ride_min=28, every_min=11),
                    bus("540", GWACHEON_TO_SEOUL, CHONGSHIN_TO_SEOUL, ride_min=29, every_min=16),
                    bus("11-2", GWACHEON_TO_SEOUL, CHONGSHIN_TO_SEOUL, ride_min=25, every_min=11),
                    bus("11-5", GWACHEON_TO_SEOUL, CHONGSHIN_TO_SEOUL, ride_min=25, every_min=11),
                ],
                "every": FOUR_BUSES,
                "usual": None,
            },
            {"options": [subway("4호선", "4호선", "🚇", "총신대입구", "이촌", show_delay=True)]},
        ],
        "transfers": [{"station": "총신대입구", "walk_min": 4}],
    },
]


def find_route(route_id: str) -> dict | None:
    """id로 경로를 찾는다. 없으면 None."""
    for route in ROUTES:
        if route["id"] == route_id:
            return route
    return None
