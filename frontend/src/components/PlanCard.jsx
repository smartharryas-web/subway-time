import { Fragment } from 'react'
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

// 카드 오른쪽의 환승 시간. 정해 둔 경로에서만 쓴다 (모두 한 번 갈아탄다)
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

// 찾은 경로의 카드 아래쪽: 마지막 역 도착 시각과 환승역마다 걸리는 시간. 촉박한 환승은 빨간 글자로 보여 준다
// 예) "09:36 김포공항 도착", "총 환승 11분 · 사당 6분, 이촌 5분"
function More({ plan }) {
  const last = lastLeg(plan)
  const slower = plan.transfers.at(-1)?.slower // 먼저 오지만 더 늦게 도착하는 열차들
  return (
    <div className="card-more">
      <div>
        <b>{last.alight_at}</b> {last.alight} 도착
      </div>
      {slower && <div className="faster">먼저 오는 열차보다 {slower.late_min}분 빨라요</div>}
      {plan.transfers.length > 0 && (
        <div>
          총 환승 {plan.total_transfer_min}분 ·{' '}
          {plan.transfers.map((t, i) => (
            <Fragment key={i}>
              {i > 0 && ', '}
              <span className={t.level === '촉박' ? 'keep tight' : 'keep'}>
                {t.station} {t.transfer_min}분
              </span>
            </Fragment>
          ))}
        </div>
      )}
    </div>
  )
}

// 목록의 카드 한 장. found = 길찾기로 찾은 경로인지
function PlanCard({ plan, first, found, onOpen }) {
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
        {!found && plan.transfers.length > 0 && <Transfer plan={plan} />}
      </div>
      {found && <More plan={plan} />}
    </div>
  )
}

export default PlanCard
