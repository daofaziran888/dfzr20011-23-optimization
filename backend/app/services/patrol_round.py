"""巡护班次领域服务：巡护续做的核心流程。

覆盖场景：
- 开班/续做：刷新路线或重新进入前台时，按上次巡护导航位置恢复界桩导航；
- 接续凭据：每核对一桩签发下一桩凭据，凭据以服务端已同步记录为准；
- 坐标更正：已核对的回条保持原坐标与班次可查，未核对的途经点提示位置变化；
- 到场签收与领班批准：批准绑定当时的版本与坐标，更正到达后仍可按原批准在旧址完成本轮；
- 现场确认：低精度定位拦截、实际走位核对、同一桩只产生一份有效回条；
- 归线确认：回到巡护路线走廊后才办理后续段落；
- 新址接续：在更正后的新址补一份接续回条，原回条保留为历史；
- 结束本轮：汇总本轮每桩实际采用的地点，供下一班次查回。
"""
from __future__ import annotations

import hashlib
from datetime import datetime
from typing import Any

from app.geo import haversine_m, point_to_segment_m
from app.services.base import BaseModuleService
from app.services.marker import MarkerService
from app.store import store

# 现场确认：定位精度上限（米），超过即视为低精度，不能跳过现场确认
MAX_ACCURACY_M = 50.0
# 现场确认：实际位置与界桩坐标（现行版本或已批准旧址）的最大偏差（米）
CONFIRM_TOLERANCE_M = 80.0
# 归线确认：回到巡护路线走廊的最大偏离（米）
ROUTE_CORRIDOR_M = 120.0

_CREDENTIAL_SECRET = "watershed-patrol-continuation"


def _now() -> str:
    return datetime.now().strftime("%Y-%m-%d %H:%M:%S")


def make_credential(round_id: int, seq: int, basis: str) -> str:
    """下一桩接续凭据：由班次、已核对序号和最近回条派生，与服务端记录一致。"""
    digest = hashlib.sha256(
        f"{round_id}:{seq}:{basis}:{_CREDENTIAL_SECRET}".encode("utf-8")
    ).hexdigest()[:10]
    return f"CRD-{round_id}-{seq}-{digest}"


