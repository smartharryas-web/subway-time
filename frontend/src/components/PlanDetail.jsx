import { Fragment } from 'react'
import { duration } from '../words.js'

// 언제 나가야 하는지 알려 주는 문장
function walkText(plan) {
  if (plan.is_past) return `${-plan.leave_in_min}분 전(${plan.leave_at})에 나갔어야 해요`
  if (plan.leave_in_min === 0) return `지금(${plan.leave_at}) 나가세요`
  return `지금부터 ${duration(plan.leave_in_min)} 뒤(${plan.leave_at})에 나가세요`
}

// 갈아탈 열차가 지금 어디 있는지
function whereText(leg) {
  if (leg.status === 'timetable') return '시간표 기준 · 아직 출발 전이라 지연을 몰라요'
  if (leg.status === 'no_live') return '시간표 기준 · 실시간 정보를 못 받아 지연을 몰라요'
  if (leg.status === 'unknown') return '확인 안 됨 · 늦거나 안 올 수 있어요'
  if (leg.stops_away === 0) return `지금 ${leg.board}에 있음`
  const late = leg.delay_min > 0 ? ` · ${leg.delay_min}분 지연` : ''
  return `현재 ${leg.stops_away}정거장 전 · ${leg.station}${late}`
}

// 타는 구간 한 줄. 첫 구간에는 승강장 여유를, 갈아탄 뒤의 구간에는 열차 위치를 함께 보여 준다
function LegRow({ leg, isFirst, bufferMin }) {
  return (
    <div className="row">
      {leg.icon} {leg.line} {leg.board} {leg.board_at}
      {leg.alight_at && ` → ${leg.alight} ${leg.alight_at}`}
      {isFirst ? (
        <div className="hint">
          {leg.board}역 여유 {bufferMin}분
          {leg.status === 'no_live' && ` · ${whereText(leg)}`}
        </div>
      ) : (
        <>
          {' '}
          <span className="hint">({whereText(leg)})</span>
        </>
      )}
    </div>
  )
}

// 환승 한 줄. 환승 = before 열차가 환승역에 온 때부터 after 열차가 환승역에 올 때까지
function TransferRow({ transfer, before, after }) {
  return (
    <div className="row">
      🔁 환승 {transfer.transfer_min}분 · {transfer.station} {before.alight_at} → {after.board_at}
      <div className="hint">
        갈아타러 걷기 {transfer.walk_min}분 + 기다림 {transfer.wait_min}분
      </div>
    </div>
  )
}

// 카드를 누르면 나오는 상세 화면
function PlanDetail({ plan, onBack }) {
  const walks = [
    `역까지 ${plan.walk_to_station_min}분`,
    ...plan.transfers.map((t) => `환승 ${t.walk_min}분`),
  ]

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
          👟 총 도보 {plan.total_walk_min}분 <span className="hint">({walks.join(' + ')})</span>
        </div>
        {/* 구간 → 환승 → 구간 순서로 그린다. 환승 i는 구간 i 바로 다음이다 */}
        {plan.legs.map((leg, i) => (
          <Fragment key={i}>
            <LegRow leg={leg} isFirst={i === 0} bufferMin={plan.buffer_min} />
            {plan.transfers[i] && (
              <TransferRow transfer={plan.transfers[i]} before={leg} after={plan.legs[i + 1]} />
            )}
          </Fragment>
        ))}
      </div>
    </div>
  )
}

export default PlanDetail
