// "7분 뒤" / "지금" / "3분 전" 처럼 바꿔 주는 함수
function inWords(min) {
  if (min > 0) return `${min}분 뒤`
  if (min === 0) return '지금'
  return `${-min}분 전`
}

// 목록의 카드 한 장
function PlanCard({ plan, first, onOpen }) {
  const className = 'card' + (plan.is_past ? ' past' : '') + (first ? ' first' : '')

  return (
    <div className={className} onClick={onOpen}>
      <div>
        <div className="time">{plan.leave_at}</div>
        <div className="sub">
          {inWords(plan.leave_in_min)} · 경의중앙 {plan.gyeongui_at_wangsimni}
        </div>
      </div>
      <span className={`badge ${plan.level}`}>{plan.level}</span>
    </div>
  )
}

export default PlanCard
