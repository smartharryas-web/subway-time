# 버스가 정류장을 지난 시각을 모으는 도구 (사이트와 별개)
#
# 평일에 켜 두면 config.py의 시간대(BUS_WINDOWS)에만 기록하고, 그날 일이 끝나면 스스로 꺼진다.
#   uv run python record_bus.py                  ← 매일 켜는 것
#   uv run python record_bus.py --minutes 20     ← 시간대와 상관없이 지금부터 20분 (시험용)
#   uv run python record_bus.py --summary        ← 부르지 않고, 지금까지 모은 것만 정리해서 보기
# 도중에 꺼졌으면 다시 켜면 된다. 이어서 기록하고, 꺼져 있던 시간은 "못 봄"으로 적힌다.
#
# 설정: 인증키(BUS_API_KEY)와 저장할 폴더(BUS_DATA_DIR, 안 적으면 data)는 .env나 환경 변수로 바꾼다
# 윈도우와 리눅스에서 똑같이 돈다. PC의 절전은 막지 않으므로, 켜 두는 동안 절전에 들어가지 않게 PC 설정에서 바꾼다
#
# 원본: data/bus_raw/날짜.jsonl   API가 준 위치를 그대로 쌓은 것. 지우거나 고치지 않는다
# 정리: data/bus_passes.csv       원본으로 다시 만들 수 있다. 엑셀로 열린다

import argparse
import csv
import json
import socket
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime, timedelta
from pathlib import Path

import bus_api
import config
import timetable
from bus_api import KST

RAW = bus_api.DATA / "bus_raw"
PASSES = bus_api.DATA / "bus_passes.csv"
COLUMNS = ["종류", "날짜", "요일", "노선", "방향", "정류장", "정류장번호", "차량", "지난시각", "오차(±초)", "가장이른시각", "가장늦은시각"]


# ─────────────────────────────────────────────
# 1) 기록하기
# ─────────────────────────────────────────────
def windows(day: date) -> list[tuple[datetime, datetime]]:
    """그날 기록할 시간대. 주말과 공휴일이면 빈 목록"""
    if day.weekday() >= 5 or timetable.is_holiday(day):
        return []
    return [tuple(datetime.fromisoformat(f"{day} {w[k]}").replace(tzinfo=KST) for k in ("start", "end"))
            for w in config.BUS_WINDOWS]


_file_lock = threading.Lock()   # 여러 노선을 동시에 받으므로, 줄이 섞이지 않게 한 번에 하나씩 쓴다


def save(line: dict) -> None:
    now = datetime.now(KST)
    RAW.mkdir(parents=True, exist_ok=True)
    with _file_lock, (RAW / f"{now.date()}.jsonl").open("a", encoding="utf-8") as f:
        f.write(json.dumps({"at": now.isoformat(timespec="seconds"), **line}, ensure_ascii=False) + "\n")


def close_broken_line() -> None:
    """쓰는 도중에 꺼져서 마지막 줄이 잘렸으면 줄을 바꿔 둔다. 그러지 않으면 새 기록이 잘린 줄 뒤에 붙어 같이 버려진다."""
    file = RAW / f"{datetime.now(KST).date()}.jsonl"
    if file.exists() and not file.read_bytes().endswith(b"\n"):
        with file.open("a", encoding="utf-8") as f:
            f.write("\n")


def poll(route: str) -> str:
    """노선 하나의 위치를 한 번 받아 원본에 쌓는다. 실패도 적어야, 못 본 것과 안 온 것을 구분할 수 있다."""
    try:
        rows = bus_api.positions(route)
    except bus_api.BusError as e:
        save({"route": route, "ok": False, "why": str(e)})
        return f"{route} 실패({e})"
    save({"route": route, "ok": True, "buses": rows})
    return f"{route} {len(rows)}대"


def poll_arrivals(stop: dict) -> None:
    """도착정보의 예상도 같이 쌓는다 (나중에 실제와 비교하려고)"""
    try:
        save({"stop": stop["id"], "ok": True, "arrivals": bus_api.arrivals(stop["id"])})
    except bus_api.BusError as e:
        save({"stop": stop["id"], "ok": False, "why": str(e)})


def record(end: datetime, with_arrivals: bool) -> None:
    n = 0
    with ThreadPoolExecutor(4) as pool:
        while datetime.now(KST) < end:
            began = time.monotonic()
            result = list(pool.map(poll, config.BUS_ROUTES))
            if with_arrivals and n % 2 == 0:
                list(pool.map(poll_arrivals, config.BUS_STOPS))
            if n % 10 == 0 or any("실패" in r for r in result):
                print(datetime.now(KST).strftime("%H:%M:%S"), " · ".join(result), flush=True)
            n += 1
            time.sleep(max(1, config.BUS_POLL_SEC - (time.monotonic() - began)))


