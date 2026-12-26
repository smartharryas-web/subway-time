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
