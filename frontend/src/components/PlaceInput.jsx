import { useState } from 'react'
import { searchPlaces } from '../api.js'
import { placeError } from '../words.js'

// 출발 또는 도착 한 칸: 이름을 적고 [검색] → 후보 중에서 고르기
// place = 고른 장소. 아직 안 골랐으면 null
function PlaceInput({ label, place, disabled, onChange }) {
  const [text, setText] = useState('')
  const [found, setFound] = useState(null) // 검색 결과 { places, error }. 고르면 바로 버린다
  const [busy, setBusy] = useState(false)

  async function submit(e) {
    e.preventDefault() // 페이지가 새로 열리는 것을 막는다
    const query = text.trim()
    if (!query || busy) return
    setBusy(true)
    setFound(null)
    setFound(await searchPlaces(query))
    setBusy(false)
  }

  function choose(next) {
    onChange(next)
    setFound(null)
  }

  if (place) {
    return (
      <div className="place">
        <div className="place-label">{label}</div>
        <div className="place-line">
          <div className="place-chosen">
            <b>{place.name}</b>
            <div className="hint">{place.address}</div>
          </div>
          <button aria-label={`${label} 바꾸기`} disabled={disabled} onClick={() => onChange(null)}>
            바꾸기
          </button>
        </div>
      </div>
    )
  }

  return (
    <div className="place">
      <form onSubmit={submit}>
        <label className="place-label" htmlFor={`place-${label}`}>
          {label}
        </label>
        <div className="place-line">
          {/* autoComplete="off": 적은 말을 브라우저가 기억해 두지 않게 한다 */}
          <input
            id={`place-${label}`}
            type="text"
            enterKeyHint="search"
            autoComplete="off"
            maxLength={100}
            placeholder="역, 건물, 주소"
            value={text}
            onChange={(e) => setText(e.target.value)}
          />
          <button type="submit" aria-label={`${label} 검색`} disabled={busy || !text.trim()}>
            {busy ? '…' : '검색'}
          </button>
        </div>
      </form>
      {found?.error && (
        <div className="notice" role="alert">
          {placeError(found.error)}
        </div>
      )}
      {found?.places.length > 0 && (
        <ul className="candidates" aria-label={`${label} 후보`}>
          {found.places.map((p, i) => (
            <li key={i}>
              <button onClick={() => choose(p)}>
                <b>{p.name}</b>
                <span className="hint">{p.address}</span>
              </button>
            </li>
          ))}
        </ul>
      )}
    </div>
  )
}

export default PlaceInput
