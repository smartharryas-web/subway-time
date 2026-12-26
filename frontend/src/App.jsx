import { useEffect, useState } from 'react'
import { getPlans } from './api.js'
import LevelGuide from './components/LevelGuide.jsx'
import PlanCard from './components/PlanCard.jsx'
import PlanDetail from './components/PlanDetail.jsx'
import TransferSlider from './components/TransferSlider.jsx'
import WalkPicker from './components/WalkPicker.jsx'
import { filterPlans, fitLimit, loadLimit, saveLimit } from './transfer.js'
import { loadWalk, saveWalk } from './walk.js'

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
  const [walk, setWalk] = useState(loadWalk) // 도보 시간(분). 저장해 둔 값으로 시작한다
  const [savedLimit, setSavedLimit] = useState(loadLimit) // 막대로 고른 환승 시간(분). null이면 전체
  const [range, setRange] = useState(null) // 막대 범위. 서버 연결이 잠깐 끊겨도 막대가 남게 따로 기억한다

  useEffect(() => {
    let stopped = false // 도보 시간을 바꿔서 이 요청이 옛것이 됐는지
    async function load() {
      const next = await getPlans(walk)
      if (stopped) return // 늦게 온 옛 도보 시간의 답은 버린다
      setData(next)
      if (next.transfer_range) setRange(next.transfer_range)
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
    return () => {
      // 도보 시간이 바뀌거나 화면이 꺼지면 정리
      stopped = true
      clearInterval(id)
    }
  }, [walk]) // walk가 바뀌면 바로 다시 불러온다

  function changeWalk(min) {
    setWalk(min)
    saveWalk(min)
  }

  // 막대를 움직이면 화면에 있는 목록만 다시 거른다 (서버를 부르지 않는다)
  function changeLimit(value) {
    setSavedLimit(value)
    saveLimit(value)
  }

  // 상세 화면은 목록이 비어도 계속 보여 준다 ("← 목록"을 누를 때만 닫힘)
  if (opened) {
    return (
      <div className="wrap">
        <PlanDetail plan={opened} onBack={() => setOpened(null)} />
      </div>
    )
  }

  const limit = fitLimit(savedLimit, range)
  const upcoming = data ? filterPlans(data.upcoming, limit) : [] // 거른 뒤의 앞으로의 계획

  // 이 위치에서는 기다림이 길어도 "촉박" 기준보다 짧다 → 남은 계획이 모두 촉박
  const onlyTight =
    limit !== null && upcoming.length > 0 && limit - range.min < data.levels.tight_under_min

  return (
    <div className="wrap list">
      <div className="title">장한평 → 이촌 · 언제 나갈까</div>
      <WalkPicker walk={walk} onChange={changeWalk} />
      {renderList()}
      {range && (
        <TransferSlider
          range={range}
          limit={limit}
          warning={onlyTight ? '놓치기 쉬운 계획만 보여요' : ''}
          onChange={changeLimit}
        />
      )}
    </div>
  )

  // 도보 시간 아래에 나오는 부분: 계획 목록 (없으면 … 또는 --:--)
  function renderList() {
    if (data === null) return <div className="empty">…</div>
    // 앞으로의 계획도, 지난 계획도 없을 때만 --:--
    if (toList(data).length === 0) return <div className="empty">--:--</div>

    // 접혀 있으면 앞의 5개만 남긴다. 지난 계획 1개는 개수에 넣지 않고, 거르지도 않는다
    const shown = showAll ? upcoming : upcoming.slice(0, FIRST_COUNT)
    const hiddenCount = upcoming.length - FIRST_COUNT

    return (
      <>
        {data.delay_min > 0 && (
          <div className="delay">지금 경의중앙선 평균 {data.delay_min}분 지연</div>
        )}
        {toList({ ...data, upcoming: shown }).map((plan) => (
          <PlanCard
            key={plan.gyeongui_train_no}
            plan={plan}
            first={plan === upcoming[0]}
            onOpen={() => setOpened(plan)}
          />
        ))}
        {data.upcoming.length > 0 && upcoming.length === 0 && (
          <div className="none">환승 {limit}분 이하인 계획이 없어요</div>
        )}
        {hiddenCount > 0 && (
          <button className="more" onClick={() => setShowAll(!showAll)}>
            {showAll ? '접기' : `더보기 (${hiddenCount}개)`}
          </button>
        )}
        <LevelGuide levels={data.levels} />
      </>
    )
  }
}

export default App
