// 촉박 / 적당 / 여유를 나누는 기준. 숫자는 서버(config.py)에서 받는다
function LevelGuide({ levels }) {
  const { tight_under_min: tight, relaxed_from_min: relaxed } = levels

  return (
    <div className="guide">
      갈아탈 때 기다리는 시간 기준: <span>촉박 {tight}분 미만</span> ·{' '}
      <span>
        적당 {tight}~{relaxed}분 미만
      </span>{' '}
      · <span>여유 {relaxed}분 이상</span>
      <div>실시간 위치에 따라 바뀔 수 있어요</div>
    </div>
  )
}

export default LevelGuide
