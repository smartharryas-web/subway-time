# 경의중앙선 "역 → 왕십리" 실제 소요시간을 재는 도구 (config.py의 표를 고칠 때 쓴다)
#
# 1) 기록:  uv run python measure_travel.py collect 75
#      → 75분 동안 20초마다 실시간 위치를 받아서 data/positions.jsonl 에 쌓는다
# 2) 분석:  uv run python measure_travel.py analyze
#      → 열차마다 "X역에 도착한 시각"과 "왕십리에 도착한 시각"의 차이를 모아서
#        역별 중간값(가운데 값)을 보여 준다

import json
import statistics
import sys
import time
from datetime import datetime
from pathlib import Path

import config
import subway

DATA = Path(__file__).parent / "data" / "positions.jsonl"


def collect(minutes: int):
    DATA.parent.mkdir(exist_ok=True)
    end = time.time() + minutes * 60
    while time.time() < end:
        try:
            rows = subway.fetch_positions(config.GYEONGUI_LINE_NAME)
            with DATA.open("a", encoding="utf-8") as f:
                for t in rows:
                    if t["updnLine"] == config.GYEONGUI_POS_UPDN:   # 이촌 방향만
                        f.write(json.dumps({k: t[k] for k in
                                ["trainNo", "statnNm", "trainSttus", "recptnDt",
                                 "statnTnm", "directAt"]}, ensure_ascii=False) + "\n")
        except Exception as e:
            print("받기 실패:", type(e).__name__, flush=True)  # 오류 내용엔 API 키가 든 주소가 있어서 종류만 출력
        time.sleep(20)
    print("기록 끝:", DATA)


def analyze():
    # (날짜, 열차번호)별로 (역, 상태) → 처음 본 시각
    # 열차번호는 매일 반복되므로, 날짜를 같이 써야 어제와 오늘 기록이 섞이지 않는다
    first_seen = {}
    for line in DATA.read_text(encoding="utf-8").splitlines():
        r = json.loads(line)
        if r["directAt"] == "1":
            continue  # 급행은 역을 건너뛰어서 뺀다
        at = datetime.strptime(r["recptnDt"], "%Y-%m-%d %H:%M:%S")
        key = (r["statnNm"], r["trainSttus"])
        seen = first_seen.setdefault((at.date(), r["trainNo"]), {})
        if key not in seen or at < seen[key]:
            seen[key] = at

    # 왕십리 도착(상태 "1", 없으면 진입 "0") 시각을 기준으로 차이를 잰다
    samples = {}  # (역, 상태) → [분, 분, ...]
    for train, seen in first_seen.items():
        arrive = seen.get((config.GYEONGUI_STATION, "1")) or seen.get((config.GYEONGUI_STATION, "0"))
        if not arrive:
            continue  # 기록하는 동안 왕십리에 못 온 열차
        for (station, status), at in seen.items():
            if station in config.GYEONGUI_TO_WANGSIMNI:
                samples.setdefault((station, status), []).append((arrive - at).total_seconds() / 60)

    names = {"0": "진입", "1": "도착", "2": "출발", "3": "전역출발"}
    print(f"{'역':<6} {'지금 표':>6} " + " ".join(f"{names[s]:>8}" for s in "0123") + "   (분, 중간값/열차 수)")
    for station, now_val in config.GYEONGUI_TO_WANGSIMNI.items():
        cells = []
        for s in "0123":
            v = samples.get((station, s))
            cells.append(f"{statistics.median(v):5.1f}/{len(v):<2}" if v else "     -  ")
        print(f"{station:<6} {now_val:>6} " + " ".join(cells))


if __name__ == "__main__":
    if sys.argv[1] == "collect":
        collect(int(sys.argv[2]))
    else:
        analyze()
