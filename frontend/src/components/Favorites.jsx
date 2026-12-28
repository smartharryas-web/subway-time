import { useState } from 'react'
import { favoriteKey, moveFavorite, restoreDefaults } from '../favorites.js'

// 즐겨찾기 목록. 누르면 바로 열리고, [편집]을 누르면 지우기와 순서 바꾸기가 나온다
// items = 즐겨찾기들, routes = 서버에서 받은 기본 경로들(아직 못 받았으면 빈 목록)
// opening = 지금 찾고 있는 즐겨찾기의 이름표, saved = 브라우저에 저장됐는지
function Favorites({ items, routes, loading, opening, busy, error, saved, onChange, onOpen }) {
  const [editing, setEditing] = useState(false)
  const [removed, setRemoved] = useState(null) // 방금 지운 것 { item, index }. 잘못 눌렀을 때 되돌린다

  const routeOf = (item) => routes.find((r) => r.id === item.id)
  function nameOf(item) {
    if (item.type === 'search') return item.name
    const route = routeOf(item)
    return route ? `${route.from} → ${route.to}` : '…'
  }
  // 서버에서 없어진 기본 경로는 보여 주지 않는다. 아직 받는 중이면 "…"로 자리를 둔다
  const shown = items.filter((item) => item.type === 'search' || routes.length === 0 || routeOf(item))
  const missing = restoreDefaults(shown, routes).length > shown.length

  function change(next) {
    setRemoved(null)
    onChange(next)
  }

  function remove(index) {
    change(shown.filter((_, i) => i !== index))
    setRemoved({ item: shown[index], index })
  }

  function undo() {
    change([...shown.slice(0, removed.index), removed.item, ...shown.slice(removed.index)])
  }

  return (
    <section>
      <div className="section favorites-top">
        <h2>즐겨찾기</h2>
        {(shown.length > 0 || editing) && (
          <button
            aria-pressed={editing}
            onClick={() => {
              setEditing(!editing)
              setRemoved(null)
            }}
          >
            {editing ? '완료' : '편집'}
          </button>
        )}
      </div>

      <div className="routes">
        {shown.map((item, i) => {
          const key = favoriteKey(item)
          const name = nameOf(item)
          if (editing) {
            return (
              <div className="route favorite-edit" key={key}>
                <span>{name}</span>
                <button aria-label={`${name} 위로`} disabled={i === 0} onClick={() => change(moveFavorite(shown, i, -1))}>
                  ↑
                </button>
                <button
                  aria-label={`${name} 아래로`}
                  disabled={i === shown.length - 1}
                  onClick={() => change(moveFavorite(shown, i, 1))}
                >
                  ↓
                </button>
                <button className="favorite-remove" aria-label={`${name} 지우기`} onClick={() => remove(i)}>
                  지우기
                </button>
              </div>
            )
          }
          return (
            <button
              className="route"
              key={key}
              disabled={item.type === 'search' ? busy : !routeOf(item)}
              onClick={() => onOpen(item, routeOf(item))}
            >
              {name}
              {opening === key && <span className="hint"> · 찾는 중…</span>}
            </button>
          )
        })}
        {loading && <div className="route">…</div>}
        {!loading && shown.length === 0 && (
          <div className="favorites-empty">
            아직 즐겨찾기가 없어요. 위에서 출발과 도착을 고르고 <b>⭐ 즐겨찾기에 추가</b>를 누르면 여기에 생겨요.
          </div>
        )}
      </div>

      {error && (
        <div className="notice favorites-notice" role="alert">
          {error}
        </div>
      )}
      {!saved && (
        <div className="notice favorites-notice" role="alert">
          이 브라우저에 저장하지 못했어요. 화면을 닫으면 바뀐 즐겨찾기가 사라져요.
        </div>
      )}
      {removed && (
        <div className="favorites-undo" role="status">
          <span>“{nameOf(removed.item)}” 지웠어요</span>
          <button onClick={undo}>되돌리기</button>
        </div>
      )}
      {(editing || shown.length === 0) && missing && (
        <button className="favorites-restore" onClick={() => change(restoreDefaults(shown, routes))}>
          기본 경로 되돌리기
        </button>
      )}
    </section>
  )
}

export default Favorites
