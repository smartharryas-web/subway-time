// "환승 N분 이하만 보기"에 쓰는 함수들
// limit = 고른 값(분). null이면 "전체" → 거르지 않는다

const KEY = 'transferLimit'

// 저장해 둔 값을 읽는다. 없거나 이상한 값이면 전체
export function loadLimit() {
  try {
    const saved = Number(localStorage.getItem(KEY))
    return Number.isInteger(saved) && saved > 0 ? saved : null
  } catch {
    return null // 브라우저가 저장을 막아 둔 경우
  }
}

export function saveLimit(limit) {
  try {
    localStorage.setItem(KEY, limit === null ? 'all' : String(limit))
  } catch {
    // 저장을 못 해도 지금 화면에서는 고른 값으로 계속 쓴다
  }
}

// 값이 막대 범위를 벗어나면 전체로 되돌린다. 맨 오른쪽(max)도 전체다
export function fitLimit(limit, range) {
  if (limit === null || limit < range.min || limit >= range.max) return null
  return limit
}

// 환승 시간이 limit 이하인 계획만 남긴다. 카드에 보이는 "총 환승 시간"과 같은 값으로 비교한다
// 버스 시각을 몰라서 환승 시간이 없는 계획(null)은 거르지 않고 항상 보여 준다
export function filterPlans(plans, limit) {
  return limit === null ? plans : plans.filter((p) => p.total_transfer_min === null || p.total_transfer_min <= limit)
}
