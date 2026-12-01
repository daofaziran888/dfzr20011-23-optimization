<template>
  <section class="page patrol-page" data-testid="patrol-view">
    <header class="page-head">
      <div>
        <h2>巡护续做</h2>
        <p class="page-desc">刷新路线或重新进入前台时，按上次巡护导航位置恢复；接续凭据以现场已同步记录为准。</p>
      </div>
      <div class="page-actions">
        <span v-if="!onlineStatus" class="offline-badge">离线模式</span>
        <button v-if="state" class="btn" type="button" data-testid="refresh-route" @click="refreshRoute">刷新路线</button>
      </div>
    </header>

    <p v-if="restoreNotice" class="notice" data-testid="restore-notice">{{ restoreNotice }}</p>
    <p v-if="message" class="notice ok" data-testid="patrol-message">{{ message }}</p>
    <p v-if="errorMessage" class="notice error" data-testid="patrol-error">{{ errorMessage }}</p>

    <!-- 开班 -->
    <div v-if="!state" class="card" data-testid="start-panel">
      <h3>开始巡护</h3>
      <div class="form-grid">
        <label class="field">
          <span>巡护路线</span>
          <select v-model.number="startForm.routeId" data-testid="start-route">
            <option v-for="route in routes" :key="route.id" :value="Number(route.id)">
              {{ route['路线名称'] }}（{{ route['起止点位'] }}）
            </option>
          </select>
        </label>
        <label class="field">
          <span>班次名称</span>
          <input v-model="startForm.shift" data-testid="start-shift" placeholder="如 2026-12-01 早班" />
        </label>
        <label class="field">
          <span>巡护员</span>
          <input v-model="startForm.officer" data-testid="start-officer" placeholder="姓名" />
        </label>
      </div>
      <button class="btn primary" type="button" data-testid="start-round" :disabled="busy" @click="start">
        {{ busy ? '开班中…' : '开始 / 继续巡护' }}
      </button>
    </div>

    <template v-else>
      <!-- 班次状态 -->
      <div class="card" data-testid="round-panel">
        <div class="round-head">
          <div>
            <strong>{{ state.班次.班次名称 }}</strong>
            <span class="muted"> · {{ state.班次.巡护路线 }} · {{ state.班次.巡护员 }}</span>
          </div>
          <span class="badge" :class="state.班次.status === '进行中' ? 'doing' : 'done'">{{ state.班次.status }}</span>
        </div>
        <div class="round-meta">
          <span>进度：已核对 {{ state.进度.已核对 }}/{{ state.进度.总数 }} 桩</span>
          <span v-if="state.班次.status === '进行中'">当前第 {{ state.当前序号 }} 桩</span>
          <span class="credential" data-testid="credential">接续凭据 {{ state.接续凭据 }} ✓ 与现场已同步记录一致</span>
        </div>
      </div>

      <!-- 定位 -->
      <div class="card" data-testid="position-panel">
        <h3>当前定位</h3>
        <div class="form-grid">
          <label class="field">
            <span>纬度</span>
            <input v-model="position.lat" data-testid="pos-lat" inputmode="decimal" placeholder="32.625" />
          </label>
          <label class="field">
            <span>经度</span>
            <input v-model="position.lng" data-testid="pos-lng" inputmode="decimal" placeholder="117.270833" />
          </label>
          <label class="field">
            <span>精度（米）</span>
            <input v-model="position.accuracy" data-testid="pos-accuracy" inputmode="decimal" placeholder="15" />
          </label>
        </div>
        <div class="page-actions">
          <button class="btn" type="button" data-testid="locate" @click="locate">获取定位</button>
          <button v-if="currentWaypoint" class="btn ghost" type="button" data-testid="fill-target" @click="fillTarget">
            填入导航目标坐标
          </button>
        </div>
        <p v-if="lowAccuracy" class="notice warn" data-testid="low-accuracy">
          定位精度 {{ position.accuracy }}m 过低（要求 ≤50m），不能跳过现场确认，请待定位稳定。
        </p>
        <p v-else-if="distanceToTarget !== null" class="muted" data-testid="distance-to-target">
          距当前导航目标约 {{ distanceToTarget.toFixed(0) }}m
        </p>
      </div>

      <!-- 归线确认 -->
      <div v-if="state.待归线" class="card highlight" data-testid="return-route-panel">
        <h3>归线确认</h3>
        <p class="muted">上一桩已核对。请回到巡护路线后办理归线确认，才能继续后续段落。</p>
        <button class="btn primary" type="button" data-testid="return-route" :disabled="busy" @click="doReturnToRoute">
          我已回到巡护路线
        </button>
      </div>

      <!-- 当前界桩 -->
      <div v-if="currentWaypoint && state.班次.status === '进行中'" class="card" data-testid="current-waypoint">
        <h3>当前界桩：{{ currentWaypoint.界桩编号 }}</h3>
        <p class="muted">
          导航目标：{{ currentWaypoint.导航版本 }}
          <template v-if="hasCoords(currentWaypoint.导航纬度, currentWaypoint.导航经度)">
            （{{ Number(currentWaypoint.导航纬度).toFixed(6) }}, {{ Number(currentWaypoint.导航经度).toFixed(6) }}）
          </template>
        </p>
        <div v-if="currentWaypoint.位置已更正" class="notice warn" data-testid="position-changed">
          <p>
            ⚠ 界桩位置已更正：{{ currentWaypoint.导航版本 }} → {{ currentWaypoint.现行版本 }}
            <template v-if="correctionDistance(currentWaypoint) !== null">
              ，两版相距约 {{ correctionDistance(currentWaypoint)!.toFixed(0) }}m
            </template>
            。已核对的回条不受影响。
          </p>
          <button class="btn" type="button" data-testid="adopt-correction" @click="adoptCorrection">采纳新坐标导航</button>
        </div>

        <div v-if="currentWaypoint.签收" class="signoff-line" data-testid="signoff-status">
          <template v-if="currentWaypoint.签收.status === '待批准'">
            到场签收：待领班批准（{{ currentWaypoint.签收.申请版本 }}）
          </template>
          <template v-else-if="currentWaypoint.签收.status === '已批准'">
            到场签收：{{ currentWaypoint.签收.批准人 }} 已批准沿用 {{ currentWaypoint.签收.申请版本 }} 旧址
            <span v-if="currentWaypoint.签收.批准意见">（{{ currentWaypoint.签收.批准意见 }}）</span>
          </template>
          <template v-else>
            到场签收：已被拒绝（{{ currentWaypoint.签收.批准意见 }}）
          </template>
        </div>

        <div class="page-actions">
          <button
            v-if="!currentWaypoint.签收 || currentWaypoint.签收.status === '已拒绝'"
            class="btn"
            type="button"
            data-testid="request-signoff"
            :disabled="busy || !positionReady"
            @click="doRequestSignoff"
          >
            请求到场签收
          </button>
          <button
            class="btn primary"
            type="button"
            data-testid="confirm-marker"
            :disabled="busy || !positionReady || lowAccuracy || state.待归线"
            @click="doConfirm"
          >
            现场确认（生成回条）
          </button>
        </div>
      </div>

      <!-- 途经点时间线 -->
      <div class="card" data-testid="waypoint-timeline">
        <h3>途经点</h3>
        <ol class="waypoint-list">
          <li v-for="wp in state.途经点" :key="wp.界桩ID" class="waypoint-item" :data-testid="`waypoint-${wp.界桩ID}`">
            <span class="wp-status" :class="wp.状态 === '已核对' ? 'done' : 'todo'">
              {{ wp.状态 === '已核对' ? '✓' : wp.顺序 }}
            </span>
            <div class="wp-body">
              <strong>{{ wp.界桩编号 }}</strong>
              <span v-if="wp.位置已更正" class="badge changed">位置已更正</span>
              <template v-if="wp.回条">
                <p class="muted">
                  回条 #{{ wp.回条.id }} · {{ wp.回条.回条类型 }} · 采用 {{ wp.回条.采用版本 }} ·
                  ({{ wp.回条.签到纬度 }}, {{ wp.回条.签到经度 }}) · {{ wp.回条.签到时间 }}
                </p>
                <button
                  v-if="wp.现行版本 && wp.回条.采用版本 !== wp.现行版本 && state.班次.status === '进行中'"
                  class="link"
                  type="button"
                  :data-testid="`continuation-${wp.界桩ID}`"
                  @click="doContinuation(wp)"
                >
                  在新址办理接续（{{ wp.现行版本 }}）
                </button>
              </template>
              <p v-else class="muted">待核对 · 导航 {{ wp.导航版本 }}</p>
            </div>
          </li>
        </ol>
      </div>

      <!-- 结束本轮 -->
      <div class="card" data-testid="finish-panel">
        <template v-if="state.班次.status === '进行中'">
          <button class="btn primary" type="button" data-testid="finish-round" :disabled="busy || !state.可结束" @click="doFinish">
            结束本轮
          </button>
          <p v-if="!state.可结束" class="muted">全部界桩核对并完成归线后才能结束本轮。</p>
        </template>
        <template v-else>
          <h3>本轮已结束 · 实际采用地点</h3>
          <table class="data-table" data-testid="finish-summary">
            <thead>
              <tr><th>界桩</th><th>采用版本</th><th>签到坐标</th><th>回条类型</th></tr>
            </thead>
            <tbody>
              <tr v-for="item in state.班次.采用地点汇总" :key="item.界桩编号">
                <td>{{ item.界桩编号 }}</td>
                <td>{{ item.采用版本 }}</td>
                <td>{{ item.签到纬度 }}, {{ item.签到经度 }}</td>
                <td>{{ item.回条类型 }}</td>
              </tr>
            </tbody>
          </table>
          <button class="btn" type="button" data-testid="close-round" @click="closeRound">退出本轮（开始下一班）</button>
        </template>
      </div>
    </template>

    <!-- 测绘更正 -->
    <div class="card" data-testid="correct-panel">
      <h3>测绘更正（测绘员）</h3>
      <div class="form-grid">
        <label class="field">
          <span>界桩</span>
          <select v-model.number="correctForm.markerId" data-testid="correct-marker">
            <option v-for="m in markers" :key="m.id" :value="Number(m.id)">{{ m['界桩编号'] }}</option>
          </select>
        </label>
        <label class="field">
          <span>更正后纬度</span>
          <input v-model="correctForm.lat" data-testid="correct-lat" inputmode="decimal" />
        </label>
        <label class="field">
          <span>更正后经度</span>
          <input v-model="correctForm.lng" data-testid="correct-lng" inputmode="decimal" />
        </label>
      </div>
      <button class="btn" type="button" data-testid="correct-submit" :disabled="busy" @click="doCorrect">登记坐标更正</button>
      <p class="muted">更正只追加新版本：已核对的回条保持原坐标，未核对的界桩会提示位置变化。</p>
    </div>

    <!-- 历史查询（下一班次） -->
    <div class="card" data-testid="history-panel">
      <h3>界桩巡护历史（下一班次查回）</h3>
      <div class="form-grid">
        <label class="field">
          <span>界桩</span>
          <select v-model.number="historyMarkerId" data-testid="history-marker" @change="loadHistory">
            <option v-for="m in markers" :key="m.id" :value="Number(m.id)">{{ m['界桩编号'] }}</option>
          </select>
        </label>
      </div>
      <template v-if="history">
        <h4>坐标版本（现行 {{ history.现行版本 }}）</h4>
        <table class="data-table" data-testid="history-versions">
          <thead>
            <tr><th>版本</th><th>坐标</th><th>来源</th><th>登记时间</th></tr>
          </thead>
          <tbody>
            <tr v-for="v in history.坐标版本" :key="v.版本" :class="{ 'row-current': v.版本 === history.现行版本 }">
              <td>{{ v.版本 }}</td>
              <td>{{ v.纬度.toFixed(6) }}, {{ v.经度.toFixed(6) }}</td>
              <td>{{ v.来源 }}</td>
              <td>{{ v.登记时间 }}</td>
            </tr>
          </tbody>
        </table>
        <h4>各班次回条</h4>
        <table class="data-table" data-testid="history-receipts">
          <thead>
            <tr><th>班次</th><th>类型</th><th>采用版本</th><th>签到坐标</th><th>状态</th><th>签到时间</th></tr>
          </thead>
          <tbody>
            <tr v-for="r in history.回条" :key="r.id">
              <td>{{ r.班次名称 }}</td>
              <td>{{ r.回条类型 }}</td>
              <td>{{ r.采用版本 }}</td>
              <td>{{ r.签到纬度 }}, {{ r.签到经度 }}</td>
              <td>{{ r.status }}</td>
              <td>{{ r.签到时间 }}</td>
            </tr>
            <tr v-if="!history.回条.length"><td colspan="6" class="empty-state">暂无回条</td></tr>
          </tbody>
        </table>
      </template>
    </div>
  </section>
