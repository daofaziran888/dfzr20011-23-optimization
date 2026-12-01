/** 巡护续做流程接口封装：开班恢复、接续凭据、签收、现场确认、归线、接续与结束本轮。 */
import { request } from './client'

export interface ReceiptRow {
  id: number
  status: string
  班次ID: number
  班次名称: string
  界桩ID: number
  界桩编号: string
  回条类型: string
  采用版本: string
  签到纬度: number
  签到经度: number
  签到精度: number | string
  签到时间: string
  巡护员: string
  关联签收单: number | string
  备注说明: string
}

export interface SignoffRow {
  id: number
  status: string
  班次ID: number
  界桩ID: number
  界桩编号: string
  申请版本: string
  申请纬度: number
  申请经度: number
  申请时间: string
  申请人: string
  批准人: string
  批准时间: string
  批准意见: string
}

export interface WaypointState {
  界桩ID: number
  界桩编号: string
  顺序: number
  状态: string
  导航版本: string
  导航纬度: number | string
  导航经度: number | string
  回条ID: number | null
  采用版本: string
  现行版本?: string
  现行纬度?: number
  现行经度?: number
  位置已更正: boolean
  回条: ReceiptRow | null
  签收: SignoffRow | null
}

export interface RoundRow {
  id: number
  status: string
  班次名称: string
  巡护路线: string
  路线ID: number
  巡护员: string
  开始时间: string
  结束时间: string
  当前序号: number
  采用地点汇总: UsedLocation[]
}

export interface UsedLocation {
  界桩编号: string
  采用版本: string
  签到纬度: number | string
  签到经度: number | string
  回条类型: string
  关联签收单: number | string
}

export interface RoundState {
  班次: RoundRow
  途经点: WaypointState[]
  进度: { 已核对: number; 总数: number }
  当前序号: number
  接续凭据: string
  待归线: boolean
  可结束: boolean
}

export interface MarkerVersion {
  版本: string
  纬度: number
  经度: number
  来源: string
  登记时间: string
  登记人: string
}

export interface MarkerHistory {
  界桩: { id: number; 界桩编号: string; 经纬度: string; 现行版本: string }
  坐标版本: MarkerVersion[]
  现行版本: string
  回条: ReceiptRow[]
  签收: SignoffRow[]
}

async function call<T>(path: string, body?: unknown): Promise<T> {
  const response = await request(path, {
    method: body === undefined ? 'GET' : 'POST',
    ...(body === undefined ? {} : { body: JSON.stringify(body) }),
  })
  const result = (await response.json()) as T & { detail?: string }
  if (!response.ok) {
    throw new Error(result.detail || `接口返回 ${response.status}`)
  }
  return result
}

export interface PositionInput {
  lat: number
  lng: number
  accuracy: number | null
}

export function startRound(routeId: number, shiftName: string, officer: string) {
  return call<{ message: string; state: RoundState }>('/api/patrol/rounds', {
    route_id: routeId,
    shift_name: shiftName,
    officer,
  })
}

export function fetchRoundState(roundId: number) {
  return call<{ state: RoundState }>(`/api/patrol/rounds/${roundId}`)
}

export function refreshNavigation(roundId: number) {
  return call<{ message: string; state: RoundState }>(`/api/patrol/rounds/${roundId}/refresh-navigation`, {})
}

export function requestSignoff(roundId: number, markerId: number, pos: PositionInput) {
  return call<{ message: string; signoff: SignoffRow }>(`/api/patrol/rounds/${roundId}/signoff`, {
    marker_id: markerId,
    ...pos,
  })
}

export function confirmMarker(roundId: number, markerId: number, credential: string, pos: PositionInput) {
  return call<{ message: string; dedup: boolean; receipt: ReceiptRow; state: RoundState }>(
    `/api/patrol/rounds/${roundId}/confirm`,
    { marker_id: markerId, credential, ...pos },
  )
}

export function returnToRoute(roundId: number, pos: PositionInput) {
  return call<{ message: string; state: RoundState }>(`/api/patrol/rounds/${roundId}/return-route`, pos)
}

export function fileContinuation(roundId: number, markerId: number, pos: PositionInput, reason: string) {
  return call<{ message: string; receipt: ReceiptRow; state: RoundState }>(
    `/api/patrol/rounds/${roundId}/continuation`,
    { marker_id: markerId, reason, ...pos },
  )
}

export function finishRound(roundId: number) {
  return call<{ message: string; state: RoundState }>(`/api/patrol/rounds/${roundId}/finish`, {})
}

export function correctMarkerCoordinate(markerId: number, lat: number, lng: number, source: string, operator: string) {
  return call<{ message: string }>(`/api/patrol/markers/${markerId}/correct`, {
    lat,
    lng,
    source,
    operator,
  })
}

export function fetchMarkerHistory(markerId: number) {
  return call<MarkerHistory>(`/api/patrol/markers/${markerId}/history`)
}