class PatrolRoundService(BaseModuleService):
    MODULE = "patrol_round"
    ENTITY = "巡护班次"
    OPERATION_TERM = "开班巡护"
    ACTION_HOLD = None
    LIST_FIELDS = ["班次名称", "巡护路线", "巡护员", "开始时间", "结束时间", "登记编号", "负责人", "生效版本", "备注说明"]
    REQUIRED_FIELDS = ["班次名称", "巡护路线", "巡护员"]
    STATUS_ORDER = ["进行中", "已结束", "已作废"]
    # 班次状态只允许走巡护续做流程接口，不开放通用动作
    ACTION_RULES: dict[str, str] = {}
    NEGATIVE_ACTIONS: list[str] = []

    # ── 开班与恢复 ──

    def start_round(
        self, route_id: int, shift_name: str, officer: str
    ) -> tuple[dict[str, Any] | None, str]:
        """开班；同一路线同一巡护员已有进行中的班次时直接恢复（续做）。"""
        route = store.find("patrol_route", route_id)
        if route is None:
            return None, f"路线 {route_id} 不存在或已归档"
        if route.get("status") != "已确认":
            return None, f"路线「{route.get('路线名称', route_id)}」尚未发布，不能开班"
        waypoints = sorted(store.get_route_waypoints(route_id), key=lambda m: m["id"])
        if not waypoints:
            return None, "该路线未配置界桩途经点，无法巡护"
        with store.edit(self.MODULE):
            rows = store.rows(self.MODULE)
            for row in rows:
                if (
                    row.get("status") == "进行中"
                    and row.get("路线ID") == route_id
                    and row.get("巡护员") == officer
                ):
                    return self._state_payload(row), "已有进行中的班次，已恢复上次巡护导航位置"
            new_id = max((int(r.get("id", 0)) for r in rows), default=0) + 1
            stops = []
            for order, marker in enumerate(waypoints, start=1):
                current = MarkerService.current_version(marker) or {}
                stops.append({
                    "界桩ID": marker["id"],
                    "界桩编号": marker.get("界桩编号", ""),
                    "顺序": order,
                    "状态": "待核对",
                    "导航版本": current.get("版本", ""),
                    "导航纬度": current.get("纬度", ""),
                    "导航经度": current.get("经度", ""),
                    "回条ID": None,
                    "采用版本": "",
                })
            round_row = {
                "id": new_id,
                "status": "进行中",
                "pending": True,
                "abnormal": False,
                "班次名称": shift_name,
                "巡护路线": route.get("路线名称", ""),
                "路线ID": route_id,
                "巡护员": officer,
                "开始时间": _now(),
                "结束时间": "",
                "登记编号": f"ROUND-{new_id:04d}",
                "负责人": officer,
                "生效版本": "v1.0",
                "备注说明": "巡护续做班次",
                "途经点": stops,
                "当前序号": 1,
                "凭据序号": 0,
                "待归线": False,
                "接续凭据": make_credential(new_id, 0, "START"),
                "采用地点汇总": [],
            }
            rows.append(round_row)
            return self._state_payload(round_row), f"班次 {shift_name} 已开班，共 {len(stops)} 桩"

    def get_round_state(self, round_id: int) -> dict[str, Any] | None:
        """班次完整状态：刷新路线或重新进入前台时以此恢复界桩导航。"""
        round_row = store.find(self.MODULE, round_id)
        if round_row is None:
            return None
        return self._state_payload(round_row)

    def find_active_round(self, route_id: int | None = None, officer: str | None = None) -> dict[str, Any] | None:
        """查找进行中的班次，用于重新打开应用时恢复。"""
        for row in store.rows(self.MODULE):
            if row.get("status") != "进行中":
                continue
            if route_id is not None and row.get("路线ID") != route_id:
                continue
            if officer and row.get("巡护员") != officer:
                continue
            return self._state_payload(row)
        return None

    def refresh_navigation(self, round_id: int) -> tuple[dict[str, Any] | None, str]:
        """采纳更正后的坐标：把未核对途经点的导航目标更新为现行版本。"""
        with store.edit(self.MODULE):
            round_row = store.find(self.MODULE, round_id)
            if round_row is None:
                return None, f"班次 {round_id} 不存在或已归档"
            if round_row.get("status") != "进行中":
                return None, "班次已结束，无需刷新导航"
            updated = 0
            for wp in round_row.get("途经点", []):
                if wp.get("状态") != "待核对":
                    continue
                marker = store.find("marker", wp["界桩ID"])
                current = MarkerService.current_version(marker) if marker else None
                if current and current.get("版本") != wp.get("导航版本"):
                    wp["导航版本"] = current["版本"]
                    wp["导航纬度"] = current["纬度"]
                    wp["导航经度"] = current["经度"]
                    updated += 1
            message = f"已更新 {updated} 个途经点的导航目标" if updated else "导航目标已是最新"
            return self._state_payload(round_row), message

    # ── 到场签收与领班批准 ──

    def request_signoff(
        self, round_id: int, marker_id: int, lat: float, lng: float, accuracy: float | None
    ) -> tuple[dict[str, Any] | None, str]:
        """巡护员在界桩现场请求到场签收，等待领班批准。"""
        round_row = store.find(self.MODULE, round_id)
        if round_row is None:
            return None, f"班次 {round_id} 不存在或已归档"
        if round_row.get("status") != "进行中":
            return None, "班次已结束，不能申请签收"
        waypoint = self._current_waypoint(round_row)
        if waypoint is None or waypoint.get("界桩ID") != marker_id:
            return None, "该界桩不是当前待核对的途经点"
        with store.edit("patrol_signoff"):
            rows = store.rows("patrol_signoff")
            for row in rows:
                if row.get("班次ID") == round_id and row.get("界桩ID") == marker_id:
                    if row.get("status") == "待批准":
                        return row, "签收申请已提交，等待领班批准"
                    if row.get("status") == "已批准":
                        return row, "该界桩签收已批准，可直接现场确认"
            new_id = max((int(r.get("id", 0)) for r in rows), default=0) + 1
            signoff = {
                "id": new_id,
                "status": "待批准",
                "pending": True,
                "abnormal": False,
                "班次ID": round_id,
                "班次名称": round_row.get("班次名称", ""),
                "界桩ID": marker_id,
                "界桩编号": waypoint.get("界桩编号", ""),
                "申请版本": waypoint.get("导航版本", ""),
                "申请纬度": round(float(lat), 7),
                "申请经度": round(float(lng), 7),
                "申请精度": accuracy if accuracy is not None else "",
                "申请时间": _now(),
                "申请人": round_row.get("巡护员", ""),
                "批准人": "",
                "批准时间": "",
                "批准意见": "",
                "登记编号": f"SIGN-{new_id:04d}",
                "负责人": round_row.get("巡护员", ""),
                "生效版本": "v1.0",
                "备注说明": "到场签收申请",
            }
            rows.append(signoff)
            return signoff, f"已请求到场签收（{waypoint.get('界桩编号', marker_id)} {signoff['申请版本']}），等待领班批准"

    def decide_signoff(
        self, signoff_id: int, approve: bool, approver: str, opinion: str
    ) -> tuple[dict[str, Any] | None, str]:
        """领班批准/拒绝签收；批准绑定申请时的版本与坐标，之后更正坐标不影响本次批准。"""
        with store.edit("patrol_signoff"):
            signoff = store.find("patrol_signoff", signoff_id)
            if signoff is None:
                return None, f"签收单 {signoff_id} 不存在或已归档"
            if signoff.get("status") != "待批准":
                return None, f"签收单已处理（{signoff.get('status')}），不能重复审批"
            signoff["status"] = "已批准" if approve else "已拒绝"
            signoff["pending"] = False
            signoff["abnormal"] = not approve
            signoff["批准人"] = approver
            signoff["批准时间"] = _now()
            signoff["批准意见"] = opinion
            action = "批准" if approve else "拒绝"
            return signoff, f"领班已{action} {signoff.get('界桩编号', '')} 的到场签收（{signoff.get('申请版本', '')}）"

    # ── 现场确认（生成巡护回条） ──

    def confirm_marker(
        self,
        round_id: int,
        marker_id: int,
        credential: str,
        lat: float,
        lng: float,
        accuracy: float | None,
    ) -> tuple[dict[str, Any] | None, str, bool]:
        """现场确认当前界桩，生成唯一有效回条。返回 (回条, 消息, 是否幂等命中)。"""
        with store.edit(self.MODULE):
            round_row = store.find(self.MODULE, round_id)
            if round_row is None:
                return None, f"班次 {round_id} 不存在或已归档", False
            if round_row.get("status") != "进行中":
                return None, "班次已结束，不能现场确认", False

            # 幂等：同一班次同一桩已有有效回条时直接返回，迟到签到不重复生成
            existing = self._valid_receipt(round_id, marker_id)
            if existing is not None:
                return existing, "该界桩已存在有效巡护回条，未重复生成", True

            waypoint = self._current_waypoint(round_row)
            if waypoint is None:
                return None, "本轮全部界桩已核对，可结束本轮", False
            if waypoint.get("界桩ID") != marker_id:
                return None, f"请先核对当前界桩 {waypoint.get('界桩编号', '')}", False
            if credential != round_row.get("接续凭据"):
                return None, "接续凭据与现场已同步的记录不一致，请刷新路线后重试", False
            if round_row.get("待归线"):
                return None, "请先完成归线确认，回到巡护路线后再办理后续段落", False
            if accuracy is None:
                return None, "缺少定位精度，不能跳过现场确认", False
            if float(accuracy) > MAX_ACCURACY_M:
                return None, f"定位精度 {accuracy}m 过低（要求 ≤{MAX_ACCURACY_M:.0f}m），不能跳过现场确认", False

            marker = store.find("marker", marker_id)
            if marker is None:
                return None, f"界桩 {marker_id} 不存在或已归档", False
            candidate, distance, message = self._match_position(round_id, marker, lat, lng)
            if candidate is None:
                return None, message, False
            version_no, signoff_id = candidate

            receipt_id = store.next_id("patrol_receipt")
            receipt = {
                "id": receipt_id,
                "status": "有效",
                "pending": False,
                "abnormal": False,
                "班次ID": round_id,
                "班次名称": round_row.get("班次名称", ""),
                "界桩ID": marker_id,
                "界桩编号": marker.get("界桩编号", ""),
                "回条类型": "现场确认",
                "采用版本": version_no,
                "签到纬度": round(float(lat), 7),
                "签到经度": round(float(lng), 7),
                "签到精度": accuracy,
                "签到时间": _now(),
                "巡护员": round_row.get("巡护员", ""),
                "关联签收单": signoff_id or "",
                "登记编号": f"RCPT-{receipt_id:04d}",
                "负责人": round_row.get("巡护员", ""),
                "生效版本": "v1.0",
                "备注说明": f"现场确认，偏差 {distance:.0f}m",
            }
            store.append_row("patrol_receipt", receipt)

            waypoint["状态"] = "已核对"
            waypoint["回条ID"] = receipt_id
            waypoint["采用版本"] = version_no
            round_row["凭据序号"] = int(round_row.get("凭据序号", 0)) + 1
            round_row["当前序号"] = int(round_row.get("当前序号", 1)) + 1
            has_next = round_row["当前序号"] <= len(round_row.get("途经点", []))
            round_row["待归线"] = has_next
            round_row["接续凭据"] = make_credential(round_id, round_row["凭据序号"], str(receipt_id))

            done = f"界桩 {marker.get('界桩编号', marker_id)} 现场确认完成（采用 {version_no}，偏差 {distance:.0f}m）"
            if signoff_id:
                done += "，按领班批准沿用旧址"
            if has_next:
                done += "，请回到巡护路线后办理归线确认"
            return receipt, done, False

    # ── 归线确认 ──

    def return_to_route(self, round_id: int, lat: float, lng: float) -> tuple[bool, str]:
        """确认已回到巡护路线走廊，之后才能办理后续段落。"""
        with store.edit(self.MODULE):
            round_row = store.find(self.MODULE, round_id)
            if round_row is None:
                return False, f"班次 {round_id} 不存在或已归档"
            if round_row.get("status") != "进行中":
                return False, "班次已结束"
            if not round_row.get("待归线"):
                return False, "当前无需归线确认"
            stops = round_row.get("途经点", [])
            verified_seq = int(round_row.get("凭据序号", 0))
            prev_wp = stops[verified_seq - 1] if 0 < verified_seq <= len(stops) else None
            next_wp = stops[verified_seq] if verified_seq < len(stops) else None
            prev_coords = self._marker_current_coords(prev_wp)
            next_coords = self._marker_current_coords(next_wp)
            if prev_coords is None or next_coords is None:
                round_row["待归线"] = False
                return True, "途经点缺少坐标，归线确认已按现场情况记录"
            distance = point_to_segment_m(float(lat), float(lng), prev_coords, next_coords)
            if distance > ROUTE_CORRIDOR_M:
                return False, f"尚未回到巡护路线（距路线约 {distance:.0f}m，要求 ≤{ROUTE_CORRIDOR_M:.0f}m）"
            round_row["待归线"] = False
            return True, f"已回到巡护路线（距路线 {distance:.0f}m），可继续下一桩"

    # ── 新址接续 ──

    def file_continuation(
        self,
        round_id: int,
        marker_id: int,
        lat: float,
        lng: float,
        accuracy: float | None,
        reason: str,
    ) -> tuple[dict[str, Any] | None, str]:
        """坐标更正后在新址办理接续：原回条保留为历史，新址生成唯一有效回条。"""
        with store.edit(self.MODULE):
            round_row = store.find(self.MODULE, round_id)
            if round_row is None:
                return None, f"班次 {round_id} 不存在或已归档"
            if round_row.get("status") != "进行中":
                return None, "班次已结束，不能办理接续"
            waypoint = next(
                (wp for wp in round_row.get("途经点", []) if wp.get("界桩ID") == marker_id), None
            )
            if waypoint is None:
                return None, "该界桩不在本轮途经点中"
            if waypoint.get("状态") != "已核对":
                return None, "该界桩尚未现场确认，不能办理接续"
            marker = store.find("marker", marker_id)
            current = MarkerService.current_version(marker) if marker else None
            if current is None:
                return None, "界桩缺少坐标版本"
            if current.get("版本") == waypoint.get("采用版本"):
                return None, "界桩坐标未更正，无需办理接续"
            if accuracy is None or float(accuracy) > MAX_ACCURACY_M:
                return None, f"定位精度不足（要求 ≤{MAX_ACCURACY_M:.0f}m），不能在新址办理接续"
            distance = haversine_m(float(lat), float(lng), float(current["纬度"]), float(current["经度"]))
            if distance > CONFIRM_TOLERANCE_M:
                return None, f"接续须在新址办理，当前位置距新址约 {distance:.0f}m"

            store.update_rows(
                "patrol_receipt",
                lambda r: r.get("班次ID") == round_id and r.get("界桩ID") == marker_id and r.get("status") == "有效",
                {"status": "已被接续"},
            )
            receipt_id = store.next_id("patrol_receipt")
            receipt = {
                "id": receipt_id,
                "status": "有效",
                "pending": False,
                "abnormal": False,
                "班次ID": round_id,
                "班次名称": round_row.get("班次名称", ""),
                "界桩ID": marker_id,
                "界桩编号": marker.get("界桩编号", ""),
                "回条类型": "接续确认",
                "采用版本": current["版本"],
                "签到纬度": round(float(lat), 7),
                "签到经度": round(float(lng), 7),
                "签到精度": accuracy,
                "签到时间": _now(),
                "巡护员": round_row.get("巡护员", ""),
                "关联签收单": "",
                "登记编号": f"RCPT-{receipt_id:04d}",
                "负责人": round_row.get("巡护员", ""),
                "生效版本": "v1.0",
                "备注说明": reason or "坐标更正后在新址办理接续",
            }
            store.append_row("patrol_receipt", receipt)
            waypoint["回条ID"] = receipt_id
            waypoint["采用版本"] = current["版本"]
            waypoint["导航版本"] = current["版本"]
            waypoint["导航纬度"] = current["纬度"]
            waypoint["导航经度"] = current["经度"]
            return receipt, f"已在新址办理接续（{current['版本']}），原回条保留为历史可查"

    # ── 结束本轮 ──

    def finish_round(self, round_id: int) -> tuple[dict[str, Any] | None, str]:
        """结束本轮：汇总每桩实际采用的地点，供下一班次查回。"""
        with store.edit(self.MODULE):
            round_row = store.find(self.MODULE, round_id)
            if round_row is None:
                return None, f"班次 {round_id} 不存在或已归档"
            if round_row.get("status") != "进行中":
                return None, f"班次当前状态为「{round_row.get('status')}」，不能重复结束"
            stops = round_row.get("途经点", [])
            remaining = [wp for wp in stops if wp.get("状态") != "已核对"]
            if remaining:
                names = "、".join(wp.get("界桩编号", "") for wp in remaining)
                return None, f"还有 {len(remaining)} 桩未核对（{names}），不能结束本轮"
            if round_row.get("待归线"):
                return None, "请先完成归线确认，回到巡护路线后再结束本轮"
            summary = []
            approved_old_site = 0
            for wp in stops:
                receipt = store.find("patrol_receipt", wp.get("回条ID")) if wp.get("回条ID") else None
                if receipt is None:
                    continue
                if receipt.get("关联签收单"):
                    approved_old_site += 1
                summary.append({
                    "界桩编号": wp.get("界桩编号", ""),
                    "采用版本": wp.get("采用版本", ""),
                    "签到纬度": receipt.get("签到纬度", ""),
                    "签到经度": receipt.get("签到经度", ""),
                    "回条类型": receipt.get("回条类型", ""),
                    "关联签收单": receipt.get("关联签收单", ""),
                })
            round_row["采用地点汇总"] = summary
            round_row["status"] = "已结束"
            round_row["pending"] = False
            round_row["结束时间"] = _now()
            message = f"本轮巡护已结束，共核对 {len(summary)} 桩"
            if approved_old_site:
                message += f"，其中 {approved_old_site} 桩按领班原批准在旧址完成"
            return self._state_payload(round_row), message

    # ── 内部 helpers ──

    @staticmethod
    def _current_waypoint(round_row: dict[str, Any]) -> dict[str, Any] | None:
        stops = round_row.get("途经点", [])
        seq = int(round_row.get("当前序号", 1))
        if 1 <= seq <= len(stops):
            return stops[seq - 1]
        return None

    @staticmethod
    def _valid_receipt(round_id: int, marker_id: int) -> dict[str, Any] | None:
        return next(
            (
                row for row in store.rows("patrol_receipt")
                if row.get("班次ID") == round_id
                and row.get("界桩ID") == marker_id
                and row.get("status") == "有效"
            ),
            None,
        )

    @staticmethod
    def _marker_current_coords(waypoint: dict[str, Any] | None) -> tuple[float, float] | None:
        if not waypoint:
            return None
        marker = store.find("marker", waypoint.get("界桩ID"))
        current = MarkerService.current_version(marker) if marker else None
        if not current:
            return None
        return (float(current["纬度"]), float(current["经度"]))

    def _match_position(
        self, round_id: int, marker: dict[str, Any], lat: float, lng: float
    ) -> tuple[tuple[str, int | None] | None, float, str]:
        """把实际走位匹配到现行坐标或领班批准的旧址，取距离最近者。"""
        candidates: list[tuple[str, float, float, int | None]] = []
        current = MarkerService.current_version(marker)
        if current:
            candidates.append((current["版本"], float(current["纬度"]), float(current["经度"]), None))
        for row in store.rows("patrol_signoff"):
            if (
                row.get("班次ID") == round_id
                and row.get("界桩ID") == marker.get("id")
                and row.get("status") == "已批准"
            ):
                candidates.append((
                    row.get("申请版本", ""),
                    float(row["申请纬度"]),
                    float(row["申请经度"]),
                    row["id"],
                ))
        if not candidates:
            return None, 0.0, "界桩缺少坐标版本，无法现场核对"
        best: tuple[str, int | None] | None = None
        best_distance = float("inf")
        for version_no, clat, clng, signoff_id in candidates:
            distance = haversine_m(float(lat), float(lng), clat, clng)
            if distance < best_distance:
                best_distance = distance
                best = (version_no, signoff_id)
        if best is None or best_distance > CONFIRM_TOLERANCE_M:
            return None, best_distance, (
                f"实际位置与界桩坐标偏差约 {best_distance:.0f}m，"
                f"超出现场确认范围（≤{CONFIRM_TOLERANCE_M:.0f}m）"
            )
        return best, best_distance, ""

    def _state_payload(self, round_row: dict[str, Any]) -> dict[str, Any]:
        """班次状态快照：含每桩的更正提示、回条与签收，供刷新/回前台恢复。"""
        waypoints = []
        signoffs = [r for r in store.rows("patrol_signoff") if r.get("班次ID") == round_row.get("id")]
        for wp in round_row.get("途经点", []):
            item = dict(wp)
            marker = store.find("marker", wp.get("界桩ID"))
            current = MarkerService.current_version(marker) if marker else None
            if current:
                item["现行版本"] = current["版本"]
                item["现行纬度"] = current["纬度"]
                item["现行经度"] = current["经度"]
                item["位置已更正"] = wp.get("状态") == "待核对" and current["版本"] != wp.get("导航版本")
            else:
                item["位置已更正"] = False
            item["回条"] = store.find("patrol_receipt", wp["回条ID"]) if wp.get("回条ID") else None
            marker_signoffs = [s for s in signoffs if s.get("界桩ID") == wp.get("界桩ID")]
            marker_signoffs.sort(key=lambda s: int(s.get("id", 0)), reverse=True)
            item["签收"] = marker_signoffs[0] if marker_signoffs else None
            waypoints.append(item)
        stops = round_row.get("途经点", [])
        verified = sum(1 for wp in stops if wp.get("状态") == "已核对")
        return {
            "班次": round_row,
            "途经点": waypoints,
            "进度": {"已核对": verified, "总数": len(stops)},
            "当前序号": round_row.get("当前序号", 1),
            "接续凭据": round_row.get("接续凭据", ""),
            "待归线": bool(round_row.get("待归线")),
            "可结束": verified == len(stops) and not round_row.get("待归线") and round_row.get("status") == "进行中",
        }
