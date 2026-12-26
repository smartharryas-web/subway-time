import { duration } from '../words.js'

// 언제 나가야 하는지 알려 주는 문장
function walkText(plan) {
  if (plan.is_past) return `${-plan.leave_in_min}분 전(${plan.leave_at})에 나갔어야 해요`
  if (plan.leave_in_min === 0) return `지금(${plan.leave_at}) 나가세요`
  return `지금부터 ${duration(plan.leave_in_min)} 뒤(${plan.leave_at})에 나가세요`
}

// 경의중앙선 열차가 지금 어디 있는지
function whereText(plan) {
  if (plan.gyeongui_status === 'timetable') return '시간표 기준 · 아직 출발 전이라 지연을 몰라요'
  if (plan.gyeongui_status === 'unknown') return '확인 안 됨 · 늦거나 안 올 수 있어요'
  if (plan.gyeongui_stops_away === 0) return '지금 왕십리에 있음'
  const late = plan.gyeongui_delay_min > 0 ? ` · ${plan.gyeongui_delay_min}분 지연` : ''
  return `현재 ${plan.gyeongui_stops_away}정거장 전 · ${plan.gyeongui_station}${late}`
}

// 카드를 누르면 나오는 상세 화면
function PlanDetail({ plan, onBack }) {
  return (
    <div>
      <span className="back" onClick={onBack}>
        ← 목록
      </span>
      <div className="detail">
        <span className={`badge ${plan.level}`}>환승 {plan.level}</span>
        <div className="big">{plan.leave_at}</div>
        <div className="row">🚶 {walkText(plan)}</div>
        <div className="row">
          👟 총 도보 {plan.total_walk_min}분{' '}
          <span className="hint">
            (역까지 {plan.walk_to_station_min}분 + 환승 {plan.transfer_walk_min}분)
          </span>
        </div>
        <div className="row">
          🚇 5호선 장한평 {plan.line5_at_jangpyeong} → 왕십리 {plan.line5_at_wangsimni}
          <div className="hint">장한평역 여유 {plan.wait_line5_min}분</div>
        </div>
        {/* 환승 = 5호선이 왕십리에 온 때부터 경의중앙선이 왕십리에 올 때까지 */}
        <div className="row">
          🔁 환승 {plan.transfer_min}분 · 왕십리 {plan.line5_at_wangsimni} → {plan.gyeongui_at_wangsimni}
          <div className="hint">
            갈아타러 걷기 {plan.transfer_walk_min}분 + 기다림 {plan.wait_gyeongui_min}분
          </div>
        </div>
        <div className="row">
          🚆 경의중앙선 왕십리 {plan.gyeongui_at_wangsimni}{' '}
          <span className="hint">({whereText(plan)})</span>
        </div>
      </div>
    </div>
  )
}

export default PlanDetail
