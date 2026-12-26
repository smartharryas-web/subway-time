// 백엔드에 출발 계획 목록을 물어보는 함수. pace = 걸음 속도. 예) getPlans(12) → /api/plans?pace=12
// 주소에 localhost:8000을 쓰지 않는다. 휴대폰에서 localhost는 휴대폰 자신이라서,
// /api 로만 부르고 vite.config.js의 proxy가 백엔드로 전달하게 한다.
export async function getPlans(pace) {
  try {
    const res = await fetch(`/api/plans?pace=${pace}`)
    if (!res.ok) throw new Error(`서버 오류 ${res.status}`)
    return await res.json()
  } catch {
    return { past: null, upcoming: [], error: true } // 서버 연결 실패 → 화면은 --:--
  }
}
