"""到场签收领域服务：巡护员到场签收申请与领班批准。

批准绑定申请时的界桩版本与坐标；坐标更正与批准交错到达时，
本次批准对其申请的版本继续有效。
"""
from __future__ import annotations

from app.services.base import BaseModuleService


class PatrolSignoffService(BaseModuleService):
    MODULE = "patrol_signoff"
    ENTITY = "到场签收"
    OPERATION_TERM = "请求签收"
    ACTION_HOLD = None
    LIST_FIELDS = [
        "班次名称", "界桩编号", "申请版本", "申请纬度", "申请经度",
        "申请人", "批准人", "批准意见",
        "登记编号", "负责人", "生效版本", "备注说明",
    ]
    REQUIRED_FIELDS = ["班次名称", "界桩编号"]
    STATUS_ORDER = ["待批准", "已批准", "已拒绝"]
    # 签收审批只由巡护续做流程流转，不开放通用动作
    ACTION_RULES: dict[str, str] = {}
    NEGATIVE_ACTIONS: list[str] = []
