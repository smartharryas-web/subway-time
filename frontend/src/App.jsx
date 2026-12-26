import { useEffect, useState } from 'react'
import { getPlans } from './api.js'
import PlanCard from './components/PlanCard.jsx'
import PlanDetail from './components/PlanDetail.jsx'

const REFRESH_MS = 30000 // 30초마다 새로 불러온다
const FIRST_COUNT = 5 // 처음에 보여 줄 앞으로의 계획 수. 나머지는 "더보기"를 누르면 나온다

// 지난 것 1개를 맨 위에, 그 아래 앞으로의 계획들
function toList(data) {
  return [...(data.past ? [data.past] : []), ...data.upcoming]
}

function App() {
  const [data, setData] = useState(null) // 서버에서 받은 계획 목록
  const [opened, setOpened] = useState(null) // 열어 본 계획 (마지막으로 받은 내용을 그대로 보관)
  const [showAll, setShowAll] = useState(false) // "더보기"를 눌렀는지

  useEffect(() => {
    async function load() {
      const next = await getPlans()
      setData(next)
      // 상세 화면을 보고 있으면, 같은 "열차 번호"의 새 정보로 바꿔 준다.
      // 새 목록에 그 열차가 없으면 보고 있던 내용을 그대로 둔다 → 튕기지 않음
      setOpened(
        (prev) =>
          prev &&
          (toList(next).find((p) => p.gyeongui_train_no === prev.gyeongui_train_no) ?? prev),
      )
    }
    load() // 처음 한 번
    const id = setInterval(load, REFRESH_MS)
    return () => clearInterval(id) // 화면이 꺼지면 타이머 정리
  }, [])

  if (data === null) return <div className="empty">…</div>

  // 상세 화면은 목록이 비어도 계속 보여 준다 ("← 목록"을 누를 때만 닫힘)
  if (opened) {
    return (
      <div className="wrap">
        <PlanDetail plan={opened} onBack={() => setOpened(null)} />
      </div>
    )
  }

  // 앞으로의 계획도, 지난 계획도 없을 때만 --:--
  if (toList(data).length === 0) return <div className="empty">--:--</div>

  // 접혀 있으면 앞의 5개만 남긴다. 지난 계획 1개는 개수에 넣지 않는다
  const shown = showAll ? data.upcoming : data.upcoming.slice(0, FIRST_COUNT)
  const hiddenCount = data.upcoming.length - FIRST_COUNT

  return (
    <div className="wrap">
      <div className="title">장한평 → 이촌 · 언제 나갈까</div>
      {data.delay_min > 0 && (
        <div className="delay">지금 경의중앙선 평균 {data.delay_min}분 지연</div>
      )}
      {toList({ ...data, upcoming: shown }).map((plan) => (
        <PlanCard
          key={plan.gyeongui_train_no}
          plan={plan}
          first={plan === data.upcoming[0]}
          onOpen={() => setOpened(plan)}
        />
      ))}
      {hiddenCount > 0 && (
        <button className="more" onClick={() => setShowAll(!showAll)}>
          {showAll ? '접기' : `더보기 (${hiddenCount}개)`}
        </button>
      )}
    </div>
  )
}

export default App
