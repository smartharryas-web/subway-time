# 경로 정보를 모아 두는 곳. 계산(calculator.py)과 화면은 여기 적힌 대로만 움직인다.

# 경로 하나의 모양
#   walk_min   출발지 → 첫 역 승강장까지 "보통 걸음"으로 걷는 시간(분)
#   legs       타는 구간들 (타는 순서대로)
#   transfers  갈아타는 곳들. 환승 = 대중교통에서 대중교통으로 갈아타는 것만 뜻한다
#              → 출발지에서 첫 역까지 걷는 것은 환승이 아니라서 walk_min에 따로 둔다
#   구간이 2개면 그 사이의 환승은 1개다: 구간 1 → 환승 1 → 구간 2
ROUTES = [
    {
        "id": "janghanpyeong-ichon",   # 주소에 쓰는 이름. 예) /api/plans?route=janghanpyeong-ichon
        "from": "장한평",
        "to": "이촌",
        "walk_min": 4,                 # 캠퍼스 → 장한평역 승강장
        "legs": [
            {
                "line": "5호선",
                "line_short": "5호선",  # 좁은 카드에 쓰는 짧은 이름
                "icon": "🚇",
                "board": "장한평",      # 타는 역
                "alight": "왕십리",     # 내리는 역
                "direction": "0",       # 실시간 위치 API의 방향 값: "0" = 상행(방화행)
                "ride_min": 6,          # 타는 역 → 내리는 역 이동 시간(분)
            },
            {
                "line": "경의중앙선",
                "line_short": "경의중앙",
                "icon": "🚆",
                "board": "왕십리",
                "alight": "이촌",
                "direction": "0",       # "0" = 상행(이촌 쪽)
                "ride_min": None,       # 아직 재지 않음. 나갈 시각 계산에는 필요 없다
            },
        ],
        "transfers": [
            {"station": "왕십리", "walk_min": 5},   # 갈아타러 "보통 걸음"으로 걷는 시간(분)
        ],
    },
]


def find_route(route_id: str) -> dict | None:
    """id로 경로를 찾는다. 없으면 None."""
    for route in ROUTES:
        if route["id"] == route_id:
            return route
    return None
