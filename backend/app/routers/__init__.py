"""业务路由汇总：巡护续做流程路由在前，通用资源路由在后。"""
from __future__ import annotations

from app.routers import patrol, resource

ROUTERS = [patrol, resource]
