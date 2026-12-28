// 백엔드에 물어보는 함수들
// 주소에 localhost:8000을 쓰지 않는다. 휴대폰에서 localhost는 휴대폰 자신이라서,
// /api 로만 부르고 vite.config.js의 proxy가 백엔드로 전달하게 한다.

async function getJson(url) {
  const res = await fetch(url)
  if (!res.ok) throw new Error(`서버 오류 ${res.status}`)
  return await res.json()
}

// 고를 수 있는 경로 목록. 예) [{ id: '...', from: '출발', to: '도착' }]
export async function getRoutes() {
  try {
    return await getJson('/api/routes')
  } catch {
    return [] // 서버 연결 실패
  }
}

// 출발 계획 목록. routeId = 경로 id, pace = 걸음 속도. 예) /api/plans?route=...&pace=12
export async function getPlans(routeId, pace) {
  try {
    return await getJson(`/api/plans?route=${encodeURIComponent(routeId)}&pace=${pace}`)
  } catch {
    return { past: null, upcoming: [], error: true } // 서버 연결 실패 → 화면은 --:--
  }
}

// ── 출발·도착 길찾기 ──
// 검색어와 좌표는 집 위치일 수 있다. 주소(URL)에 남지 않게 POST로 보낸다.
async function postJson(url, body) {
  const res = await fetch(url, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(body),
  })
  if (!res.ok) throw new Error(`서버 오류 ${res.status}`)
  return await res.json()
}

// 장소 후보. 예) { places: [{ id, name, address, lat, lng }], error: null }
export async function searchPlaces(query) {
  try {
    return await postJson('/api/places', { query })
  } catch {
    return { places: [], error: 'failed' }
  }
}

// 추천 경로. 하루 한도를 모두가 나눠 쓰므로 "경로 찾기"를 눌렀을 때만 부른다.
// 이름과 주소는 필요 없으니 좌표만 보낸다
export async function findDirections(start, end) {
  const point = (place) => ({ lat: place.lat, lng: place.lng })
  try {
    return await postJson('/api/directions', { start: point(start), end: point(end) })
  } catch {
    return { directions: [], error: 'failed' }
  }
}

// 추천 경로 하나의 출발 계획. 계산에 필요한 노선, 역, 걷는 시간만 보낸다 (장소 이름과 좌표는 보내지 않는다)
// myWalk = 직접 고친 "역까지 걷는 시간"(분). null이면 자동으로 구한 값을 쓴다
export async function getTripPlans(direction, pace, myWalk) {
  // via = 두 역 사이에 지나는 역들. 2호선처럼 도는 노선에서 어느 쪽 열차인지 정할 때 쓴다
  const leg = ({ lines, board, alight, express_only, via }) => ({ lines, board, alight, express_only, via })
  try {
    return await postJson('/api/trip-plans', {
      legs: direction.legs.map(leg),
      transfers: direction.transfers,
      first_walk_min: direction.first_walk_min,
      my_walk_min: myWalk,
      pace,
    })
  } catch {
    return { past: null, upcoming: [], error: true }
  }
}
