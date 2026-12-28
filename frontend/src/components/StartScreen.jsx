import { useEffect, useRef, useState } from 'react'
import { findDirections, searchPlaces } from '../api.js'
import { favoriteKey, makeFavorite, placeToSave, samePlace } from '../favorites.js'
import {
  isValidPace,
  PACE_CHOICES,
  PACE_DEFAULT,
  PACE_HIGHEST,
  PACE_LOWEST,
  paceName,
} from '../pace.js'
import { directionError, placeError } from '../words.js'
import DirectionSearch from './DirectionSearch.jsx'
import Favorites from './Favorites.jsx'

const NO_SEEDS = { round: 0, start: null, end: null }

// 처음 나오는 화면. 위: 출발·도착으로 길찾기, 아래: 즐겨찾기와 걸음 속도
// routes = 기본 경로들(아직 못 받았으면 빈 목록), favorites = 즐겨찾기들, saved = 브라우저에 저장됐는지
function StartScreen({
  routes,
  favorites,
  loading,
  saved,
  onFavoritesChange,
  onOpenRoute,
  pace,
  onPaceChange,
  trip,
  onTripChange,
  onFound,
}) {
  const [choosing, setChoosing] = useState(false) // [바꾸기]를 눌러 선택지를 펼쳤는지
  const [typing, setTyping] = useState(false) // "직접 입력"을 골랐는지
  const [text, setText] = useState('') // 입력 칸에 적힌 글자
  const [wrong, setWrong] = useState(false)

  // 길찾기: 지금 찾고 있는 것. null 없음 / "search" 경로 찾기 버튼 / 즐겨찾기의 이름표
  const [finding, setFinding] = useState(null)
  const [searchError, setSearchError] = useState(null) // "경로 찾기"가 실패한 종류
  const [favoriteError, setFavoriteError] = useState(null) // 즐겨찾기를 열지 못한 이유(글)
  const [seeds, setSeeds] = useState(NO_SEEDS) // 다시 골라야 하는 칸에 미리 채울 것
  const [fixing, setFixing] = useState(null) // 장소를 다시 고르고 있는 즐겨찾기의 이름표
  // 연속 클릭을 막는 자물쇠. finding은 화면이 다시 그려진 뒤에야 바뀌어서, 아주 빠른 두 번째 클릭을 못 막는다
  const locked = useRef(false)
  const alive = useRef(false) // 이 화면이 아직 떠 있는지. 기다리는 동안 다른 화면으로 갔으면 결과를 버린다
  const paceInput = useRef(null)

  useEffect(() => {
    alive.current = true
    return () => {
      alive.current = false
    }
  }, [])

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

  // "적용"을 안 누르고 바로 넘어가도, 적어 둔 걸음 속도를 빠뜨리지 않는다. 쓸 수 없는 값이면 그 칸을 보여 주고 false
  function paceReady() {
    if (!choosing || !typing || applyTyped()) return true
    paceInput.current?.focus()
    return false
  }

  // 길찾기를 한 번에 하나만 한다
  async function once(name, work) {
    if (locked.current) return
    locked.current = true
    setFinding(name)
    setSearchError(null)
    setFavoriteError(null)
    await work()
    locked.current = false
    if (alive.current) setFinding(null)
  }

  function changeTrip(side, place) {
    setSearchError(null)
    // 찾지 못한 칸이 아닌 다른 칸을 바꾸면 새로운 검색이다. 즐겨찾기를 고치지 않는다
    if (!seeds[side]) setFixing(null)
    onTripChange({ ...trip, [side]: place })
  }

  function find() {
    if (!paceReady()) return
    once('search', async () => {
      if (fixing) {
        // 다시 고른 장소로 즐겨찾기를 바꾼다
        const next = { ...(seeds.start && { start: placeToSave(trip.start) }), ...(seeds.end && { end: placeToSave(trip.end) }) }
        onFavoritesChange(favorites.map((item) => (favoriteKey(item) === fixing ? { ...item, ...next } : item)))
        setFixing(null)
      }
      const result = await findDirections(trip.start, trip.end)
      if (!alive.current) return
      if (result.error) setSearchError(result.error)
      else onFound(trip, result.directions)
    })
  }

  function openFavorite(item, route) {
    if (!paceReady()) return
    if (item.type === 'route') {
      onOpenRoute(route)
      return
    }
    once(favoriteKey(item), () => openSearch(item))
  }

  // 저장한 검색어로 장소를 다시 찾아, ID가 같은 장소로 경로를 새로 조회한다
  async function openSearch(item) {
    const [a, b] = await Promise.all([searchPlaces(item.start.query), searchPlaces(item.end.query)])
    if (!alive.current) return
    const failed = [a, b].find((x) => x.error && x.error !== 'none') // "결과 없음"은 다시 고르면 된다
    if (failed) {
      setFavoriteError(placeError(failed.error))
      return
    }
    const found = { start: samePlace(a.places, item.start), end: samePlace(b.places, item.end) }
    if (!found.start || !found.end) {
      const seed = (side, result) => (found[side] ? null : { query: item[side].query, places: result.places, error: null })
      setSeeds({ round: seeds.round + 1, start: seed('start', a), end: seed('end', b) })
      setFixing(favoriteKey(item))
      onTripChange(found)
      window.scrollTo(0, 0)
      return
    }
    const result = await findDirections(found.start, found.end)
    if (!alive.current) return
    if (result.error) setFavoriteError(directionError(result.error))
    else onFound(found, result.directions)
  }

  // 고른 출발·도착이 이미 즐겨찾기에 있는지
  const already =
    trip.start &&
    trip.end &&
    favorites.some(
      (item) =>
        item.type === 'search' &&
        ['start', 'end'].every((side) => (item[side].id ?? item[side].query) === (item[side].id ? trip[side].id : trip[side].query)),
    )

  return (
    <div className="start">
      <h1 className="brand">
        <img src="/logo.svg" alt="" width="40" height="40" />
        언제 나갈까
      </h1>
      <DirectionSearch
        trip={trip}
        busy={finding !== null}
        finding={finding === 'search'}
        error={searchError}
        seeds={seeds}
        saved={already}
        canAdd={!loading} // 기본 경로를 받기 전에 추가하면 기본 경로가 빠진 채로 저장된다
        onTripChange={changeTrip}
        onFind={find}
        onAddFavorite={(name) => onFavoritesChange([...favorites, makeFavorite(name, trip)])}
      />

      <Favorites
        items={favorites}
        routes={routes}
        loading={loading}
        opening={finding}
        busy={finding !== null}
        error={favoriteError}
        saved={saved}
        onChange={onFavoritesChange}
        onOpen={openFavorite}
      />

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
                ref={paceInput}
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
    </div>
  )
}

export default StartScreen