# ─────────────────────────────────────────────
# 2) 정리하기: 위치 기록 → 정류장을 지난 시각
# ─────────────────────────────────────────────
def read_day(file: Path) -> list[dict]:
    lines = []
    for text in file.read_text(encoding="utf-8").splitlines():
        try:
            x = json.loads(text)
        except ValueError:
            continue   # 쓰는 도중에 꺼져서 잘린 줄
        lines.append({**x, "at": datetime.fromisoformat(x["at"])})
    return lines


def find_passes(route: str, polls: list[dict], seqs: dict[str, int]) -> list[dict]:
    """버스마다 위치를 이어 보며, 정류장 순번을 넘어간 순간을 찾는다.

    예) 86번째 정류장: 18:10:05에는 85번째, 18:10:35에는 86번째 → 그 사이에 옴 → 18:10:20 ± 15초
    """
    result, last = [], {}   # last: 차량 → 바로 앞에 본 위치
    for p in polls:
        for row in p["buses"]:
            bus = bus_api.read_bus(route, row, p["at"])
            before = last.get(bus["vehicle"])
            if before and bus["at"] <= before["at"]:
                continue   # 버스가 새 위치를 보내지 않았다
            last[bus["vehicle"]] = bus
            if before is None:
                continue   # 처음 본 버스. 이미 지난 정류장을 언제 지났는지는 알 수 없다
            for stop_id, seq in seqs.items():
                if before["seq"] < seq <= bus["seq"]:   # 한 바퀴를 돌아 순번이 작아지면 해당하지 않는다
                    result.append({"stop": stop_id, "vehicle": bus["vehicle"], "early": before["at"], "late": bus["at"]})
    return result


def join_spans(spans: list[tuple[datetime, datetime]]) -> list[tuple[datetime, datetime]]:
    """겹치는 시간을 하나로 합친다. 껐다 켜면 "기록할 시간"이 두 번 적혀서, 그대로 두면 못 본 시간도 두 번 나온다.

    예) 18:00~18:20, 18:10~18:25 → 18:00~18:25
    """
    joined = []
    for start, end in sorted(spans):
        if joined and start <= joined[-1][1]:
            joined[-1] = (joined[-1][0], max(end, joined[-1][1]))
        else:
            joined.append((start, end))
    return joined


def find_gaps(polls: list[dict], spans: list[tuple[datetime, datetime]]) -> list[tuple[datetime, datetime]]:
    """기록해야 하는 시간(spans) 안에서, 위치를 받지 못한 시간. 받는 데 성공한 시각끼리 너무 벌어진 곳을 찾는다."""
    gaps = []
    for start, end in spans:
        times = [start, *(p["at"] for p in polls if start <= p["at"] <= end), end]
        gaps += [(a, b) for a, b in zip(times, times[1:]) if (b - a).total_seconds() > config.BUS_GAP_SEC]
    return gaps


def day_rows(day: date, lines: list[dict], seqs: dict[str, dict[str, int]], now: datetime) -> list[list]:
    """하루치 원본 → 표의 줄들"""
    head = [day.isoformat(), "월화수목금토일"[day.weekday()] + ("(공휴일)" if timetable.is_holiday(day) and day.weekday() < 5 else "")]
    clock = lambda t: t.strftime("%H:%M:%S")
    # 기록해야 했던 시간: 정해진 시간대(지금까지) + 시험으로 켠 시간("start"~"until")
    spans = [(a, min(b, now)) for a, b in windows(day) if a < now]
    spans += [(x["at"], min(datetime.fromisoformat(x["until"]), now)) for x in lines if x.get("until")]
    spans = join_spans(spans)
    stops = {s["id"]: s for s in config.BUS_STOPS}
    rows = []
    for route in config.BUS_ROUTES:
        polls = [x for x in lines if x.get("route") == route and x["ok"]]
        # 시간대마다 따로 본다. 오전 11시에 본 버스와 저녁 6시에 본 버스를 이으면, 기록하지 않는 시간에 지난 것까지 적힌다
        # 끝나기 직전에 부른 답은 조금 늦게 올 수 있어서 한 번 받는 간격만큼 더 본다
        late = timedelta(seconds=config.BUS_POLL_SEC)
        passes = [p for a, b in spans for p in find_passes(route, [x for x in polls if a <= x["at"] <= b + late], seqs[route])]
        for p in passes:
            s, half = stops[p["stop"]], (p["late"] - p["early"]) / 2
            # 오래 못 본 사이에 지났으면, 지나간 것은 알지만 언제인지는 모른다
            known = half * 2 <= timedelta(seconds=config.BUS_GAP_SEC)
            rows.append(["지남" if known else "지남(시각 모름)", *head, route, s["dir"], s["name"], s["id"], p["vehicle"],
                         clock(p["early"] + half) if known else "", round(half.total_seconds()), clock(p["early"]), clock(p["late"])])
        for a, b in find_gaps(polls, spans):
            rows.append(["못 봄", *head, route, "", "", "", "", "", "", clock(a), clock(b)])
    return sorted(rows, key=lambda r: r[10])


