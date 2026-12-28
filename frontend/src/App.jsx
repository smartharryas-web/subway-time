import { useCallback, useEffect, useState } from 'react'
import { getPlans, getRoutes } from './api.js'
import DirectionList from './components/DirectionList.jsx'
import PlanList from './components/PlanList.jsx'
import StartScreen from './components/StartScreen.jsx'
import { defaultFavorites, loadFavorites, saveFavorites } from './favorites.js'
import { loadPace, savePace } from './pace.js'

const NO_TRIP = { start: null, end: null } // 출발·도착을 아직 안 고름
const RETRY_MS = 3000 // 경로를 못 받았을 때 다시 물어보는 간격

// 화면 전체: 시작 화면 ↔ 목록 화면(실시간으로 나갈 시각) 또는 추천 경로 화면(길찾기)
function App() {
  const [routes, setRoutes] = useState([]) // 서버에서 받은 기본 경로들. 아직 못 받았으면 빈 목록
  const [route, setRoute] = useState(null) // 즐겨찾기에서 눌러 연 기본 경로. 시작 화면이면 null
  const [favorites, setFavorites] = useState(loadFavorites) // 즐겨찾기. 고친 적이 없으면 null → 기본 경로들
  const [saved, setSaved] = useState(true) // 즐겨찾기가 브라우저에 저장됐는지
  // 길찾기로 고른 장소와 찾은 경로. 화면을 보는 동안만 들고 있고, 어디에도 저장하지 않는다
  const [trip, setTrip] = useState(NO_TRIP)
  const [directions, setDirections] = useState(null)
  const [pace, setPace] = useState(loadPace) // 걸음 속도. 저장해 둔 값으로 시작한다

  useEffect(() => {
    let timer
    let stopped = false
    async function load() {
      const found = await getRoutes()
      if (stopped) return
      if (found.length > 0) setRoutes(found)
      else timer = setTimeout(load, RETRY_MS)
    }
    load()
    return () => {
      stopped = true
      clearTimeout(timer)
    }
  }, [])

  function changePace(value) {
    setPace(value)
    savePace(value)
  }

  function changeFavorites(next) {
    setFavorites(next)
    setSaved(saveFavorites(next))
  }

  // 고른 경로의 계획을 물어보는 함수. 경로나 걸음 속도가 바뀔 때만 새로 만든다
  const askPlans = useCallback(() => getPlans(route?.id, pace), [route, pace])

  function openRoute(next) {
    setTrip(NO_TRIP) // 길찾기를 떠나므로 고른 장소를 버린다
    setRoute(next)
  }

  function showDirections(nextTrip, found) {
    setTrip(nextTrip)
    setDirections(found)
  }

  if (directions) {
    return (
      <DirectionList
        trip={trip}
        directions={directions}
        pace={pace}
        onBack={() => setDirections(null)} // 시작 화면으로 돌아가면 받은 경로를 버린다
      />
    )
  }
  if (route) {
    return (
      <PlanList
        from={route.from}
        to={route.to}
        ask={askPlans}
        backText="← 처음으로"
        onBack={() => setRoute(null)}
      />
    )
  }
  return (
    <div className="wrap">
      <StartScreen
        routes={routes}
        favorites={favorites ?? defaultFavorites(routes)}
        loading={favorites === null && routes.length === 0} // 기본 경로를 아직 모른다
        saved={saved}
        onFavoritesChange={changeFavorites}
        onOpenRoute={openRoute}
        pace={pace}
        onPaceChange={changePace}
        trip={trip}
        onTripChange={setTrip}
        onFound={showDirections}
      />
    </div>
  )
}

export default App