</template>

<script setup lang="ts">
import { computed, onMounted, onUnmounted, reactive, ref } from 'vue'

import { listEntries } from '@/api/backend-service'
import {
  confirmMarker,
  correctMarkerCoordinate,
  fetchMarkerHistory,
  fetchRoundState,
  fileContinuation,
  finishRound,
  refreshNavigation,
  requestSignoff,
  returnToRoute,
  startRound,
  type MarkerHistory,
  type RoundState,
  type WaypointState,
} from '@/api/patrol-service'
import type { EntryRow } from '@/data/types'
import { isOnline } from '@/utils/offline-queue'
import { clearSession, loadSession, saveSession } from '@/utils/patrol-session'

const MAX_ACCURACY_M = 50

const routes = ref<EntryRow[]>([])
const markers = ref<EntryRow[]>([])
const state = ref<RoundState | null>(null)
const busy = ref(false)
const message = ref('')
const errorMessage = ref('')
const restoreNotice = ref('')
const onlineStatus = ref(isOnline())

const startForm = reactive({ routeId: 1, shift: defaultShift(), officer: '张巡护' })
const position = reactive({ lat: '', lng: '', accuracy: '15' })
const correctForm = reactive({ markerId: 2, lat: '', lng: '' })
const historyMarkerId = ref(2)
const history = ref<MarkerHistory | null>(null)

