import { useEffect, useState } from 'react'
import LevelGuide from './LevelGuide.jsx'
import PlanCard from './PlanCard.jsx'
import PlanDetail from './PlanDetail.jsx'
import TransferSlider from './TransferSlider.jsx'
import { filterPlans, fitLimit, loadLimit, saveLimit } from '../transfer.js'
import { busLeg, lastLeg } from '../words.js'

const REFRESH_MS = 30000 // 30초마다 새로 불러온다
const FIRST_COUNT = 5 // 처음에 보여 줄 앞으로의 계획 수. 나머지는 "더보기"를 누르면 나온다

// 지난 것 1개를 맨 위에, 그 아래 앞으로의 계획들
function toList(data) {
  return [...(data.past ? [data.past] : []), ...data.upcoming]
}

// 계획을 구별하는 이름표: 지하철만 타면 마지막 열차의 번호
// 버스가 있으면 처음 타는 것의 번호. 처음 타는 버스를 아직 모르면 갈아탈 열차의 번호
function planKey(plan) {
  return (busLeg(plan) && plan.legs[0].train_no) || lastLeg(plan).train_no
}

// 보고 있던 계획을 새 목록에서 찾는다. 모르던 버스가 정해지면 이름표가 바뀌므로 모든 구간의 번호를 본다
function findSame(plans, prev) {
  const key = planKey(prev)
  return plans.find((p) => planKey(p) === key) ?? plans.find((p) => p.legs.some((leg) => leg.train_no === key))
}

