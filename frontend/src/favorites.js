// 즐겨찾기를 이 브라우저(localStorage)에만 저장하는 함수들. 서버로 보내지 않는다
//
// 즐겨찾기 하나의 모양 (두 가지)
//   기본 경로: { type: 'route', id: '경로 id' }  이름은 서버가 준 경로에서 가져온다
//   검색 추가: { type: 'search', key, name, start: { query, id }, end: { query, id } }
//     name = 내가 지은 이름, query = 내가 친 검색어, id = 길찾기의 장소 ID
//
// 지켜야 할 것: 카카오가 준 장소 이름, 주소, 좌표, 경로는 저장하지 않는다. 그래서 저장할 값을 하나씩 골라 담는다
// 장소 ID를 저장하지 않기로 하면 KEEP_PLACE_ID만 false로 바꾼다. 그러면 열 때마다 장소를 다시 고른다

const KEY = 'favorites'
const OLD_KEY = 'routeId' // 예전에 "고른 경로"를 적던 곳. 이제 쓰지 않는다
const KEEP_PLACE_ID = true

export const NAME_MAX = 30
const QUERY_MAX = 100 // 서버가 받는 검색어 길이

const isText = (value, max) => typeof value === 'string' && value.trim() !== '' && value.length <= max

// 저장된 장소가 쓸 수 있는 모양인지. id는 없을 수도 있다(null)
function readPlace(place) {
  if (!isText(place?.query, QUERY_MAX)) return null
  return { query: place.query, id: KEEP_PLACE_ID && isText(place.id, 50) ? place.id : null }
}

// 저장된 것 하나를 읽는다. 깨진 것은 null
function readItem(item) {
  if (item?.type === 'route' && isText(item.id, 100)) return { type: 'route', id: item.id }
  if (item?.type !== 'search' || !isText(item.key, 100) || !isText(item.name, NAME_MAX)) return null
  const [start, end] = [readPlace(item.start), readPlace(item.end)]
  return start && end ? { type: 'search', key: item.key, name: item.name, start, end } : null
}

// 즐겨찾기를 구별하는 이름표
export function favoriteKey(item) {
  return item.type === 'route' ? `route:${item.id}` : `search:${item.key}`
}

// 저장해 둔 목록. 한 번도 고치지 않았거나 통째로 깨졌으면 null → 기본 경로를 보여 준다
// 일부만 깨졌으면 그것만 빼고 나머지는 살린다
export function loadFavorites() {
  try {
    localStorage.removeItem(OLD_KEY)
    const saved = JSON.parse(localStorage.getItem(KEY))
    if (!Array.isArray(saved)) return null
    const seen = new Set()
    return saved.map(readItem).filter((item) => {
      if (!item || seen.has(favoriteKey(item))) return false
      seen.add(favoriteKey(item))
      return true
    })
  } catch {
    return null // 깨진 글자이거나, 브라우저가 저장을 막아 둔 경우
  }
}

// 저장했으면 true. 못 해도 지금 화면에서는 계속 쓸 수 있다
export function saveFavorites(items) {
  try {
    localStorage.setItem(KEY, JSON.stringify(items))
    return true
  } catch {
    return false
  }
}

export function defaultFavorites(routes) {
  return routes.map((r) => ({ type: 'route', id: r.id }))
}

// 지운 기본 경로를 목록 끝에 다시 넣는다. 이미 있는 것은 그대로 둔다
export function restoreDefaults(items, routes) {
  const have = new Set(items.map(favoriteKey))
  return [...items, ...defaultFavorites(routes).filter((item) => !have.has(favoriteKey(item)))]
}

// 고른 장소에서 저장해도 되는 것만 꺼낸다 (검색어와 ID. 이름, 주소, 좌표는 버린다)
export function placeToSave(place) {
  return readPlace({ query: place.query, id: place.id })
}

export function makeFavorite(name, trip) {
  // crypto.randomUUID는 https가 아닌 주소(같은 와이파이의 휴대폰으로 시험할 때)에서 안 된다
  const key = Date.now().toString(36) + Math.random().toString(36).slice(2, 8)
  return { type: 'search', key, name: name.trim(), start: placeToSave(trip.start), end: placeToSave(trip.end) }
}

// 한 칸 옮긴다. step = -1 위로, 1 아래로
export function moveFavorite(items, index, step) {
  const to = index + step
  if (to < 0 || to >= items.length) return items
  const next = [...items]
  ;[next[index], next[to]] = [next[to], next[index]]
  return next
}

// 다시 검색한 후보에서 저장한 것과 같은 장소. ID가 같을 때만이고, 비슷한 것으로 짐작하지 않는다
export function samePlace(places, saved) {
  if (saved.id === null) return null
  const found = places.find((p) => p.id === saved.id)
  return found ? { ...found, query: saved.query } : null
}
