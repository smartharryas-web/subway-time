// 계획에서 마지막으로 타는 구간. 목록에서는 이 열차의 시각과 지연을 보여 준다
export function lastLeg(plan) {
  return plan.legs[plan.legs.length - 1]
}

// 버스를 타는 구간. 없으면 undefined
export function busLeg(plan) {
  return plan.legs.find((leg) => leg.kind === 'bus')
}

// 타는 것의 이름. 예) "5호선", "502번". short면 좁은 카드에 쓰는 짧은 이름
export function legName(leg, short = false) {
  if (leg.kind === 'bus') return `${leg.line}번`
  return short ? leg.line_short : leg.line
}

// 언제 올지 모르는 버스. 시각을 지어내지 않고 간격만 알려 준다
// usual_at: 기록으로 알아낸 평소 시각. 아직 자료가 없어서 지금은 항상 비어 있다
export function everyText(leg) {
  if (leg.every.check_hours) return '버스 운행 확인 필요'
  if (leg.usual_at) return `버스 평소 ${leg.usual_at}쯤`
  return `버스 약 ${leg.every.every_min}분마다`
}

// 분을 읽기 쉽게 바꾼다. 예) 45 → "45분", 60 → "1시간", 135 → "2시간 15분"
export function duration(min) {
  if (min < 60) return `${min}분`
  const rest = min % 60
  return `${Math.floor(min / 60)}시간` + (rest ? ` ${rest}분` : '')
}

// ── 출발·도착 길찾기에 쓰는 말 ──
// 다른 길찾기로 바꾸면 아래 두 줄도 고친다
export const SOURCE_TEXT = '카카오맵 오픈 API 사용'
export const TIME_LABEL = '카카오 예상 시간'

// 서버가 알려 준 실패 종류(error) → 화면에 보여 줄 안내
const DIRECTION_ERRORS = {
  none: '추천 경로를 찾지 못했어요. 다른 장소를 골라 보세요.',
  same: '출발과 도착이 같아요. 둘 중 하나를 바꿔 주세요.',
  limit: '오늘 쓸 수 있는 경로 찾기 횟수를 모두 썼어요. 내일 다시 시도해 주세요.',
  failed: '연결하지 못했어요. 잠시 뒤에 다시 눌러 주세요.',
}
const PLACE_ERRORS = {
  none: '맞는 장소가 없어요. 이름을 다르게 적거나 지역을 붙여 보세요. 예) 서울 시청',
  limit: '오늘 쓸 수 있는 장소 검색 횟수를 모두 썼어요. 내일 다시 시도해 주세요.',
  failed: DIRECTION_ERRORS.failed,
}

export function directionError(kind) {
  return DIRECTION_ERRORS[kind] ?? DIRECTION_ERRORS.failed
}

export function placeError(kind) {
  return PLACE_ERRORS[kind] ?? PLACE_ERRORS.failed
}

// 타는 구간의 그림
export function rideIcon(leg) {
  return leg.kind === 'bus' ? '🚌' : '🚇'
}

// 타는 구간의 짧은 이름. 예) "5호선", "경의중앙선 급행", "370 외 2개"
export function rideName(leg) {
  const more = leg.lines.length > 1 ? ` 외 ${leg.lines.length - 1}개` : ''
  return `${leg.lines[0] ?? '이름 모름'}${more}${leg.express_only ? ' 급행' : ''}`
}
