import { busLeg, duration, everyText, lastLeg, legName } from '../words.js'

// "7분 뒤" / "지금" / "3분 전" 처럼 바꿔 주는 함수
function inWords(min) {
  if (min > 0) return `${duration(min)} 뒤`
  if (min === 0) return '지금'
  return `${-min}분 전`
}

// 열차나 버스의 시각을 얼마나 믿을 수 있는지
function statusText(leg) {
  if (leg.status === 'timetable' || leg.status === 'no_live') return ' · 시간표 기준'
  if (leg.status === 'unknown') return ' · 확인 안 됨'
  if (leg.kind === 'bus') return leg.stops_away > 0 ? ` · ${leg.stops_away}정류장 전` : ' · 곧 도착'
  return leg.delay_min > 0 ? ` · ${leg.delay_min}분 지연` : ''
}

// 구간 한 줄. 예) "경의중앙 12:36 · 2분 지연", "502번 10:31 · 3정류장 전", "버스 약 3분마다"
function legText(leg) {
  if (leg.every) return everyText(leg)
  return `${legName(leg, true)} ${leg.board_at}${statusText(leg)}`
}

// 카드 오른쪽의 환승 시간
function Transfer({ plan }) {
  const [transfer] = plan.transfers
  if (plan.total_transfer_min === null) {
    return (
      <div className="transfer">
        환승 걷기 <b>{transfer.walk_min}분</b>+ 기다림
      </div>
    )
  }
  return (
    <div className="transfer">
      총 환승 시간 <b>{plan.total_transfer_min}분</b>
      {transfer.wait_kind === 'estimated' && '추정'}
    </div>
  )
}

// 목록의 카드 한 장
function PlanCard({ plan, first, onOpen }) {
  const bus = busLeg(plan)
  const legs = bus ? plan.legs : [lastLeg(plan)] // 버스가 있으면 두 구간을 모두 보여 준다
  const sure = (bus ?? lastLeg(plan)).status === 'live' // 아니면 점선 테두리
  const className =
    'card' + (plan.is_past ? ' past' : '') + (first ? ' first' : '') + (sure ? '' : ' planned')

  return (
    <div className={className} onClick={onOpen}>
      <div>
        {plan.leave_at ? (
          <>
            <div className="time">{plan.leave_at}</div>
            <div className="sub">{inWords(plan.leave_in_min)}</div>
          </>
        ) : (
          <>
            <div className="time">
              {bus.board_by}
              <small>까지</small>
            </div>
            <div className="sub">버스를 타면 돼요</div>
          </>
        )}
        {legs.map((leg, i) => (
          <div className="sub" key={i}>
            {legText(leg)}
          </div>
        ))}
      </div>
      <div className="side">
        {plan.level && <span className={`badge ${plan.level}`}>{plan.level}</span>}
        {plan.transfers.length > 0 && <Transfer plan={plan} />}
      </div>
    </div>
  )
}

export default PlanCard
