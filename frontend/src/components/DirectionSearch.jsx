import { useEffect, useRef, useState } from 'react'
import { findDirections } from '../api.js'
import { directionError, SOURCE_TEXT } from '../words.js'
import PlaceInput from './PlaceInput.jsx'

// 출발·도착을 고르고 "경로 찾기"를 누르는 칸
// trip = { start, end }. 경로를 찾으면 onFound(추천 경로들)를 부른다
function DirectionSearch({ trip, onTripChange, onFound }) {
  const [error, setError] = useState(null) // 실패한 종류
  const [busy, setBusy] = useState(false)
  // 연속 클릭을 막는 자물쇠. busy는 화면이 다시 그려진 뒤에야 바뀌어서, 아주 빠른 두 번째 클릭을 못 막는다
  const locked = useRef(false)
  const alive = useRef(false) // 이 화면이 아직 떠 있는지

  useEffect(() => {
    alive.current = true
    return () => {
      alive.current = false
    }
  }, [])

  function change(next) {
    setError(null)
    onTripChange({ ...trip, ...next })
  }

  async function find() {
    if (locked.current) return
    locked.current = true
    setBusy(true)
    setError(null)
    const result = await findDirections(trip.start, trip.end)
    locked.current = false
    if (!alive.current) return // 기다리는 동안 다른 화면으로 갔으면 결과를 버린다
    setBusy(false)
    if (result.error) setError(result.error)
    else onFound(result.directions)
  }

  return (
    <div className="search">
      <PlaceInput
        label="출발"
        place={trip.start}
        disabled={busy}
        onChange={(start) => change({ start })}
      />
      <PlaceInput
        label="도착"
        place={trip.end}
        disabled={busy}
        onChange={(end) => change({ end })}
      />
      <button className="go" disabled={busy || !trip.start || !trip.end} onClick={find}>
        {busy ? '찾는 중…' : '경로 찾기'}
      </button>
      {error && (
        <div className="notice" role="alert">
          {directionError(error)}
        </div>
      )}
      <div className="source">{SOURCE_TEXT}</div>
    </div>
  )
}

export default DirectionSearch
