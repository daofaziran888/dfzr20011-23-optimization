"""巡护回条领域服务：现场确认/接续确认生成的回条。

回条由巡护续做流程写入，一旦生成不随界桩坐标更正而改变；
同一班次同一界桩任意时刻只有一条「有效」回条，被接续的回条保留为历史。
"""
from __future__ import annotations

from app.services.base import BaseModuleService


class PatrolReceiptService(BaseModuleService):
    MODULE = "patrol_receipt"
    ENTITY = "巡护回条"
    OPERATION_TERM = "现场确认"
    ACTION_HOLD = None
    LIST_FIELDS = [
        "班次名称", "界桩编号", "回条类型", "采用版本",
        "签到纬度", "签到经度", "签到精度", "签到时间", "巡护员",
        "登记编号", "负责人", "生效版本", "备注说明",
    ]
    REQUIRED_FIELDS = ["班次名称", "界桩编号"]
    STATUS_ORDER = ["有效", "已被接续", "已作废"]
    # 回条状态只由巡护续做流程流转，不开放通用动作
    ACTION_RULES: dict[str, str] = {}
    NEGATIVE_ACTIONS: list[str] = []
