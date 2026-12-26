// 걸음 속도(pace)를 기억하는 함수들
// pace = 보통 10분 걸리는 길을 나는 몇 분에 걷는지. 작을수록 빠르다. 예) 12 → 느림
// 실제 도보 시간은 서버가 이 값으로 계산한다 (calculator.py의 walk_minutes)
// localStorage: 브라우저 안에 작은 값을 저장해 두는 곳. 화면을 닫았다 열어도 남아 있다.

export const PACE_DEFAULT = 10 // 서버(config.py)의 PACE_NORMAL, PACE_LOWEST, PACE_HIGHEST와 같아야 한다
export const PACE_LOWEST = 5
export const PACE_HIGHEST = 20

export const PACE_CHOICES = [
  { label: '빠름', pace: 8 },
  { label: '보통', pace: 10 },
  { label: '느림', pace: 12 },
]

const KEY = 'pace'
const OLD_KEY = 'walkMin' // 예전 값은 "장한평까지 몇 분"이라 뜻이 다르다. 쓰지 않고 지운다

// 쓸 수 있는 값인지: 5~20 사이의 정수
export function isValidPace(pace) {
  return Number.isInteger(pace) && pace >= PACE_LOWEST && pace <= PACE_HIGHEST
}

// 화면에 보여 줄 이름. 예) 10 → "보통", 15 → "10분 거리를 15분에"
export function paceName(pace) {
  const choice = PACE_CHOICES.find((c) => c.pace === pace)
  return choice ? choice.label : `${PACE_DEFAULT}분 거리를 ${pace}분에`
}

// 저장해 둔 값을 읽는다. 없거나 이상한 값이면 보통
export function loadPace() {
  try {
    localStorage.removeItem(OLD_KEY)
    const saved = Number(localStorage.getItem(KEY))
    return isValidPace(saved) ? saved : PACE_DEFAULT
  } catch {
    return PACE_DEFAULT // 브라우저가 저장을 막아 둔 경우
  }
}

export function savePace(pace) {
  try {
    localStorage.setItem(KEY, String(pace))
  } catch {
    // 저장을 못 해도 지금 화면에서는 고른 값으로 계속 쓴다
  }
}
