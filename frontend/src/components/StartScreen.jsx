import { useState } from 'react'
import {
  isValidPace,
  PACE_CHOICES,
  PACE_DEFAULT,
  PACE_HIGHEST,
  PACE_LOWEST,
  paceName,
} from '../pace.js'
import DirectionSearch from './DirectionSearch.jsx'

// 처음 나오는 화면. 위: 출발·도착으로 길찾기, 아래: 실시간으로 나갈 시각을 볼 수 있는 경로와 걸음 속도
// routes = 고를 수 있는 경로들, route = 고른 경로. null이면 아직 서버에서 경로를 받는 중이다
function StartScreen({
  routes,
  route,
  onRouteChange,
  pace,
  onPaceChange,
  onStart,
  trip,
  onTripChange,
  onFound,
}) {
  const [choosing, setChoosing] = useState(false) // [바꾸기]를 눌러 선택지를 펼쳤는지
  const [typing, setTyping] = useState(false) // "직접 입력"을 골랐는지
  const [text, setText] = useState('') // 입력 칸에 적힌 글자
  const [wrong, setWrong] = useState(false)

  const isCustom = !PACE_CHOICES.some((c) => c.pace === pace)

  function toggleChoices() {
    setChoosing(!choosing)
    setTyping(isCustom) // 직접 입력한 값을 쓰고 있었으면 입력 칸부터 보여 준다
    setText(String(pace))
    setWrong(false)
  }

  function openTyping() {
    setTyping(true)
    setText(String(pace))
  }

  function choose(value) {
    onPaceChange(value)
    setChoosing(false)
    setTyping(false)
  }

  // 적어 둔 값을 쓴다. 쓸 수 없는 값이면 안내를 띄우고 false
  function applyTyped() {
    const value = Number(text)
    if (!isValidPace(value)) {
      setWrong(true)
      return false
    }
    setWrong(false)
    choose(value)
    return true
  }

  function submit(e) {
    e.preventDefault() // 폼을 보낼 때 페이지가 새로 열리는 것을 막는다
    applyTyped()
  }

  function start() {
    // "적용"을 안 누르고 바로 넘어가도, 적어 둔 값을 빠뜨리지 않는다
    if (choosing && typing && !applyTyped()) return
    onStart()
  }

  return (
    <div className="start">
      <h1 className="brand">
        <img src="/logo.svg" alt="" width="40" height="40" />
        언제 나갈까
      </h1>
      <DirectionSearch trip={trip} onTripChange={onTripChange} onFound={onFound} />

      <h2 className="section">실시간으로 나갈 시각을 볼 수 있는 경로</h2>
      <div className="routes">
        {routes.length === 0 && <div className="route">…</div>}
        {routes.map((r) => (
          <button
            key={r.id}
            className={r === route ? 'route on' : 'route'}
            aria-pressed={r === route}
            onClick={() => onRouteChange(r)}
          >
            {r.from} → {r.to}
          </button>
        ))}
      </div>

      <div className="pace">
        <div className="pace-now">
          <span>
            걸음 속도: <b>{paceName(pace)}</b>
          </span>
          <button aria-expanded={choosing} onClick={toggleChoices}>
            {choosing ? '닫기' : '바꾸기'}
          </button>
        </div>

        {choosing && (
          <div className="pace-choices">
            {PACE_CHOICES.map((c) => {
              const on = !typing && pace === c.pace
              return (
                <button
                  key={c.pace}
                  className={on ? 'on' : ''}
                  aria-pressed={on}
                  onClick={() => choose(c.pace)}
                >
                  {c.label}
                </button>
              )
            })}
            <button className={typing ? 'on' : ''} aria-pressed={typing} onClick={openTyping}>
              직접 입력
            </button>
          </div>
        )}

        {choosing && typing && (
          <form className="pace-form" onSubmit={submit} noValidate>
            <label>
              보통 {PACE_DEFAULT}분 걸리는 길을 나는{' '}
              <input
                type="number"
                inputMode="numeric"
                min={PACE_LOWEST}
                max={PACE_HIGHEST}
                value={text}
                onChange={(e) => setText(e.target.value)}
              />
              분에 걸어요
            </label>
            <button type="submit">적용</button>
          </form>
        )}
        {choosing && typing && wrong && (
          <div className="pace-wrong" role="alert">
            {PACE_LOWEST}~{PACE_HIGHEST} 사이의 숫자를 넣어 주세요
          </div>
        )}
      </div>

      <button className="go" onClick={start} disabled={!route}>
        나갈 시각 보기
      </button>
    </div>
  )
}

export default StartScreen
