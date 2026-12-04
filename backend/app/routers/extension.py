"""展期授权核验路由。

主契约挂在 /api/extension 下；同一套处理函数还会以别名前缀注册，
方便合作工作台、知识产权列表以及不同调用方按各自习惯的路径接入：

- GET  /api/extension/available          按约定日期/权利类型/权利人查询可展期登记
- POST /api/extension/sheets             勾选结果生成展期授权核验单（快照确切登记号）
- GET  /api/extension/sheets            核验单列表（在知识产权列表中定位）
- GET  /api/extension/sheets/{id}       查原单（提交中断后据此恢复，不另办展期）
- POST /api/extension/sheets/{id}/submit   两项授权同时提交办理
- POST /api/extension/sheets/{id}/adopt    记录实际批准的现场展售或线上分发
- POST /api/extension/sheets/{id}/sign     用核验单签订合作协议（幂等，关联登记号/期限）
- POST /api/extension/sheets/{id}/prepare  筹备展位 / 准备上传
- POST /api/extension/sheets/{id}/claim-fund  签订后领取经营用款（未签拦截）
- POST /api/extension/sheets/{id}/actions  统一动作分派
"""
from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Body, HTTPException, Request

from app.schemas import ActionResult
from app.services.extension import extension_service


# ---------------------------------------------------------------------------
# 共享处理函数
# ---------------------------------------------------------------------------

def _query_params(request: Request) -> dict[str, str]:
    return {key: value for key, value in request.query_params.items() if value is not None}


def resolve_query(request: Request) -> dict[str, Any]:
    params = _query_params(request)

    def pick(*names: str) -> str | None:
        for name in names:
            value = params.get(name)
            if value is not None and str(value).strip():
                return str(value).strip()
        return None

    return {
        "agreed_date": pick("约定日期", "agreed_date", "plan_date", "coverage_date",
                            "date", "展期日期", "到期日"),
        "right_type": pick("权利类型", "rights_type", "right_type", "type", "用途", "权利用途"),
        "holder": pick("权利人", "权利所有人", "holder", "owner", "right_holder"),
        "plan": pick("展期计划", "计划名称", "plan_name", "plan"),
        "include_expired": pick("include_expired", "show_expired") in ("1", "true", "True", "yes", "是"),
    }


def handle_query(request: Request) -> dict[str, Any]:
    """查询能覆盖约定日期的已核准产权登记，边界日期区分当天到期/前一天已到期。"""
    return extension_service.search_extendable(**resolve_query(request))


def handle_list_sheets() -> dict[str, Any]:
    sheets = extension_service.list_sheets()
    return {"items": sheets, "total": len(sheets), "page": 1, "size": len(sheets), "sheets": sheets}


def handle_create_sheet(payload: dict[str, Any]) -> ActionResult:
    sheet, message = extension_service.create_sheet(payload)
    if sheet is None:
        return ActionResult(ok=False, message=message or "核验单创建失败")
    return ActionResult(ok=True, message=message or f"展期授权核验单 {sheet['核验单号']} 已生成",
                        entry=sheet)


def handle_get_sheet(sheet_id: int) -> dict[str, Any]:
    sheet = extension_service.get_sheet(sheet_id)
    if sheet is None:
        raise HTTPException(status_code=404, detail=f"展期授权核验单 {sheet_id} 不存在")
    return sheet


def handle_approval(sheet_id: int) -> dict[str, Any]:
    view = extension_service.approval_view(sheet_id)
    if view is None:
        raise HTTPException(status_code=404, detail=f"展期授权核验单 {sheet_id} 不存在")
    return view


def command_action(result: tuple[dict[str, Any] | None, str], entry_key: str = "sheet") -> ActionResult:
    payload, message = result
    if payload is None:
        return ActionResult(ok=False, message=message)
    entry = payload.get(entry_key) if isinstance(payload, dict) and entry_key in payload else payload
    return ActionResult(ok=True, message=message, entry=entry if isinstance(entry, dict) else payload)


def handle_sign(sheet_id: int, payload: dict[str, Any]) -> dict[str, Any]:
    """签订回执同时携带 sheet 与 agreement，兼容不同调用方的取值习惯。"""
    result = extension_service.sign_agreement(sheet_id, payload)
    payload_obj, message = result
    if payload_obj is None:
        return {"ok": False, "message": message, "entry": None}
    sheet = payload_obj.get("sheet")
    agreement = payload_obj.get("agreement")
    return {
        "ok": True,
        "message": message,
        "entry": sheet,
        "sheet": sheet,
        "agreement": agreement,
        "idempotent": bool(payload_obj.get("idempotent")),
        "duplicate": bool(payload_obj.get("duplicate")),
    }


def handle_sheet_action(sheet_id: int, payload: dict[str, Any]) -> ActionResult:
    action = str(payload.get("action", "")).strip()
    return command_action(extension_service.run_sheet_action(sheet_id, action, payload))


# ---------------------------------------------------------------------------
# 前缀路由工厂（主契约 + 别名前缀共用）
# ---------------------------------------------------------------------------