const currentWaypoint = computed<WaypointState | null>(() => {
  const s = state.value
  if (!s || s.班次.status !== '进行中') return null
  return s.途经点[s.当前序号 - 1] ?? null
})

const positionReady = computed(() => position.lat.trim() !== '' && position.lng.trim() !== '')
const lowAccuracy = computed(() => {
  const acc = Number(position.accuracy)
  return position.accuracy.trim() !== '' && (!Number.isFinite(acc) || acc > MAX_ACCURACY_M)
})

const distanceToTarget = computed(() => {
  const wp = currentWaypoint.value
  if (!wp || !positionReady.value || !hasCoords(wp.导航纬度, wp.导航经度)) return null
  return haversineM(Number(position.lat), Number(position.lng), Number(wp.导航纬度), Number(wp.导航经度))
})

function defaultShift(): string {
  const now = new Date()
  const pad = (n: number) => String(n).padStart(2, '0')
  return `${now.getFullYear()}-${pad(now.getMonth() + 1)}-${pad(now.getDate())} 早班`
}

function hasCoords(lat: unknown, lng: unknown): boolean {
  return lat !== '' && lat !== undefined && lat !== null && lng !== '' && lng !== undefined && lng !== null
}

function haversineM(lat1: number, lon1: number, lat2: number, lon2: number): number {
  const rad = Math.PI / 180
  const dLat = (lat2 - lat1) * rad
  const dLon = (lon2 - lon1) * rad
  const a =
    Math.sin(dLat / 2) ** 2 +
    Math.cos(lat1 * rad) * Math.cos(lat2 * rad) * Math.sin(dLon / 2) ** 2
  return 2 * 6_371_000 * Math.asin(Math.sqrt(a))
}

