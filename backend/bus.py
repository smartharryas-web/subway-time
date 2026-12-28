# 버스 도착정보를 가져와서, 지하철(subway.py)과 같은 모양의 "도착 시각 목록"으로 손질하는 파일. 사이트가 쓴다
# 기록 도구(record_bus.py)와 달리 파일에 아무것도 쓰지 않는다. 배포한 곳(Vercel)에는 파일을 쓸 수 없을 수 있다.
# 버스 위치 API는 부르지 않는다. 서버의 기록 도구가 그 한도를 거의 다 쓴다.

import threading
import time
from datetime import datetime, timedelta

import bus_api
import config

_cache = {}                      # 정류장 번호 → (저장한 때, 쉬거나 같이 쓸 시간(초), 결과)
_cache_lock = threading.Lock()   # 여러 요청이 동시에 와도 한 명만 API를 부른다


def get_arrivals(stop_id: str) -> tuple[datetime, list[dict]] | None:
    """정류장에 곧 오는 버스 (받은 시각, 목록). 노선마다 다음 2대까지. 받지 못했으면 None.

    30초(BUS_ARRIVAL_CACHE_SEC) 동안 저장해 두고 여러 명이 같이 쓴다. 실패하면 잠시 쉬었다가 다시 부른다.
    """
    with _cache_lock:
        if stop_id in _cache:
            at, keep, saved = _cache[stop_id]
            if time.monotonic() - at < keep:
                return saved
        try:
            rows = bus_api.arrivals(stop_id, ask=lambda service, **p: bus_api.fetch(service, timeout=5, **p))
            result, keep = (datetime.now(bus_api.KST), rows), config.BUS_ARRIVAL_CACHE_SEC
        except Exception as e:   # 내용에는 인증키가 섞일 수 있어서, BusError의 짧은 이유나 오류 종류만 남긴다
            why = str(e) if isinstance(e, bus_api.BusError) else type(e).__name__
            result, keep = None, pause_sec(why)
            print(f"버스 실패: {why} ({keep}초 쉼)")
        _cache[stop_id] = (time.monotonic(), keep, result)
        return result


def pause_sec(why: str) -> int:
    """실패한 뒤 쉴 시간. 하루 한도 초과(공통 오류 22, HTTP 429)나 키 문제는 바로 낫지 않으므로 오래 쉰다."""
    long = any(word in why for word in ("공통 오류", "HTTP 429", "인증키"))
    return config.PAUSE_LONG_SEC if long else config.PAUSE_SHORT_SEC


def arrivals(leg: dict, now: datetime) -> tuple[list[dict], datetime, bool]:
    """버스 구간 하나를 받아 (버스 목록, 언제까지 다 아는지, 받았는지)를 돌려준다.

    버스 하나의 모양은 subway.arrivals와 같고, 두 가지가 더 있다.
        option           구간의 options 중 몇 번째인지
        alight_estimated 내리는 시각이 "타는 시각 + ride_min"으로 어림한 값이라는 표시
    언제까지 다 아는지: 노선마다 다음 2대만 알려 주므로, 어느 노선이든 2번째 버스 뒤에는 모르는 버스가 올 수 있다.
        예) 502가 10:12·10:23, 540이 10:07·10:15에 오면 → 10:15까지는 빠짐없이 안다
        2대보다 적게 나온 노선은 가까이에 버스가 더 없다는 뜻이라, 지금부터 20분(BUS_SEEN_MIN)까지는 안다고 본다
    """
    found, until, ok = [], [], True
    for i, option in enumerate(leg["options"]):
        got = get_arrivals(option["board_id"])
        if got is None:
            ok = False
            until.append(now)
            continue
        got_at, rows = got
        mine = [(got_at + timedelta(seconds=x["sec"]), x) for x in rows if x["route"] == option["line"]]
        listed = [at for at, _ in mine]
        until.append(max(listed) if len(listed) >= 2 else max([now + timedelta(minutes=config.BUS_SEEN_MIN), *listed]))
        found += [{
            "at": at, "alight_at": at + timedelta(minutes=option["ride_min"]), "alight_estimated": True,
            "train_no": x["vehicle"], "status": "live", "delay_min": None,
            "station": None, "stops_away": x["left"], "gone": at < now, "option": i,
        } for at, x in mine]
    return sorted(found, key=lambda x: (x["at"], x["alight_at"])), min(until), ok
