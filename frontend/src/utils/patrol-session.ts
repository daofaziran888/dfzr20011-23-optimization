/** 巡护续做会话快照：localStorage 持久化，供刷新路线或重新进入前台时恢复。
 *  快照只作引导，接续凭据与导航状态以服务端已同步记录为准。 */
export interface PatrolSession {
  roundId: number
  routeId: number
  shift: string
  officer: string
  credential: string
  currentSeq: number
  lastPosition: { lat: number; lng: number; accuracy: number | null } | null
  savedAt: string
}

const SESSION_KEY = 'watershed_patrol_continuation_session'

export function loadSession(): PatrolSession | null {
  try {
    const raw = localStorage.getItem(SESSION_KEY)
    return raw ? (JSON.parse(raw) as PatrolSession) : null
  } catch {
    return null
  }
}

export function saveSession(session: PatrolSession): void {
  localStorage.setItem(SESSION_KEY, JSON.stringify(session))
}

export function clearSession(): void {
  localStorage.removeItem(SESSION_KEY)
}