function correctionDistance(wp: WaypointState): number | null {
  if (!wp.位置已更正 || !hasCoords(wp.导航纬度, wp.导航经度) || !hasCoords(wp.现行纬度, wp.现行经度)) return null
  return haversineM(Number(wp.导航纬度), Number(wp.导航经度), Number(wp.现行纬度), Number(wp.现行经度))
}

function positionInput() {
  const acc = position.accuracy.trim() === '' ? null : Number(position.accuracy)
  return { lat: Number(position.lat), lng: Number(position.lng), accuracy: acc }
}

function persist() {
  const s = state.value
  if (!s) return
  saveSession({
    roundId: s.班次.id,
    routeId: s.班次.路线ID,
    shift: s.班次.班次名称,
    officer: s.班次.巡护员,
    credential: s.接续凭据,
    currentSeq: s.当前序号,
    lastPosition: positionReady.value ? positionInput() : null,
    savedAt: new Date().toISOString(),
  })
}

function applyState(next: RoundState, notice = '') {
  state.value = next
  persist()
  if (notice) restoreNotice.value = notice
}

async function guard(fn: () => Promise<void>) {
  busy.value = true
  message.value = ''
  errorMessage.value = ''
  try {
    await fn()
  } catch (error) {
    errorMessage.value = error instanceof Error ? error.message : '操作失败'
  } finally {
    busy.value = false
  }
}

async function start() {
  await guard(async () => {
    const result = await startRound(startForm.routeId, startForm.shift.trim(), startForm.officer.trim())
    applyState(result.state)
    message.value = result.message
  })
}