def summarize() -> list[list]:
    """모은 원본 전부를 정리해 data/bus_passes.csv로 저장한다."""
    seqs = {r: bus_api.stop_seqs(r, bus_api.route_info(r)["stops"]) for r in config.BUS_ROUTES}
    now, rows = datetime.now(KST), []
    for file in sorted(RAW.glob("*.jsonl")):
        rows += day_rows(date.fromisoformat(file.stem), read_day(file), seqs, now)
    temp = PASSES.with_suffix(".tmp")
    with temp.open("w", encoding="utf-8-sig", newline="") as f:   # utf-8-sig: 엑셀에서 한글이 깨지지 않게
        csv.writer(f).writerows([COLUMNS, *rows])
    try:
        temp.replace(PASSES)
    except PermissionError:
        print("bus_passes.csv가 엑셀에 열려 있어 저장하지 못했습니다. 닫고 --summary로 다시 실행하세요")
    return rows


def show(rows: list[list]) -> None:
    today = datetime.now(KST).date().isoformat()
    mine = [r for r in rows if r[1] == today]
    print(f"\n오늘 기록: 지남 {sum(r[0] == '지남' for r in mine)}번, 지났지만 시각 모름 {sum(r[0] == '지남(시각 모름)' for r in mine)}번, 못 봄 {sum(r[0] == '못 봄' for r in mine)}번"
          f" · 모두 {len({r[1] for r in rows})}일치 · 저장: {PASSES}")
    for s in config.BUS_STOPS:
        times = {route: [r[8] for r in mine if r[3] == route and r[6] == s["id"] and r[8]] for route in config.BUS_ROUTES}
        print(f"  {s['dir']} {s['name']}: " + " · ".join(f"{k} {len(v)}번" for k, v in times.items()))
    for r in mine:
        if r[0] == "못 봄":
            print(f"  못 봄: {r[3]} {r[10]}~{r[11]}")
    print("오늘 부른 횟수:", bus_api.calls_today(), f"(API마다 {config.BUS_DAILY_LIMIT}번에서 멈춤)")


def main() -> None:
    args = argparse.ArgumentParser()
    args.add_argument("--minutes", type=int, help="시간대와 상관없이 지금부터 몇 분")
    args.add_argument("--arrivals", action="store_true", help="도착정보의 예상도 같이 기록 (1분에 6번 더 부른다. 두 시간 반이면 하루 한도에 닿으니 시험할 때만)")
    args.add_argument("--summary", action="store_true", help="모은 것만 정리해서 보기")
    args = args.parse_args()
    if args.summary:
        return show(summarize())

    # 두 번 켜면 하루 한도를 두 배로 쓴다. 같은 번호의 문(포트)은 하나만 열 수 있는 것을 이용해 막는다
    lock = socket.socket()
    try:
        lock.bind(("127.0.0.1", 47311))
    except OSError:
        raise SystemExit("이미 켜져 있습니다. 다른 창을 확인하세요")
    close_broken_line()

    try:
        for route in config.BUS_ROUTES:   # 시작하기 전에 정류장 번호와 방향이 설정과 맞는지 확인
            bus_api.stop_seqs(route, bus_api.route_info(route)["stops"])
        if args.minutes:
            end = datetime.now(KST) + timedelta(minutes=args.minutes)
            save({"until": end.isoformat(timespec="seconds")})
            print(f"{end:%H:%M}까지 기록합니다. 끄려면 Ctrl+C", flush=True)
            record(end, args.arrivals)
        else:
            left = [(a, b) for a, b in windows(datetime.now(KST).date()) if b > datetime.now(KST)]
            if not left:
                print("오늘은 더 기록할 시간대가 없습니다 (주말, 공휴일이거나 이미 끝남)")
            for start, end in left:
                print(f"{start:%H:%M}~{end:%H:%M}에 기록합니다. 창을 닫지 마세요. 끄려면 Ctrl+C", flush=True)
                while datetime.now(KST) < start:   # 짧게 나눠 쉰다. PC가 잠들었다 깨어나도 시각을 다시 본다
                    time.sleep(min(20, max(1, (start - datetime.now(KST)).total_seconds())))
                record(end, args.arrivals)
    except KeyboardInterrupt:
        print("\n멈췄습니다. 다시 켜면 이어서 기록합니다")
    except bus_api.BusError as e:
        raise SystemExit(f"시작하지 못했습니다: {e}")
    show(summarize())


if __name__ == "__main__":
    main()
