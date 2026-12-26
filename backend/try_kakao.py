# 카카오맵 API로 대중교통 길찾기가 되는지 시험해 보는 도구 (서비스와 별개)
# 실행(backend 폴더에서): uv run python try_kakao.py 장한평역 이촌역
#
# 한 번 실행할 때 장소 검색 2번, 대중교통 조회 1번을 부른다.
# 무료 한도(2026-12 문서 기준): 장소 검색 하루 100,000건, 대중교통 조회 하루 1,000건
# 문서: https://developers.kakao.com/docs/ko/kakaomap/rest-api

import os
import sys

import requests
from dotenv import load_dotenv

load_dotenv()   # .env 파일에서 키를 읽는다. 키는 화면에 출력하지 않는다
BASE_URL = "https://dapi.kakao.com/v2"


def call(path: str, params: dict) -> dict:
    """카카오 API를 한 번 부른다. 키는 주소가 아니라 헤더(요청에 붙이는 쪽지)에 넣는다."""
    key = os.getenv("KAKAO_REST_API_KEY")
    if not key:
        raise SystemExit(".env 파일에 KAKAO_REST_API_KEY가 없습니다.")
    res = requests.get(BASE_URL + path, params=params, headers={"Authorization": f"KakaoAK {key}"}, timeout=10)
    if res.status_code != 200:
        # 오류 내용에는 키가 섞여 올 수 있어서, 상태 코드만 보여 준다
        raise SystemExit(f"카카오 API 오류: {res.status_code} (401 키 문제, 400 잘못된 요청이거나 한도 초과)")
    return res.json()


def find_place(name: str) -> dict:
    """[키워드로 장소 검색] 장소 이름 → 가장 잘 맞는 장소 하나.

    예) "장한평역" → {"place_name": "장한평역 5호선", "x": "127.06...", "y": "37.56...", ...}
    """
    params = {"query": name, "size": 1}
    if name.endswith("역"):
        params["category_group_code"] = "SW8"   # 지하철역만 찾는다 (역 근처 가게가 나오지 않게)
    places = call("/local/search/keyword.json", params)["documents"]
    if not places:
        raise SystemExit(f"장소를 찾지 못했습니다: {name}")
    return places[0]


def find_routes(start: dict, end: dict) -> dict:
    """[대중교통 경로 조회] 두 장소 사이의 추천 경로들. 출발 시각은 정할 수 없다 (문서에 없음)."""
    return call("/routing/publictraffic", {
        "start_x": start["x"], "start_y": start["y"], "s_name": start["place_name"],
        "end_x": end["x"], "end_y": end["y"], "e_name": end["place_name"],
    })


def minutes(sec: int | None) -> str:
    """초 → 분. 예) 390 → "6.5분" """
    return "시간 없음" if sec is None else f"{sec / 60:.1f}분"


def print_routes(result: dict) -> None:
    """추천 경로를 읽기 쉽게 출력한다."""
    print("결과:", result["status"])
    if result["status"] != "OK":
        return
    p = result["properties"]
    print(f"경로 {p['total']}개 (지하철 {p['subway']}, 버스 {p['bus']}, 버스+지하철 {p['busAndSubway']})")

    for i, route in enumerate(result["routes"], 1):
        r = route["properties"]
        print(f"\n[{i}] {r['type']} · 총 {minutes(r['totalTime'])} · 환승 {r['transfers']}번")
        for step in route["steps"]:
            s = step["properties"]
            vehicles = ", ".join(f"{v['name']}({v.get('type', '')})" for v in s.get("vehicles", []))
            stops = [x["name"] for x in s.get("stops", [])]
            print(f"  - {s['type']:7} {minutes(s.get('time')):>7} · {s.get('guidance', '')}")
            if vehicles:
                print(f"      타는 것: {vehicles}")
            if stops:
                print(f"      지나는 곳 {len(stops)}개: {' → '.join(stops)}")


if __name__ == "__main__":
    if len(sys.argv) != 3:
        raise SystemExit("사용법: uv run python try_kakao.py 출발장소 도착장소")
    start, end = find_place(sys.argv[1]), find_place(sys.argv[2])
    print(f"출발: {start['place_name']} ({start['address_name']})")
    print(f"도착: {end['place_name']} ({end['address_name']})")
    print_routes(find_routes(start, end))
