# 도착 예상이 실제와 얼마나 다른지 재는 도구 (서비스와 별개)
#
# 1) 기록:  uv run python measure_travel.py collect 75
#      → 75분 동안 20초마다 경의중앙선의 실시간 위치를 받아서 data/positions.jsonl 에 쌓는다
#      주의: 1분에 3번 부른다. 75분이면 225번으로, 하루 한도 1,000번의 4분의 1쯤이다
# 2) 분석:  uv run python measure_travel.py analyze 왕십리
#      → 그때그때의 위치로 "왕십리에 언제 올지" 예상한 시각과, 실제로 온 시각의 차이를 보여 준다

import json
import statistics
import sys
import time
from datetime import timedelta
from pathlib import Path

import subway
import timetable

LINE = "경의중앙선"
DATA = Path(__file__).parent / "data" / "positions.jsonl"


def collect(minutes: int):
    DATA.parent.mkdir(exist_ok=True)
    end = time.time() + minutes * 60
    while time.time() < end:
        try:
            rows = subway.fetch_positions(LINE)
            with DATA.open("a", encoding="utf-8") as f:
                for t in rows:
                    f.write(json.dumps({k: t[k] for k in ["trainNo", "statnNm", "trainSttus", "recptnDt", "statnTnm",
                                                         "directAt", "updnLine"]}, ensure_ascii=False) + "\n")
        except Exception as e:
            print("받기 실패:", type(e).__name__, flush=True)  # 오류 내용엔 API 키가 든 주소가 있어서 종류만 출력
        time.sleep(20)
    print("기록 끝:", DATA)


def analyze(target: str):
    # 같은 기록이 여러 번 쌓여 있어서 하나만 남긴다
    rows = {(r["recptnDt"], r["trainNo"], r["statnNm"], r["trainSttus"]): r
            for r in map(json.loads, DATA.read_text(encoding="utf-8").splitlines())}.values()
    came = {}   # (날짜, 열차 번호) → target에 도착("1")한 시각. 번호는 매일 반복되므로 날짜를 같이 쓴다
    for r in rows:
        if r["trainSttus"] == "1" and subway.station_name(r["statnNm"]) == target:
            key, at = (r["recptnDt"][:10], r["trainNo"]), subway.received_at(r)
            came[key] = min(at, came.get(key, at))

    errors, trains = [], set()
    for r in rows:
        key, now = (r["recptnDt"][:10], r["trainNo"]), subway.received_at(r)
        ride = timetable.line_trains(LINE, now).get(r["trainNo"])
        if key not in came or now >= came[key] or ride is None or target not in ride["stops"]:
            continue
        day = timetable.service_day(now)
        late = subway.lateness(r, ride, day, now + timedelta(seconds=1))
        if late is None:
            continue
        guess = timetable.at(day, ride["stops"][target]) + subway.late_at(ride, subway.station_name(r["statnNm"]), late, target)
        errors.append((guess - came[key]).total_seconds())
        trains.add(key)
    if not errors:
        return print(f"{target}에 도착한 기록이 없습니다")
    gaps = sorted(abs(e) for e in errors)
    print(f"{target}: 열차 {len(trains)}대, 예상 {len(errors)}번 | 차이 평균 {statistics.mean(gaps):.0f}초, "
          f"가운데 값 {statistics.median(gaps):.0f}초, 최대 {gaps[-1]:.0f}초 | "
          f"평균 {abs(statistics.mean(errors)):.0f}초 {'이르게' if statistics.mean(errors) < 0 else '늦게'} 예상")


if __name__ == "__main__":
    if sys.argv[1] == "collect":
        collect(int(sys.argv[2]))
    else:
        analyze(sys.argv[2])
