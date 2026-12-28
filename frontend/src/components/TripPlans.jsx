import { useCallback, useState } from 'react'
import { getTripPlans } from '../api.js'
import { duration, rideName, SOURCE_TEXT } from '../words.js'
import PlanList from './PlanList.jsx'

const WALK_HIGHEST = 60 // 서버(main.py의 my_walk_min)와 같아야 한다

// "역까지 약 14분으로 계산했어요 [바꾸기]". 자동으로 구한 시간이고, 원하는 사람만 −/+로 고친다
// auto = 서버가 자동으로 구한 값인지, min = 지금 계산에 쓰는 시간(분)
function WalkBar({ min, auto, open, onOpen, onChange, onReset }) {
  return (
    <div className="walkbar">
      <div className="walkbar-line">
        <span>
          역까지 {auto ? '약 ' : ''}
          {duration(min)}으로 계산했어요
        </span>
        <button aria-expanded={open} onClick={onOpen}>
          {open ? '닫기' : '바꾸기'}
        </button>
      </div>
      {open && (
        <>
          <div className="walkbar-edit">
            <button aria-label="1분 줄이기" disabled={min <= 0} onClick={() => onChange(Math.min(min - 1, WALK_HIGHEST))}>
              −
            </button>
            <b>{min}분</b>
            <button aria-label="1분 늘리기" disabled={min >= WALK_HIGHEST} onClick={() => onChange(min + 1)}>
              +
            </button>
            {!auto && (
              <button className="walkbar-reset" onClick={onReset}>
                자동으로
              </button>
            )}
          </div>
          <div className="hint">출발지에서 승강장까지, 내 걸음으로 걸리는 시간이에요. 고친 값은 저장하지 않아요</div>
        </>
      )}
    </div>
  )
}

// 추천 경로 하나의 나갈 시각. 목록과 상세는 정해 둔 경로와 같은 화면(PlanList)을 쓴다
// 경로는 화면이 떠 있는 동안만 들고 있고, 30초마다 계산만 다시 부탁한다 (길찾기는 다시 부르지 않는다)
function TripPlans({ trip, direction, pace, onBack }) {
  const [myWalk, setMyWalk] = useState(null) // 직접 고친 시간(분). null이면 자동
  const [editing, setEditing] = useState(false)
  const ask = useCallback(() => getTripPlans(direction, pace, myWalk), [direction, pace, myWalk])

  function top(data) {
    const min = myWalk ?? data?.first_walk?.min
    return (
      <>
        <div className="via">{direction.legs.map(rideName).join(' → ')}</div>
        {min !== undefined && (
          <WalkBar
            min={min}
            auto={myWalk === null}
            open={editing}
            onOpen={() => setEditing(!editing)}
            onChange={setMyWalk}
            onReset={() => setMyWalk(null)}
          />
        )}
      </>
    )
  }

  return (
    <PlanList
      from={trip.start.name}
      to={trip.end.name}
      ask={ask}
      backText="← 경로 상세"
      onBack={onBack}
      top={top}
      source={SOURCE_TEXT}
      found
    />
  )
}

export default TripPlans
