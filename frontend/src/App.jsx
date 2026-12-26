import { useEffect, useState } from 'react'
import { getRoutes } from './api.js'
import PlanList from './components/PlanList.jsx'
import StartScreen from './components/StartScreen.jsx'
import { loadPace, savePace } from './pace.js'

const RETRY_MS = 3000 // 경로를 못 받았을 때 다시 물어보는 간격

// 화면 전체: 시작 화면 ↔ 목록 화면
function App() {
  const [route, setRoute] = useState(null) // 서버에서 받은 경로. 아직 못 받았으면 null
  const [started, setStarted] = useState(false) // "나갈 시각 보기"를 눌렀는지
  const [pace, setPace] = useState(loadPace) // 걸음 속도. 저장해 둔 값으로 시작한다

  useEffect(() => {
    let timer
    let stopped = false
    async function load() {
      const routes = await getRoutes()
      if (stopped) return
      if (routes.length > 0) setRoute(routes[0]) // 지금은 경로가 하나뿐이라 첫 번째를 쓴다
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

  if (started) {
    return <PlanList route={route} pace={pace} onBack={() => setStarted(false)} />
  }
  return (
    <div className="wrap">
      <StartScreen
        route={route}
        pace={pace}
        onPaceChange={changePace}
        onStart={() => setStarted(true)}
      />
    </div>
  )
}

export default App