async function restore(notice: string) {
  const session = loadSession()
  if (!session) return
  try {
    const result = await fetchRoundState(session.roundId)
    if (result.state.班次.status !== '进行中') {
      applyState(result.state)
      restoreNotice.value = '上次班次已结束，可查看本轮采用地点或开始下一班'
      return
    }
    // 服务端是已同步记录的唯一权威：凭据与导航以返回为准
    applyState(result.state, `${notice}（第 ${result.state.当前序号} 桩）`)
    if (session.lastPosition) {
      position.lat = String(session.lastPosition.lat)
      position.lng = String(session.lastPosition.lng)
      position.accuracy = session.lastPosition.accuracy === null ? '' : String(session.lastPosition.accuracy)
    }
  } catch {
    clearSession()
    restoreNotice.value = '上次班次已不可恢复，请重新开班'
  }
}

async function refreshRoute() {
  const s = state.value
  if (!s) return
  await guard(async () => {
    const result = await fetchRoundState(s.班次.id)
    applyState(result.state)
    const changed = result.state.途经点.filter((wp) => wp.位置已更正).length
    message.value = changed ? `路线已刷新，${changed} 个未核对界桩位置有更正` : '路线已刷新，导航目标与现场记录一致'
  })
}

async function adoptCorrection() {
  const s = state.value
  if (!s) return
  await guard(async () => {
    const result = await refreshNavigation(s.班次.id)
    applyState(result.state)
    message.value = result.message
  })
}

async function doRequestSignoff() {
  const s = state.value
  const wp = currentWaypoint.value
  if (!s || !wp) return
  await guard(async () => {
    const result = await requestSignoff(s.班次.id, wp.界桩ID, positionInput())
    message.value = result.message
    const fresh = await fetchRoundState(s.班次.id)
    applyState(fresh.state)
  })
}

async function doConfirm() {
  const s = state.value
  const wp = currentWaypoint.value
  if (!s || !wp) return
  await guard(async () => {
    const result = await confirmMarker(s.班次.id, wp.界桩ID, s.接续凭据, positionInput())
    applyState(result.state)
    message.value = result.message
  })
}

async function doReturnToRoute() {
  const s = state.value
  if (!s || !positionReady.value) {
    errorMessage.value = '请先填写当前定位'
    return
  }
  await guard(async () => {
    const result = await returnToRoute(s.班次.id, positionInput())
    applyState(result.state)
    message.value = result.message
  })
}

async function doContinuation(wp: WaypointState) {
  const s = state.value
  if (!s) return
  if (!positionReady.value) {
    errorMessage.value = '请先填写当前定位（需在新址）'
    return
  }
  await guard(async () => {
    const result = await fileContinuation(s.班次.id, wp.界桩ID, positionInput(), '测绘更正后到下游新址核对')
    applyState(result.state)
    message.value = result.message
  })
}

async function doFinish() {
  const s = state.value
  if (!s) return
  await guard(async () => {
    const result = await finishRound(s.班次.id)
    applyState(result.state)
    message.value = result.message
  })
}

function closeRound() {
  clearSession()
  state.value = null
  restoreNotice.value = ''
  message.value = '已退出本轮，可开始下一班'
}

async function doCorrect() {
  await guard(async () => {
    const result = await correctMarkerCoordinate(
      correctForm.markerId,
      Number(correctForm.lat),
      Number(correctForm.lng),
      '测绘更正',
      '测绘员',
    )
    message.value = result.message
    correctForm.lat = ''
    correctForm.lng = ''
    await loadHistory()
    if (state.value) {
      const fresh = await fetchRoundState(state.value.班次.id)
      applyState(fresh.state)
    }
  })
}

async function loadHistory() {
  try {
    history.value = await fetchMarkerHistory(historyMarkerId.value)
  } catch {
    history.value = null
  }
}

function locate() {
  if (typeof navigator === 'undefined' || !navigator.geolocation) {
    errorMessage.value = '当前环境不支持定位，请手工输入坐标'
    return
  }
  navigator.geolocation.getCurrentPosition(
    (fix) => {
      position.lat = fix.coords.latitude.toFixed(7)
      position.lng = fix.coords.longitude.toFixed(7)
      position.accuracy = fix.coords.accuracy ? fix.coords.accuracy.toFixed(0) : ''
      persist()
    },
    () => {
      errorMessage.value = '定位失败，请手工输入坐标'
    },
    { enableHighAccuracy: true, timeout: 8000 },
  )
}

