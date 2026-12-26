import { useState } from 'react'
import { isValidWalk, WALK_HIGHEST, WALK_LOWEST } from '../walk.js'

const CHOICES = [
  { label: '빠름', min: 3 },
  { label: '보통', min: 4 },
  { label: '느림', min: 5 },
]

// 도보 시간을 고르는 버튼들. 고르면 onChange(분)를 부른다
function WalkPicker({ walk, onChange }) {
  const isCustom = !CHOICES.some((c) => c.min === walk) // 3, 4, 5분이 아니면 직접 입력한 값
  const [typing, setTyping] = useState(isCustom) // 입력 칸을 열었는지
  const [text, setText] = useState(isCustom ? String(walk) : '')
  const [wrong, setWrong] = useState(false)

  function choose(min) {
    setTyping(false)
    setWrong(false)
    onChange(min)
  }

  function submit(e) {
    e.preventDefault() // 폼을 보낼 때 페이지가 새로 열리는 것을 막는다
    const min = Number(text)
    setWrong(!isValidWalk(min))
    if (isValidWalk(min)) onChange(min)
  }

  return (
    <div className="walk">
      <div className="walk-title">장한평역까지 걷는 시간</div>
      <div className="walk-choices">
        {CHOICES.map((c) => (
          <button
            key={c.min}
            className={!typing && walk === c.min ? 'on' : ''}
            aria-pressed={!typing && walk === c.min}
            onClick={() => choose(c.min)}
          >
            {c.label} {c.min}분
          </button>
        ))}
        <button className={typing ? 'on' : ''} aria-pressed={typing} onClick={() => setTyping(true)}>
          직접 입력
        </button>
      </div>
      {typing && (
        <form className="walk-form" onSubmit={submit} noValidate>
          <input
            type="number"
            inputMode="numeric"
            aria-label="도보 시간(분)"
            min={WALK_LOWEST}
            max={WALK_HIGHEST}
            placeholder={`${WALK_LOWEST}~${WALK_HIGHEST}`}
            value={text}
            onChange={(e) => setText(e.target.value)}
          />
          분<button type="submit">적용</button>
          <span className="walk-now">지금 {walk}분으로 계산 중</span>
        </form>
      )}
      {typing && wrong && (
        <div className="walk-wrong" role="alert">
          {WALK_LOWEST}~{WALK_HIGHEST} 사이의 숫자를 넣어 주세요
        </div>
      )}
    </div>
  )
}

export default WalkPicker
