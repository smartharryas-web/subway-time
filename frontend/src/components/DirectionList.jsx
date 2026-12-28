import { Fragment, useEffect, useState } from 'react'
import { duration, rideIcon, rideName, SOURCE_TEXT, TIME_LABEL } from '../words.js'
import DirectionDetail from './DirectionDetail.jsx'
import TripPlans from './TripPlans.jsx'

const FIRST_COUNT = 5 // 처음에 보여 줄 경로 수. 나머지는 "더보기"를 누르면 나온다

// 추천 경로 카드 한 장
function DirectionCard({ direction, onOpen }) {
  const count = direction.transfers.length
  return (
    <button className="card direction" onClick={onOpen}>
      <span className="direction-top">
        <span>
          <span className="sub">{TIME_LABEL}</span>
          <span className="time">{duration(direction.total_min)}</span>
        </span>
        <span className="direction-count">{count > 0 ? `환승 ${count}번` : '환승 없음'}</span>
      </span>
      <span className="rides">
        {direction.legs.map((leg, i) => (
          <Fragment key={i}>
            {i > 0 && <span className="arrow">→</span>}
            <span className={`ride ${leg.kind}`}>
              {rideIcon(leg)} {rideName(leg)}
            </span>
          </Fragment>
        ))}
      </span>
      {direction.plan?.ok && <span className="can-watch">나갈 시각을 볼 수 있어요</span>}
    </button>
  )
}

// 추천 경로 목록과 상세 화면. 받은 경로를 보여 주기만 하고, 다시 불러오지 않는다 (하루 한도를 아끼려고)
function DirectionList({ trip, directions, pace, onBack }) {
  const [opened, setOpened] = useState(null) // 눌러 본 경로
  const [watching, setWatching] = useState(false) // 눌러 본 경로의 나갈 시각을 보고 있는지
  const [showAll, setShowAll] = useState(false)

  // 목록 ↔ 상세를 오갈 때 맨 위부터 보여 준다
  // (중괄호로 감싼다: 요즘 브라우저의 scrollTo는 값을 돌려주는데, useEffect가 그 값을 정리 함수로 착각해 화면이 멈춘다)
  useEffect(() => {
    window.scrollTo(0, 0)
  }, [opened, watching])

  if (opened && watching) {
    return <TripPlans trip={trip} direction={opened} pace={pace} onBack={() => setWatching(false)} />
  }

  if (opened) {
    return (
      <div className="wrap">
        <DirectionDetail
          trip={trip}
          direction={opened}
          onBack={() => setOpened(null)}
          onWatch={() => setWatching(true)}
        />
      </div>
    )
  }

  const shown = showAll ? directions : directions.slice(0, FIRST_COUNT)
  const hiddenCount = directions.length - FIRST_COUNT

  return (
    <div className="wrap">
      <button className="back" onClick={onBack}>
        ← 처음으로
      </button>
      <div className="title">
        {trip.start.name} → {trip.end.name} · 추천 경로
      </div>
      {shown.map((d, i) => (
        <DirectionCard key={i} direction={d} onOpen={() => setOpened(d)} />
      ))}
      {hiddenCount > 0 && (
        <button className="more" onClick={() => setShowAll(!showAll)}>
          {showAll ? '접기' : `더보기 (${hiddenCount}개)`}
        </button>
      )}
      <div className="source">{SOURCE_TEXT}</div>
    </div>
  )
}

export default DirectionList
