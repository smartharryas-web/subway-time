// 고른 경로를 기억하는 함수들. 다음에 열었을 때 같은 경로가 골라져 있게 한다

const KEY = 'routeId'

// 저장해 둔 경로를 목록에서 찾는다. 없거나 사라진 경로면 첫 번째
export function pickRoute(routes) {
  let saved = null
  try {
    saved = localStorage.getItem(KEY)
  } catch {
    // 브라우저가 저장을 막아 둔 경우
  }
  return routes.find((r) => r.id === saved) ?? routes[0]
}

export function saveRoute(route) {
  try {
    localStorage.setItem(KEY, route.id)
  } catch {
    // 저장을 못 해도 지금 화면에서는 고른 경로로 계속 쓴다
  }
}