// 목록 화면과 상세 화면. 화면이 보이는 동안 30초마다 새로 불러온다
// ask = 계획을 물어보는 함수. 이 함수가 바뀌면(경로, 걸음 속도, 걷는 시간) 바로 다시 불러온다
// top(data) = 제목 아래에 더 보여 줄 것, source = 맨 아래의 출처 표시, found = 카드에 도착 시각도 보여 줄지. 모두 추천 경로에서만 쓴다
function PlanList({ from, to, ask: askPlans, backText, onBack, top, source, found = false }) {
  const [data, setData] = useState(null) // 서버에서 받은 계획 목록
  const [opened, setOpened] = useState(null) // 열어 본 계획 (마지막으로 받은 내용을 그대로 보관)
  const [showAll, setShowAll] = useState(false) // "더보기"를 눌렀는지
  const [limit, setLimit] = useState(loadLimit) // 막대로 고른 환승 시간(분). null이면 전체
  const [range, setRange] = useState(null) // 막대 범위. 서버 연결이 잠깐 끊겨도 막대가 남게 따로 기억한다

  useEffect(() => {
    let lastAsk = 0 // 몇 번째로 물어봤는지. 화면을 나가면 -1
    let timer = null
    async function load() {
      const ask = ++lastAsk
      const next = await askPlans()
      if (ask !== lastAsk) return // 화면을 나갔거나, 더 나중에 물어본 것이 있으면 이 답은 버린다
      setData(next)
      if (next.transfer_range) {
        setRange(next.transfer_range)
        // 걸음 속도가 바뀌면 범위도 바뀐다. 골라 둔 값이 새 범위 밖이면 전체로 되돌린다
        setLimit((prev) => fitLimit(prev, next.transfer_range))
      }
      // 상세 화면을 보고 있으면, 같은 "열차 번호"의 새 정보로 바꿔 준다.
      // 새 목록에 그 열차가 없으면 보고 있던 내용을 그대로 둔다 → 튕기지 않음
      setOpened(
        (prev) =>
          prev &&
          (findSame(toList(next), prev) ?? prev),
      )
    }
    // 다른 탭이나 앱으로 가면(hidden) 멈추고, 돌아오면 바로 한 번 부른 뒤 다시 30초마다 부른다
    function startOrStop() {
      clearInterval(timer)
      if (document.hidden) return
      load()
      timer = setInterval(load, REFRESH_MS)
    }
    startOrStop() // 처음 한 번
    document.addEventListener('visibilitychange', startOrStop)
    return () => {
      // 화면을 나가면 정리
      lastAsk = -1
      clearInterval(timer)
      document.removeEventListener('visibilitychange', startOrStop)
    }
  }, [askPlans])

  // 막대 값이 바뀔 때마다 저장한다
  useEffect(() => saveLimit(limit), [limit])

  // 상세 화면은 목록이 비어도 계속 보여 준다 ("← 목록"을 누를 때만 닫힘)
  if (opened) {
    return (
      <div className="wrap">
        <PlanDetail plan={opened} onBack={() => setOpened(null)} />
        {source && <div className="source">{source}</div>}
      </div>
    )
  }

  const upcoming = data ? filterPlans(data.upcoming, limit) : [] // 거른 뒤의 앞으로의 계획

  // 이 위치에서는 기다림이 길어도 "촉박" 기준보다 짧다 → 남은 계획이 모두 촉박
  const onlyTight =
    range !== null && // 환승이 없으면 막대도 없다
    limit !== null &&
    upcoming.length > 0 &&
    limit - range.min < data.levels.tight_under_min &&
    upcoming.every((p) => p.level !== null) // 버스를 몰라서 등급이 없는 계획은 촉박이 아니다

  return (
    <div className="wrap list">
      <div>
        <span className="back" onClick={onBack}>
          {backText}
        </span>
      </div>
      <div className="title">
        {from} → {to} · 언제 나갈까
      </div>
      {top?.(data)}
      {renderList()}
      {source && <div className="source list-source">{source}</div>}
      {range && (
        <TransferSlider
          range={range}
          limit={limit}
          warning={onlyTight ? '놓치기 쉬운 계획만 보여요' : ''}
          onChange={setLimit} // 화면에 있는 목록만 다시 거른다 (서버를 부르지 않는다)
        />
      )}
    </div>
  )

  // 제목 아래에 나오는 부분: 계획 목록 (없으면 … 또는 --:--)
  function renderList() {
    if (data === null) return <div className="empty">…</div>
    if (data.reason) return <div className="none">아직 이 경로의 시각은 볼 수 없어요. {data.reason}</div>
    // 앞으로의 계획도, 지난 계획도 없을 때만 --:--
    if (data.no_express && !data.past) return <div className="none">오늘 남은 급행이 없어요</div>
    if (toList(data).length === 0) return <div className="empty">--:--</div>

    // 접혀 있으면 앞의 5개만 남긴다. 지난 계획 1개는 개수에 넣지 않고, 거르지도 않는다
    const shown = showAll ? upcoming : upcoming.slice(0, FIRST_COUNT)
    const hiddenCount = upcoming.length - FIRST_COUNT

    return (
      <>
        {data.live_failed.length > 0 && (
          <div className="notice">
            {data.live_failed.join(', ')} 실시간 정보를 못 받아 시간표로 보여 드려요
          </div>
        )}
        {data.bus_failed && (
          <div className="notice">버스 도착 정보를 못 받아 간격으로 보여 드려요</div>
        )}
        {data.delays
          .filter((d) => d.delay_min > 0)
          .map((d) => (
            <div className="delay" key={d.line}>
              지금 {d.line} 평균 {d.delay_min}분 지연
            </div>
          ))}
        {toList({ ...data, upcoming: shown }).map((plan) => (
          <PlanCard
            key={planKey(plan)}
            plan={plan}
            first={plan === upcoming[0]}
            found={found}
            onOpen={() => setOpened(plan)}
          />
        ))}
        {data.no_express && <div className="none">오늘 남은 급행이 없어요</div>}
        {data.upcoming.length > 0 && upcoming.length === 0 && (
          <div className="none">환승 {limit}분 이하인 계획이 없어요</div>
        )}
        {hiddenCount > 0 && (
          <button className="more" onClick={() => setShowAll(!showAll)}>
            {showAll ? '접기' : `더보기 (${hiddenCount}개)`}
          </button>
        )}
        <LevelGuide
          levels={data.levels}
          hasLevel={toList(data).some((p) => p.level !== null)}
          noLevel={toList(data).some((p) => p.level === null && p.transfers.length > 0)}
        />
      </>
    )
  }
}

export default PlanList
