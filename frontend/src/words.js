// 계획에서 마지막으로 타는 구간. 목록에서는 이 열차의 시각과 지연을 보여 준다
export function lastLeg(plan) {
  return plan.legs[plan.legs.length - 1]
}

// 분을 읽기 쉽게 바꾼다. 예) 45 → "45분", 60 → "1시간", 135 → "2시간 15분"
export function duration(min) {
  if (min < 60) return `${min}분`
  const rest = min % 60
  return `${Math.floor(min / 60)}시간` + (rest ? ` ${rest}분` : '')
}
