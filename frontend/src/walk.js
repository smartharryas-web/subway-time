// 도보 시간(분)을 기억하는 함수들
// localStorage: 브라우저 안에 작은 값을 저장해 두는 곳. 화면을 닫았다 열어도 남아 있다.

export const WALK_DEFAULT = 4
export const WALK_LOWEST = 1 // 서버(config.py)의 WALK_LOWEST, WALK_HIGHEST와 같아야 한다
export const WALK_HIGHEST = 30

const KEY = 'walkMin'

// 쓸 수 있는 값인지: 1~30 사이의 정수
export function isValidWalk(min) {
  return Number.isInteger(min) && min >= WALK_LOWEST && min <= WALK_HIGHEST
}

// 저장해 둔 값을 읽는다. 없거나 이상한 값이면 4분
export function loadWalk() {
  try {
    const saved = Number(localStorage.getItem(KEY))
    return isValidWalk(saved) ? saved : WALK_DEFAULT
  } catch {
    return WALK_DEFAULT // 브라우저가 저장을 막아 둔 경우
  }
}

export function saveWalk(min) {
  try {
    localStorage.setItem(KEY, String(min))
  } catch {
    // 저장을 못 해도 지금 화면에서는 고른 값으로 계속 쓴다
  }
}
