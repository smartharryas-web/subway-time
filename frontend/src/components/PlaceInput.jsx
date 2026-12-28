import { useState } from 'react'
import { searchPlaces } from '../api.js'
import { placeError } from '../words.js'

// 출발 또는 도착 한 칸: 이름을 적고 [검색] → 후보 중에서 고르기
// place = 고른 장소. 아직 안 골랐으면 null. 고른 장소에는 내가 친 검색어(query)도 같이 담는다
// seed = 처음부터 채워 둘 것 { query, places }. 즐겨찾기의 장소를 다시 골라야 할 때만 있다
function PlaceInput({ label, place, seed, disabled, onChange }) {
  const [text, setText] = useState(seed?.query ?? '')
  const [found, setFound] = useState(seed ?? null) // 검색 결과 { query, places, error }. 고르면 바로 버린다
  const [busy, setBusy] = useState(false)

  async function submit(e) {
    e.preventDefault() // 페이지가 새로 열리는 것을 막는다
    const query = text.trim()
    if (!query || busy) return
    setBusy(true)
    setFound(null)
    setFound({ ...(await searchPlaces(query)), query })
    setBusy(false)
  }

  function choose(next) {
    onChange({ ...next, query: found.query })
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
      {seed && found === seed && (
        <div className="notice" role="alert">
          즐겨찾기에 저장한 장소를 찾지 못했어요. 다시 골라 주세요. 고르고 경로를 찾으면 즐겨찾기도 바뀌어요.
        </div>
      )}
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