function fillTarget() {
  const wp = currentWaypoint.value
  if (!wp || !hasCoords(wp.导航纬度, wp.导航经度)) return
  position.lat = String(wp.导航纬度)
  position.lng = String(wp.导航经度)
}

function onForeground() {
  if (document.visibilityState === 'visible' && state.value?.班次.status === '进行中') {
    void restore('已重新进入前台，按上次巡护导航位置恢复')
  }
}

let statusTimer: ReturnType<typeof setInterval> | null = null

onMounted(async () => {
  const [routePage, markerPage] = await Promise.all([listEntries('patrol_route'), listEntries('marker')])
  routes.value = routePage.items.filter((row) => row.status === '已确认')
  markers.value = markerPage.items
  if (routes.value.length && !routes.value.some((r) => Number(r.id) === startForm.routeId)) {
    startForm.routeId = Number(routes.value[0].id)
  }
  await restore('已按上次巡护导航位置恢复')
  await loadHistory()
  document.addEventListener('visibilitychange', onForeground)
  window.addEventListener('focus', onForeground)
  statusTimer = setInterval(() => {
    onlineStatus.value = isOnline()
  }, 3000)
})

onUnmounted(() => {
  document.removeEventListener('visibilitychange', onForeground)
  window.removeEventListener('focus', onForeground)
  if (statusTimer) clearInterval(statusTimer)
})
</script>

<style scoped>
.patrol-page {
  max-width: 760px;
}
.card {
  background: #fff;
  border: 1px solid var(--border);
  border-radius: 10px;
  padding: 14px 16px;
  margin-bottom: 14px;
}
.card h3 {
  margin: 0 0 10px;
  font-size: 16px;
}
.card h4 {
  margin: 12px 0 6px;
  font-size: 14px;
}
.card.highlight {
  border-color: #d97706;
  background: #fffbeb;
}
.form-grid {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(160px, 1fr));
  gap: 10px;
  margin-bottom: 10px;
}
.field span {
  display: block;
  font-size: 12px;
  color: var(--muted);
  margin-bottom: 4px;
}
.field input,
.field select {
  width: 100%;
  border: 1px solid #9eafa4;
  border-radius: 6px;
  padding: 8px;
  font: inherit;
}
.notice {
  border-radius: 8px;
  padding: 8px 12px;
  font-size: 13px;
  background: #eef4ff;
  border: 1px solid #bfdbfe;
}
.notice.ok {
  background: #ecfdf3;
  border-color: #bbf7d0;
}
.notice.error {
  background: #fef2f2;
  border-color: #fecaca;
  color: #b42318;
}
.notice.warn {
  background: #fffbeb;
  border-color: #fde68a;
}
.round-head {
  display: flex;
  justify-content: space-between;
  align-items: center;
  gap: 8px;
}
.round-meta {
  display: flex;
  flex-wrap: wrap;
  gap: 12px;
  margin-top: 8px;
  font-size: 13px;
  color: var(--muted);
}
.credential {
  font-family: monospace;
}
.badge {
  border-radius: 10px;
  padding: 2px 10px;
  font-size: 12px;
}
.badge.doing {
  background: #dbeafe;
  color: #1d4ed8;
}
.badge.done {
  background: #dcfce7;
  color: #15803d;
}
.badge.changed {
  background: #fef3c7;
  color: #b45309;
  margin-left: 6px;
}
.muted {
  color: var(--muted);
  font-size: 13px;
}
.signoff-line {
  font-size: 13px;
  margin: 8px 0;
  padding: 8px 10px;
  background: #f0f9ff;
  border-radius: 6px;
}
.waypoint-list {
  list-style: none;
  margin: 0;
  padding: 0;
}
.waypoint-item {
  display: flex;
  gap: 10px;
  padding: 8px 0;
  border-bottom: 1px solid var(--border);
}
.waypoint-item:last-child {
  border-bottom: none;
}
.wp-status {
  flex: none;
  width: 26px;
  height: 26px;
  border-radius: 50%;
  display: grid;
  place-items: center;
  font-size: 13px;
  background: #e2e8f0;
}
.wp-status.done {
  background: #22c55e;
  color: #fff;
}
.wp-body p {
  margin: 4px 0;
}
.row-current td {
  background: #ecfdf3;
  font-weight: 600;
}
.page-actions {
  display: flex;
  gap: 8px;
  flex-wrap: wrap;
  margin-top: 8px;
}
</style>
