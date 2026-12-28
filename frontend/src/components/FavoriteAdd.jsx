import { useState } from 'react'
import { NAME_MAX } from '../favorites.js'

// 고른 출발·도착을 즐겨찾기에 추가하는 버튼과 이름 칸
// 이름은 직접 적는다. 길찾기가 준 장소 이름은 저장하면 안 되므로 미리 채워 두지 않는다
function FavoriteAdd({ exists, disabled, onAdd }) {
  const [open, setOpen] = useState(false)
  const [name, setName] = useState('')

  if (exists) return <div className="favorite-added">⭐ 즐겨찾기에 있어요</div>
  if (!open) {
    return (
      <button className="favorite-add" disabled={disabled} onClick={() => setOpen(true)}>
        ⭐ 즐겨찾기에 추가
      </button>
    )
  }

  function submit(e) {
    e.preventDefault()
    if (name.trim()) onAdd(name)
  }

  return (
    <form className="place favorite-form" onSubmit={submit}>
      <label className="place-label" htmlFor="favorite-name">
        즐겨찾기 이름
      </label>
      <div className="place-line">
        <input
          id="favorite-name"
          type="text"
          autoFocus
          autoComplete="off"
          enterKeyHint="done"
          maxLength={NAME_MAX}
          placeholder="예) 학교 → 약속 장소"
          value={name}
          onChange={(e) => setName(e.target.value)}
        />
        <button type="submit" disabled={!name.trim()}>
          추가
        </button>
      </div>
      <div className="hint favorite-hint">이름과 내가 친 검색어가 이 브라우저에만 저장돼요</div>
    </form>
  )
}

export default FavoriteAdd
