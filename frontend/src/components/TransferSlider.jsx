// 화면 아래에 고정된 막대: 환승 시간이 긴 계획을 거른다
// range = 막대 범위 {min, max}, limit = 고른 값(null이면 전체), warning = 막대 위 안내 문구
function TransferSlider({ range, limit, warning, onChange }) {
  const label = limit === null ? '환승 시간 전체 보기' : `환승 ${limit}분 이하만 보기`

  function move(e) {
    const value = Number(e.target.value)
    onChange(value >= range.max ? null : value) // 맨 오른쪽은 전체
  }

  return (
    <div className="slider">
      {warning && <div className="slider-warning">{warning}</div>}
      <div className="slider-label">{label}</div>
      <div className="slider-line">
        <span>{range.min}분</span>
        <input
          type="range"
          aria-label="환승 시간 거르기"
          aria-valuetext={label}
          min={range.min}
          max={range.max}
          step={1}
          value={limit ?? range.max}
          onChange={move}
        />
        <span>전체</span>
      </div>
    </div>
  )
}

export default TransferSlider