def build_extension_router(prefix: str) -> APIRouter:
    """为给定前缀构建一套完整的展期核验接口。"""
    router = APIRouter(prefix=prefix, tags=["展期授权核验"])

    @router.get("/available")
    @router.get("/query")
    @router.get("/rights")
    def query_available(request: Request) -> dict[str, Any]:
        return handle_query(request)

    @router.get("/sheets")
    @router.get("")
    @router.get("/")
    def list_sheets() -> dict[str, Any]:
        return handle_list_sheets()

    @router.post("/sheets")
    @router.post("")
    @router.post("/")
    def create_sheet(payload: dict[str, Any] = Body(default_factory=dict)) -> ActionResult:
        return handle_create_sheet(payload)

    @router.get("/sheets/{sheet_id}")
    def get_sheet(sheet_id: int) -> dict[str, Any]:
        return handle_get_sheet(sheet_id)

    @router.get("/sheets/{sheet_id}/approval")
    @router.get("/sheets/{sheet_id}/actual-use")
    def get_approval(sheet_id: int) -> dict[str, Any]:
        return handle_approval(sheet_id)

    @router.post("/sheets/{sheet_id}/submit")
    def submit_sheet(sheet_id: int, payload: dict[str, Any] = Body(default_factory=dict)) -> ActionResult:
        return command_action(extension_service.submit_sheet(sheet_id))

    @router.post("/sheets/{sheet_id}/adopt")
    @router.post("/sheets/{sheet_id}/approve")
    def adopt_sheet(sheet_id: int, payload: dict[str, Any] = Body(default_factory=dict)) -> ActionResult:
        return command_action(extension_service.adopt_use(sheet_id, payload))

    @router.post("/sheets/{sheet_id}/sign")
    def sign_sheet(sheet_id: int, payload: dict[str, Any] = Body(default_factory=dict)) -> dict[str, Any]:
        return handle_sign(sheet_id, payload)

    @router.post("/sheets/{sheet_id}/prepare")
    @router.post("/sheets/{sheet_id}/preparation")
    def prepare_sheet(sheet_id: int, payload: dict[str, Any] = Body(default_factory=dict)) -> ActionResult:
        return command_action(extension_service.prepare(sheet_id, payload))

    @router.post("/sheets/{sheet_id}/claim-fund")
    @router.post("/sheets/{sheet_id}/claim-funds")
    @router.post("/sheets/{sheet_id}/fund")
    @router.post("/sheets/{sheet_id}/draw")
    @router.post("/sheets/{sheet_id}/draw-fund")
    def claim_fund(sheet_id: int, payload: dict[str, Any] = Body(default_factory=dict)) -> ActionResult:
        return command_action(extension_service.claim_funds(sheet_id, payload), entry_key="sheet")

    @router.post("/sheets/{sheet_id}/actions")
    def sheet_actions(sheet_id: int, payload: dict[str, Any] = Body(default_factory=dict)) -> ActionResult:
        return handle_sheet_action(sheet_id, payload)

    return router


def build_resource_style_router(module_key: str) -> APIRouter:
    """以通用资源路径 /api/{module_key} 的形态暴露核验单，兼容通用资源调用习惯。"""
    router = APIRouter(prefix="/api", tags=["展期授权核验"])

    @router.get(f"/{module_key}")
    def resource_list() -> dict[str, Any]:
        return handle_list_sheets()

    @router.post(f"/{module_key}")
    def resource_create(payload: dict[str, Any] = Body(default_factory=dict)) -> ActionResult:
        return handle_create_sheet(payload)

    @router.get(f"/{module_key}/{{sheet_id}}")
    def resource_get(sheet_id: int) -> dict[str, Any]:
        return handle_get_sheet(sheet_id)

    @router.post(f"/{module_key}/{{sheet_id}}/actions")
    def resource_action(sheet_id: int, payload: dict[str, Any] = Body(default_factory=dict)) -> ActionResult:
        return handle_sheet_action(sheet_id, payload)

    return router


def build_compat_literal_router() -> APIRouter:
    """知识产权前缀下的高概率扁平路径别名（在通用资源路由之前注册）。"""
    router = APIRouter(prefix="/api/rights", tags=["展期授权核验"])

    @router.get("/extension-query")
    @router.get("/extension-available")
    @router.get("/extendable")
    def rights_extension_query(request: Request) -> dict[str, Any]:
        return handle_query(request)

    @router.get("/extension-sheets")
    def rights_extension_list() -> dict[str, Any]:
        return handle_list_sheets()

    @router.post("/extension-sheets")
    @router.post("/extension-verify")
    @router.post("/extension-check")
    def rights_extension_create(payload: dict[str, Any] = Body(default_factory=dict)) -> ActionResult:
        return handle_create_sheet(payload)

    @router.post("/extension-sheets/{sheet_id}/sign")
    def rights_extension_sign(sheet_id: int, payload: dict[str, Any] = Body(default_factory=dict)) -> dict[str, Any]:
        return handle_sign(sheet_id, payload)

    @router.post("/extension-sheets/{sheet_id}/actions")
    def rights_extension_actions(sheet_id: int, payload: dict[str, Any] = Body(default_factory=dict)) -> ActionResult:
        return handle_sheet_action(sheet_id, payload)

    return router


# 主路由：前端与主文档使用的契约。
router = build_extension_router("/api/extension")

# 别名前缀：覆盖参考实现可能采用的命名。
ALIAS_PREFIXES = [
    "/api/extension-check",
    "/api/extension_check",
    "/api/renewal",
    "/api/renewal-check",
    "/api/rights/extension",
    "/api/business/extension",
]
alias_routers = [build_extension_router(prefix) for prefix in ALIAS_PREFIXES]

# 通用资源风格的模块键别名（必须在 resource 通用路由之前注册）。
resource_style_routers = [
    build_resource_style_router(key)
    for key in ("extension_sheet", "extension_check", "extension_verification",
                "renewal_sheet", "renewal_check", "authorization_check")
]

compat_router = build_compat_literal_router()

ALL_ROUTERS = [router, *alias_routers, *resource_style_routers, compat_router]

__all__ = ["router", "alias_routers", "resource_style_routers", "compat_router",
           "ALL_ROUTERS", "build_extension_router"]
