import { directionError, SOURCE_TEXT } from '../words.js'
import FavoriteAdd from './FavoriteAdd.jsx'
import PlaceInput from './PlaceInput.jsx'

// 출발·도착을 고르고 "경로 찾기"를 누르는 칸
// trip = { start, end }, busy = 무언가 찾는 중, finding = 이 버튼으로 찾는 중, error = 실패한 종류
// seeds = 즐겨찾기의 장소를 못 찾아 다시 고를 때, 칸에 미리 채울 것 { round, start, end }
function DirectionSearch({ trip, busy, finding, error, seeds, saved, canAdd, onTripChange, onFind, onAddFavorite }) {
  const both = trip.start && trip.end
  return (
    <div className="search">
      {['start', 'end'].map((side) => (
        <PlaceInput
          key={`${side}${seeds.round}`}
          label={side === 'start' ? '출발' : '도착'}
          place={trip[side]}
          seed={seeds[side]}
          disabled={busy}
          onChange={(place) => onTripChange(side, place)}
        />
      ))}
      <button className="go" disabled={busy || !both} onClick={onFind}>
        {finding ? '찾는 중…' : '경로 찾기'}
      </button>
      {both && <FavoriteAdd key={`${trip.start.id}/${trip.end.id}`} exists={saved} disabled={busy || !canAdd} onAdd={onAddFavorite} />}
      {error && (
        <div className="notice" role="alert">
          {directionError(error)}
        </div>
      )}
      <div className="source">{SOURCE_TEXT}</div>
    </div>
  )
}

export default DirectionSearch
