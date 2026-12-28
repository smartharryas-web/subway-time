import { Fragment } from 'react'
import { duration, rideIcon, rideName, SOURCE_TEXT, TIME_LABEL } from '../words.js'

// 환승 걷기 한 줄. walk_min이 null이면 시간을 모르는 것이다
function walkText(min) {
  if (min === null) return '환승 걷기 시간은 알 수 없어요'
  return min === 0 ? '내린 곳에서 바로 갈아타요' : `환승 걷기 ${duration(min)}`
}

// 추천 경로를 누르면 나오는 상세 화면
// plan = 나갈 시각을 볼 수 있는지 { ok, reason }. 서버에서 이 기능이 꺼져 있으면 없다
function DirectionDetail({ trip, direction, onBack, onWatch }) {
  const { plan } = direction
  return (
    <div>
      <button className="back" onClick={onBack}>
        ← 추천 경로
      </button>
      <div className="title">
        {trip.start.name} → {trip.end.name}
      </div>
      <div className="detail">
        <div className="hint">{TIME_LABEL}</div>
        <div className="big">{duration(direction.total_min)}</div>
        {!plan && <div className="soon">이 경로의 실시간 나갈 시각은 준비 중이에요</div>}
        {plan?.ok && (
          <button className="go watch" onClick={onWatch}>
            나갈 시각 보기
          </button>
        )}
        {plan && !plan.ok && (
          <div className="soon">
            <b>아직 이 경로의 시각은 볼 수 없어요</b>
            <div>{plan.reason}</div>
          </div>
        )}
        {/* 구간 → 환승 → 구간 순서로 그린다. 환승 i는 구간 i 바로 다음이다 */}
        {direction.legs.map((leg, i) => {
          const transfer = direction.transfers[i]
          const next = direction.legs[i + 1]
          return (
            <Fragment key={i}>
              <div className="row">
                {rideIcon(leg)} <b>{rideName(leg)}</b> · {duration(leg.ride_min)}
                <div>
                  {leg.board} → {leg.alight}
                </div>
                {leg.lines.length > 1 && (
                  <div className="hint">이 구간을 다니는 노선: {leg.lines.join(', ')}</div>
                )}
              </div>
              {transfer && (
                <div className="row">
                  🔁 {walkText(transfer.walk_min)}
                  {leg.alight !== next.board && (
                    <div className="hint">
                      {leg.alight} → {next.board}
                    </div>
                  )}
                </div>
              )}
            </Fragment>
          )
        })}
        {direction.outer_walk_min > 0 && (
          <div className="row">
            🚶 처음과 마지막에 걷기: 합쳐서 {duration(direction.outer_walk_min)}
          </div>
        )}
      </div>
      <div className="guide">
        시간은 모두 {TIME_LABEL}이에요. 분으로 반올림해서, 더하면 총 시간과 조금 다를 수 있어요.
      </div>
      <div className="source">{SOURCE_TEXT}</div>
    </div>
  )
}

export default DirectionDetail
