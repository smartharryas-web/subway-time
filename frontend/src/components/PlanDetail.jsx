import { Fragment } from 'react'
import { busLeg, duration, everyText, legName } from '../words.js'

// 언제 나가야 하는지 알려 주는 문장
function walkText(plan) {
  if (plan.leave_at === null) return `늦어도 ${busLeg(plan).board_by}까지는 버스를 타세요`
  if (plan.is_past) return `${-plan.leave_in_min}분 전(${plan.leave_at})에 나갔어야 해요`
  if (plan.leave_in_min === 0) return `지금(${plan.leave_at}) 나가세요`
  return `지금부터 ${duration(plan.leave_in_min)} 뒤(${plan.leave_at})에 나가세요`
}

// 갈아탈 열차나 버스가 지금 어디 있는지
function whereText(leg) {
  if (leg.status === 'timetable') return '시간표 기준 · 아직 출발 전이라 지연을 몰라요'
  if (leg.status === 'no_live') return '시간표 기준 · 실시간 정보를 못 받아 지연을 몰라요'
  if (leg.status === 'unknown') return '확인 안 됨 · 늦거나 안 올 수 있어요'
  if (leg.kind === 'bus') return leg.stops_away > 0 ? `현재 ${leg.stops_away}정류장 전` : '곧 도착'
  if (leg.stops_away === 0) return `지금 ${leg.board}에 있음`
  const late = leg.delay_min > 0 ? ` · ${leg.delay_min}분 지연` : ''
  return `현재 ${leg.stops_away}정거장 전 · ${leg.station}${late}`
}

// 언제 올지 모르는 버스 구간. 시각 대신 간격과 탈 수 있는 노선을 보여 준다
function EveryRow({ leg }) {
  return (
    <div className="row">
      {leg.icon} {everyText(leg)}
      <div>
        {leg.board} → {leg.alight}
      </div>
      <div className="hint">
        {leg.every.check_hours
          ? '첫차 전이거나 막차 뒤일 수 있어요. 버스 앱에서 확인해 주세요'
          : '아래 버스 중 먼저 오는 것을 타세요'}
      </div>
      <div className="hint">
        평일 배차간격:{' '}
        {leg.every.lines.map((x, i) => (
          <Fragment key={x.line}>
            {i > 0 && ' · '}
            <span className="keep">
              {x.line}번 {x.every_min}분
            </span>
          </Fragment>
        ))}
      </div>
    </div>
  )
}

// 타는 구간 한 줄. 첫 구간에는 기다리는 여유를, 갈아탄 뒤의 구간에는 지금 위치를 함께 보여 준다
// isOnly = 갈아타지 않는 경로. 구간이 하나뿐이라 여유와 위치를 모두 보여 준다
function LegRow({ leg, isFirst, isOnly, bufferMin }) {
  if (leg.every) return <EveryRow leg={leg} />
  const isBus = leg.kind === 'bus'
  return (
    <div className="row">
      {leg.icon} {legName(leg)} {leg.board} {leg.board_at}
      {leg.alight_at && ` → ${leg.alight} ${leg.alight_at}${leg.alight_estimated ? '쯤' : ''}`}
      {isFirst ? (
        <div className="hint">
          {isBus ? '정류장' : leg.board.endsWith('역') ? leg.board : `${leg.board}역`} 여유 {bufferMin}분
          {(isBus || isOnly || leg.status === 'no_live') && ` · ${whereText(leg)}`}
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

// 환승 한 줄. 환승 = before가 환승역에 온 때부터 after가 환승역에 올 때까지
// 버스가 언제 올지 모르면 아는 쪽의 시각만 보여 준다
// tightest = 여러 번 갈아탈 때 가장 촉박한 환승인지. 그 줄만 색을 넣어 눈에 띄게 한다
function TransferRow({ transfer, before, after, many, tightest }) {
  if (transfer.wait_kind === 'every') {
    return (
      <div className="row">
        🔁 환승 걷기 {transfer.walk_min}분 + 기다림 · {transfer.station}{' '}
        {before.alight_at ? `${before.alight_at} 도착` : `${after.board_at} 출발`}
        <div className="hint">버스가 언제 올지 아직 몰라서 기다리는 시간은 알 수 없어요</div>
      </div>
    )
  }
  const estimated = transfer.wait_kind === 'estimated'
  return (
    <div className={tightest ? 'row tightest' : 'row'}>
      {many && <span className={`badge small ${transfer.level}`}>{transfer.level}</span>}
      🔁 환승 {transfer.transfer_min}분{estimated && ' (추정)'} · {transfer.station} {before.alight_at}
      {estimated && '쯤'}
      {after.board_at && ` → ${after.board_at}`}
      <div className="hint">
        갈아타러 걷기 {transfer.walk_min}분 + 기다림 {transfer.wait_min}분
      </div>
      {transfer.slower && (
        <div className="slower">
          {transfer.slower.board_at.join(', ')} 열차는 먼저 와도 {transfer.slower.late_min}분 늦게 도착해요. 보내고{' '}
          {after.board_at} 열차를 타세요
        </div>
      )}
      {estimated && (
        <div className="hint">버스가 오래 걸릴 때로 잡았어요. 일찍 내리면 앞 열차를 탈 수도 있어요</div>
      )}
    </div>
  )
}

// 카드를 누르면 나오는 상세 화면
function PlanDetail({ plan, onBack }) {
  const walks = [
    `${plan.legs[0].kind === 'bus' ? '정류장' : '역'}까지 ${plan.walk_to_station_min}분`,
    ...plan.transfers.map((t) => `환승 ${t.walk_min}분`),
  ]

  const many = plan.transfers.length > 1
  // 가장 촉박한 환승 = 전체 등급과 등급이 같은 것 중 기다림이 가장 짧은 것. 모두 여유로우면 표시하지 않는다
  const shortest = Math.min(...plan.transfers.map((t) => t.wait_min))
  const isTightest = (t) => many && plan.level !== '여유' && t.level === plan.level && t.wait_min === shortest
  const tightest = plan.transfers.find(isTightest)
  // 예) "환승 적당", 여러 번이면 "왕십리 환승 촉박" 또는 "환승 모두 여유"
  const levelText = tightest ? `${tightest.station} 환승 ${plan.level}` : many ? `환승 모두 ${plan.level}` : `환승 ${plan.level}`

  return (
    <div>
      <span className="back" onClick={onBack}>
        ← 목록
      </span>
      <div className="detail">
        {plan.level && <span className={`badge ${plan.level}`}>{levelText}</span>}
        <div className="big">
          {plan.leave_at ?? (
            <>
              {busLeg(plan).board_by}
              <small>까지 버스 타기</small>
            </>
          )}
        </div>
        <div className="row">🚶 {walkText(plan)}</div>
        <div className="row">
          👟 총 도보 {plan.total_walk_min}분 <span className="hint">({walks.join(' + ')})</span>
        </div>
        {/* 구간 → 환승 → 구간 순서로 그린다. 환승 i는 구간 i 바로 다음이다 */}
        {plan.legs.map((leg, i) => (
          <Fragment key={i}>
            <LegRow leg={leg} isFirst={i === 0} isOnly={plan.legs.length === 1} bufferMin={plan.buffer_min} />
            {plan.transfers[i] && (
              <TransferRow transfer={plan.transfers[i]} before={leg} after={plan.legs[i + 1]} many={many}
                tightest={isTightest(plan.transfers[i])} />
            )}
          </Fragment>
        ))}
      </div>
    </div>
  )
}

export default PlanDetail
