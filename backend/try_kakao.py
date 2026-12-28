# 길찾기(kakao.py)가 잘 되는지 터미널에서 눈으로 보는 도구 (서비스와 별개)
# 실행(backend 폴더에서): uv run python try_kakao.py 장한평역 이촌역
# 한 번 실행할 때 장소 검색 2번, 대중교통 조회 1번(하루 1,000건 한도)을 쓴다.

import sys

import kakao

if __name__ == "__main__":
    if len(sys.argv) != 3:
        raise SystemExit("사용법: uv run python try_kakao.py 출발장소 도착장소")
    try:
        start, end = kakao.find_places(sys.argv[1])[0], kakao.find_places(sys.argv[2])[0]
        print(f"{start['name']} → {end['name']}")
        routes = kakao.find_routes(start, end)
    except kakao.SearchError as e:
        raise SystemExit(f"실패: {e.kind}")
    for i, route in enumerate(routes, 1):
        print(f"\n[{i}] 총 {route['total_min']}분 · 환승 {len(route['transfers'])}번 · 앞뒤 걷기 {route['outer_walk_min']}분 (첫 역까지 약 {route['first_walk_min']}분)")
        for j, leg in enumerate(route["legs"]):
            express = " (급행)" if leg["express_only"] else ""
            print(f"  {', '.join(leg['lines'])}{express}: {leg['board']} → {leg['alight']} {leg['ride_min']}분")
            if j < len(route["transfers"]):
                print(f"  환승 걷기 {route['transfers'][j]['walk_min']}분")
