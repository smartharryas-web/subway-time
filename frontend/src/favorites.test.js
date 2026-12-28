// 즐겨찾기 저장 규칙 테스트. 실행(frontend 폴더에서): npm test
import assert from 'node:assert/strict'
import { beforeEach, test } from 'node:test'
import {
  defaultFavorites, favoriteKey, loadFavorites, makeFavorite, moveFavorite, restoreDefaults, samePlace, saveFavorites,
} from './favorites.js'

let box
const storage = {
  getItem: (k) => box[k] ?? null,
  setItem: (k, v) => { box[k] = v },
  removeItem: (k) => { delete box[k] },
}
const use = (value) => Object.defineProperty(globalThis, 'localStorage', { value, configurable: true })
beforeEach(() => {
  box = {}
  use(storage)
})

const ROUTES = [{ id: 'a', from: '가', to: '나' }, { id: 'b', from: '다', to: '라' }]
const place = (id, query) => ({ id, query, name: '비밀건물', address: '비밀주소', lat: 37.123, lng: 127.456 })
const TRIP = { start: place('1', '학교'), end: place('2', '약속') }

test('저장한 것을 다시 읽으면 똑같다', () => {
  const items = [...defaultFavorites(ROUTES), makeFavorite(' 학교 → 약속 ', TRIP)]
  assert.equal(saveFavorites(items), true)
  assert.deepEqual(loadFavorites(), items)
  assert.equal(items[2].name, '학교 → 약속')
})

test('카카오가 준 이름, 주소, 좌표는 저장하지 않는다', () => {
  saveFavorites([makeFavorite('이름', TRIP)])
  assert.doesNotMatch(box.favorites, /비밀|37\.123|127\.456|name":"비/)
  assert.deepEqual(Object.keys(JSON.parse(box.favorites)[0].start).sort(), ['id', 'query'])
})

test('저장한 적이 없거나 통째로 깨졌으면 null (기본 경로를 보여 준다)', () => {
  for (const broken of [undefined, '{', 'null', '3', '{"a":1}', '"글자"']) {
    box = broken === undefined ? {} : { favorites: broken }
    assert.equal(loadFavorites(), null)
  }
})

test('일부만 깨졌으면 나머지는 살리고, 모두 지운 것은 빈 목록으로 기억한다', () => {
  const good = makeFavorite('이름', TRIP)
  const bad = [null, 1, {}, { type: 'route' }, { ...good, name: '' }, { ...good, name: '가'.repeat(31) }, { ...good, start: null },
    { ...good, key: 'x', end: { query: 5, id: '1' } }]
  box.favorites = JSON.stringify([...bad, good, good, { type: 'route', id: 'a' }])
  assert.deepEqual(loadFavorites(), [good, { type: 'route', id: 'a' }]) // 같은 것이 두 번이면 하나만
  saveFavorites([])
  assert.deepEqual(loadFavorites(), [])
})

test('브라우저가 저장을 막아도 멈추지 않는다', () => {
  const blocked = () => { throw new Error('막힘') }
  use({ getItem: blocked, setItem: blocked, removeItem: blocked })
  assert.equal(loadFavorites(), null)
  assert.equal(saveFavorites([]), false)
})

test('기본 경로 되돌리기는 없는 것만 끝에 넣는다', () => {
  const mine = makeFavorite('이름', TRIP)
  const next = restoreDefaults([{ type: 'route', id: 'b' }, mine], ROUTES)
  assert.deepEqual(next.map(favoriteKey), ['route:b', `search:${mine.key}`, 'route:a'])
  assert.deepEqual(restoreDefaults(next, ROUTES), next)
})

test('순서 바꾸기는 끝을 넘지 않는다', () => {
  assert.deepEqual(moveFavorite([1, 2, 3], 2, -1), [1, 3, 2])
  assert.deepEqual(moveFavorite([1, 2, 3], 0, -1), [1, 2, 3])
  assert.deepEqual(moveFavorite([1, 2, 3], 2, 1), [1, 2, 3])
})

test('ID가 같은 장소만 고른다', () => {
  const places = [place('9', undefined), place('1', undefined)]
  assert.equal(samePlace(places, { query: '학교', id: '1' }).id, '1')
  assert.equal(samePlace(places, { query: '학교', id: '1' }).query, '학교')
  assert.equal(samePlace(places, { query: '학교', id: '5' }), null)
  assert.equal(samePlace(places, { query: '학교', id: null }), null)
})
