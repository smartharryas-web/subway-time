// 촉박 / 적당 / 여유를 나누는 기준. 숫자는 서버(config.py)에서 받는다
// hasLevel = 등급이 붙은 계획이 있는지, noLevel = 등급이 없는 계획이 있는지 (버스가 들어간 경로)
function LevelGuide({ levels, hasLevel, noLevel }) {
  const { tight_under_min: tight, relaxed_from_min: relaxed } = levels

  return (
    <div className="guide">
      {hasLevel && (
        <>
          갈아탈 때 기다리는 시간 기준: <span>촉박 {tight}분 미만</span> ·{' '}
          <span>
            적당 {tight}~{relaxed}분 미만
          </span>{' '}
          · <span>여유 {relaxed}분 이상</span>
        </>
      )}
      {noLevel && <div>버스 시각을 아직 모르거나 도착을 추정한 계획에는 촉박·적당·여유를 표시하지 않아요</div>}
      <div>실시간 정보에 따라 바뀔 수 있어요</div>
    </div>
  )
}

export default LevelGuide
