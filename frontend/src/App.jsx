import { useState } from 'react'
import PlanList from './components/PlanList.jsx'
import StartScreen from './components/StartScreen.jsx'
import { loadPace, savePace } from './pace.js'

// 지금은 경로가 하나뿐이다. 나중에 시작 화면에서 입력받는다
const ROUTE = { from: '장한평', to: '이촌' }

// 화면 전체: 시작 화면 ↔ 목록 화면
function App() {
  const [started, setStarted] = useState(false) // "나갈 시각 보기"를 눌렀는지
  const [pace, setPace] = useState(loadPace) // 걸음 속도. 저장해 둔 값으로 시작한다

  function changePace(value) {
    setPace(value)
    savePace(value)
  }

  if (started) {
    return <PlanList route={ROUTE} pace={pace} onBack={() => setStarted(false)} />
  }
  return (
    <div className="wrap">
      <StartScreen
        route={ROUTE}
        pace={pace}
        onPaceChange={changePace}
        onStart={() => setStarted(true)}
      />
    </div>
  )
}

export default App
