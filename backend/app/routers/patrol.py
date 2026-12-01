"""巡护续做流程接口：开班恢复、接续凭据、到场签收、现场确认、归线、接续与结束本轮。

状态流转全部在 app/services 里完成，路由层只做参数校验与分派。
"""
from __future__ import annotations

from typing import Any

from fastapi import APIRouter, HTTPException, Query
from pydantic import BaseModel, Field

from app.services.marker import MarkerService
from app.services.patrol_round import PatrolRoundService

router = APIRouter(prefix="/api/patrol", tags=["巡护续做"])

rounds = PatrolRoundService()
markers = MarkerService()


class StartRoundPayload(BaseModel):
    route_id: int
    shift_name: str = Field(min_length=1)
    officer: str = Field(min_length=1)


class PositionPayload(BaseModel):
    lat: float
    lng: float
    accuracy: float | None = None


class SignoffPayload(PositionPayload):
    marker_id: int


class ConfirmPayload(PositionPayload):
    marker_id: int
    credential: str = ""


class ContinuationPayload(PositionPayload):
    marker_id: int
    reason: str = ""


class DecidePayload(BaseModel):
    approve: bool
    approver: str = Field(min_length=1)
    opinion: str = ""


class CorrectPayload(BaseModel):
    lat: float
    lng: float
    source: str = "测绘更正"
    operator: str = "测绘员"


@router.post("/rounds")
def start_round(payload: StartRoundPayload) -> dict[str, Any]:
    """开班；同路线同巡护员已有进行中班次时直接恢复（续做）。"""
    state, message = rounds.start_round(payload.route_id, payload.shift_name.strip(), payload.officer.strip())
    if state is None:
        raise HTTPException(status_code=400, detail=message)
    return {"ok": True, "message": message, "state": state}


@router.get("/rounds/active")
def active_round(
    route_id: int | None = Query(default=None),
    officer: str | None = Query(default=None),
) -> dict[str, Any]:
    """查找进行中的班次：重新打开应用时据此恢复上次巡护导航位置。"""
    state = rounds.find_active_round(route_id=route_id, officer=officer)
    if state is None:
        return {"active": False, "state": None}
    return {"active": True, "state": state}


@router.get("/rounds/{round_id}")
def round_state(round_id: int) -> dict[str, Any]:
    """班次完整状态：刷新路线或重新进入前台时以此恢复界桩导航。"""
    state = rounds.get_round_state(round_id)
    if state is None:
        raise HTTPException(status_code=404, detail=f"班次 {round_id} 不存在或已归档")
    return {"ok": True, "state": state}


@router.post("/rounds/{round_id}/refresh-navigation")
def refresh_navigation(round_id: int) -> dict[str, Any]:
    """采纳更正后的坐标：把未核对途经点的导航目标更新为现行版本。"""
    state, message = rounds.refresh_navigation(round_id)
    if state is None:
        raise HTTPException(status_code=400, detail=message)
    return {"ok": True, "message": message, "state": state}


@router.post("/rounds/{round_id}/signoff")
def request_signoff(round_id: int, payload: SignoffPayload) -> dict[str, Any]:
    """巡护员在界桩现场请求到场签收。"""
    signoff, message = rounds.request_signoff(
        round_id, payload.marker_id, payload.lat, payload.lng, payload.accuracy
    )
    if signoff is None:
        raise HTTPException(status_code=400, detail=message)
    return {"ok": True, "message": message, "signoff": signoff}


@router.post("/signoffs/{signoff_id}/decide")
def decide_signoff(signoff_id: int, payload: DecidePayload) -> dict[str, Any]:
    """领班批准/拒绝到场签收；批准绑定申请时的版本与坐标。"""
    signoff, message = rounds.decide_signoff(
        signoff_id, payload.approve, payload.approver.strip(), payload.opinion.strip()
    )
    if signoff is None:
        raise HTTPException(status_code=400, detail=message)
    return {"ok": True, "message": message, "signoff": signoff}


@router.post("/rounds/{round_id}/confirm")
def confirm_marker(round_id: int, payload: ConfirmPayload) -> dict[str, Any]:
    """现场确认当前界桩：校验接续凭据、定位精度与实际走位，生成唯一有效回条。"""
    receipt, message, dedup = rounds.confirm_marker(
        round_id, payload.marker_id, payload.credential, payload.lat, payload.lng, payload.accuracy
    )
    if receipt is None:
        raise HTTPException(status_code=400, detail=message)
    state = rounds.get_round_state(round_id)
    return {"ok": True, "message": message, "dedup": dedup, "receipt": receipt, "state": state}


@router.post("/rounds/{round_id}/return-route")
def return_to_route(round_id: int, payload: PositionPayload) -> dict[str, Any]:
    """归线确认：回到巡护路线走廊后才能办理后续段落。"""
    ok, message = rounds.return_to_route(round_id, payload.lat, payload.lng)
    if not ok:
        raise HTTPException(status_code=400, detail=message)
    return {"ok": True, "message": message, "state": rounds.get_round_state(round_id)}


@router.post("/rounds/{round_id}/continuation")
def file_continuation(round_id: int, payload: ContinuationPayload) -> dict[str, Any]:
    """坐标更正后在新址办理接续，原回条保留为历史。"""
    receipt, message = rounds.file_continuation(
        round_id, payload.marker_id, payload.lat, payload.lng, payload.accuracy, payload.reason.strip()
    )
    if receipt is None:
        raise HTTPException(status_code=400, detail=message)
    return {"ok": True, "message": message, "receipt": receipt, "state": rounds.get_round_state(round_id)}


@router.post("/rounds/{round_id}/finish")
def finish_round(round_id: int) -> dict[str, Any]:
    """结束本轮：汇总每桩实际采用的地点，供下一班次查回。"""
    state, message = rounds.finish_round(round_id)
    if state is None:
        raise HTTPException(status_code=400, detail=message)
    return {"ok": True, "message": message, "state": state}


@router.post("/markers/{marker_id}/correct")
def correct_marker(marker_id: int, payload: CorrectPayload) -> dict[str, Any]:
    """测绘更正界桩坐标：追加新版本，历史版本与已生成的回条保持不变。"""
    marker, message = markers.correct_coordinate(
        marker_id, payload.lat, payload.lng, payload.source.strip(), payload.operator.strip()
    )
    if marker is None:
        raise HTTPException(status_code=404, detail=message)
    return {"ok": True, "message": message, "marker": marker}


@router.get("/markers/{marker_id}/history")
def marker_history(marker_id: int) -> dict[str, Any]:
    """界桩巡护历史：全部坐标版本与各班次回条，供下一班次查回。"""
    history = markers.patrol_history(marker_id)
    if history is None:
        raise HTTPException(status_code=404, detail=f"界桩 {marker_id} 不存在或已归档")
    return history
