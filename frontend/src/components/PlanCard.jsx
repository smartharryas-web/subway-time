import { duration, lastLeg } from '../words.js'

// "7분 뒤" / "지금" / "3분 전" 처럼 바꿔 주는 함수
function inWords(min) {
  if (min > 0) return `${duration(min)} 뒤`
  if (min === 0) return '지금'
  return `${-min}분 전`
}

// 열차 시각을 얼마나 믿을 수 있는지
function statusText(leg) {
  if (leg.status === 'timetable' || leg.status === 'no_live') return ' · 시간표 기준'
  if (leg.status === 'unknown') return ' · 확인 안 됨'
  return leg.delay_min > 0 ? ` · ${leg.delay_min}분 지연` : ''
}

// 목록의 카드 한 장
function PlanCard({ plan, first, onOpen }) {
  const leg = lastLeg(plan)
  const className =
    'card' + (plan.is_past ? ' past' : '') + (first ? ' first' : '') +
    (leg.status === 'live' ? '' : ' planned')

  return (
    <div className={className} onClick={onOpen}>
      <div>
        <div className="time">{plan.leave_at}</div>
        <div className="sub">{inWords(plan.leave_in_min)}</div>
        <div className="sub">
          {leg.line_short} {leg.board_at}
          {statusText(leg)}
        </div>
      </div>
      <div className="side">
        <span className={`badge ${plan.level}`}>{plan.level}</span>
        <div className="transfer">
          총 환승 시간 <b>{plan.total_transfer_min}분</b>
        </div>
      </div>
    </div>
  )
}

export default PlanCard
