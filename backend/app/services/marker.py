"""界桩标识领域服务：界桩可作为巡护路线的途经点，坐标按版本链管理。

测绘更正只追加新版本，历史版本和已生成的巡护回条保持不变，
下一班次仍能查到每个版本当时的坐标。
"""
from __future__ import annotations

from datetime import datetime
from typing import Any

from app.geo import decimal_to_dms
from app.services.base import BaseModuleService
from app.store import store


class MarkerService(BaseModuleService):
    MODULE = "marker"
    ENTITY = "界桩"
    OPERATION_TERM = "登记界桩"
    ACTION_HOLD = None
    LIST_FIELDS = ["界桩编号", "经纬度", "设置日期", "维护状态", "登记编号", "负责人", "生效版本", "备注说明"]
    REQUIRED_FIELDS = ["界桩编号", "经纬度", "设置日期"]
    STATUS_ORDER = ["草稿", "待确认", "已确认", "已撤回"]
    ACTION_RULES = {"登记界桩": "已确认", "提交确认": "待确认", "撤回记录": "已撤回"}
    NEGATIVE_ACTIONS = ["撤回记录"]

    def add_to_route(self, marker_id: int, route_id: int) -> bool:
        """将界桩添加为巡护路线的途经点。"""
        marker = store.find(self.MODULE, marker_id)
        route = store.find("patrol_route", route_id)
        if marker is None or route is None:
            return False
        store.link_marker_to_route(marker_id, route_id)
        return True

    # ── 坐标版本链 ──

    @staticmethod
    def versions(marker: dict[str, Any]) -> list[dict[str, Any]]:
        return list(marker.get("坐标版本") or [])

    @staticmethod
    def current_version(marker: dict[str, Any]) -> dict[str, Any] | None:
        """现行坐标版本（版本链最后一版）。"""
        versions = marker.get("坐标版本") or []
        if not versions:
            return None
        current = marker.get("现行版本")
        for version in versions:
            if version.get("版本") == current:
                return version
        return versions[-1]

    @staticmethod
    def version_coords(marker: dict[str, Any], version_no: str) -> tuple[float, float] | None:
        for version in marker.get("坐标版本") or []:
            if version.get("版本") == version_no:
                return (float(version["纬度"]), float(version["经度"]))
        return None

    def correct_coordinate(
        self,
        marker_id: int,
        lat: float,
        lng: float,
        source: str,
        operator: str,
    ) -> tuple[dict[str, Any] | None, str]:
        """测绘更正：追加新坐标版本并切换现行版本。

        历史版本与已生成的巡护回条保持不变；进行中的班次会在未核对的
        途经点上看到「位置已更正」。
        """
        with store.edit(self.MODULE):
            marker = store.find(self.MODULE, marker_id)
            if marker is None:
                return None, f"界桩 {marker_id} 不存在或已归档"
            versions = marker.setdefault("坐标版本", [])
            previous = self.current_version(marker)
            new_no = f"v{len(versions) + 1}"
            versions.append({
                "版本": new_no,
                "纬度": round(float(lat), 7),
                "经度": round(float(lng), 7),
                "来源": source or "测绘更正",
                "登记时间": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
                "登记人": operator or "测绘员",
            })
            marker["现行版本"] = new_no
            marker["经纬度"] = decimal_to_dms(float(lat), float(lng))
            message = f"界桩 {marker.get('界桩编号', marker_id)} 坐标已更正为 {new_no}"
            if previous:
                message += f"（原 {previous.get('版本')} 保留可查）"
            return marker, message

    def patrol_history(self, marker_id: int) -> dict[str, Any] | None:
        """界桩巡护历史：全部坐标版本 + 各班次的回条与签收，供下一班次查回。"""
        marker = store.find(self.MODULE, marker_id)
        if marker is None:
            return None
        receipts = [
            row for row in store.rows("patrol_receipt")
            if row.get("界桩ID") == marker_id
        ]
        receipts.sort(key=lambda row: str(row.get("签到时间", "")))
        signoffs = [
            row for row in store.rows("patrol_signoff")
            if row.get("界桩ID") == marker_id
        ]
        signoffs.sort(key=lambda row: str(row.get("申请时间", "")))
        return {
            "界桩": marker,
            "坐标版本": self.versions(marker),
            "现行版本": marker.get("现行版本"),
            "回条": receipts,
            "签收": signoffs,
        }
