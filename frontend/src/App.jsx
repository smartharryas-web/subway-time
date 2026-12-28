import { useCallback, useEffect, useState } from 'react'
import { getPlans, getRoutes } from './api.js'
import DirectionList from './components/DirectionList.jsx'
import PlanList from './components/PlanList.jsx'
import StartScreen from './components/StartScreen.jsx'
import { loadPace, savePace } from './pace.js'
import { pickRoute, saveRoute } from './route.js'

const NO_TRIP = { start: null, end: null } // 출발·도착을 아직 안 고름
const RETRY_MS = 3000 // 경로를 못 받았을 때 다시 물어보는 간격

// 화면 전체: 시작 화면 ↔ 목록 화면(실시간으로 나갈 시각) 또는 추천 경로 화면(길찾기)
function App() {
  const [routes, setRoutes] = useState([]) // 서버에서 받은 경로들. 아직 못 받았으면 빈 목록
  const [route, setRoute] = useState(null) // 그중 고른 경로
  const [started, setStarted] = useState(false) // "나갈 시각 보기"를 눌렀는지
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
      if (found.length > 0) {
        setRoutes(found)
        setRoute(pickRoute(found)) // 지난번에 고른 경로로 시작한다
      } else timer = setTimeout(load, RETRY_MS)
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

  function changeRoute(next) {
    setRoute(next)
    saveRoute(next)
  }

  // 고른 경로의 계획을 물어보는 함수. 경로나 걸음 속도가 바뀔 때만 새로 만든다
  const askPlans = useCallback(() => getPlans(route.id, pace), [route, pace])

  function startPlans() {
    setTrip(NO_TRIP) // 길찾기를 떠나므로 고른 장소를 버린다
    setStarted(true)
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
  if (started) {
    return (
      <PlanList
        from={route.from}
        to={route.to}
        ask={askPlans}
        backText="← 처음으로"
        onBack={() => setStarted(false)}
      />
    )
  }
  return (
    <div className="wrap">
      <StartScreen
        routes={routes}
        route={route}
        onRouteChange={changeRoute}
        pace={pace}
        onPaceChange={changePace}
        onStart={startPlans}
        trip={trip}
        onTripChange={setTrip}
        onFound={setDirections}
      />
    </div>
  )
}

export default App
