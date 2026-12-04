"""展期授权核验领域服务。

业务主线（知识产权 -> 合作交流 -> 专项经费）：

1. 合作经办人按「约定日期 + 权利类型 + 权利人」查询能够覆盖展期计划日期的
   已核准产权登记；保护期限等于约定日期属于「当天到期」，仍然可展期，
   保护期限早一天则为「前一天已到期」，不得入选。
2. 勾选结果生成「展期授权核验单」，核验单把确切登记号与期限快照固化下来，
   之后再次搜索、撤回其他产权都不会改变这张核验单的授权对象。
3. 同一展期计划可能有两份备选授权（02 仅现场展售、03 仅线上分发），合作方
   均已批准；本轮合同只有一项经营用款，签订协议时必须确定实际采用的登记号，
   核验单据此查询实际批准的用途。
4. 签订按核验单幂等：提交中断后重查原单、重复提交都只会拿到同一份有效协议，
   不会另办一份展期。协议与实际采用的登记号、期限关联。
5. 现场展售用途对应「筹备展位」，线上分发用途对应「准备上传」；
   协议未签订时，经营用途不得领取用款。
"""
from __future__ import annotations

import json
import re
from datetime import date, datetime, timedelta
from typing import Any

from app.store import store

SHEET_MODULE = "extension_sheet"
RIGHTS_MODULE = "rights"
COOPERATION_MODULE = "cooperation"
FUNDING_MODULE = "funding"

USE_ONSITE = "现场展售"
USE_ONLINE = "线上分发"
CANONICAL_USES = (USE_ONSITE, USE_ONLINE)

# 用途 -> 权利类型/备注/登记号中可能出现的关键词。
USE_KEYWORDS: dict[str, tuple[str, ...]] = {
    USE_ONSITE: ("现场展售", "现场", "展售", "展销", "展位", "线下", "展区"),
    USE_ONLINE: ("线上分发", "线上", "分发", "网络传播", "在线分发", "上传", "网络"),
}

SHEET_STATUS_DRAFT = "待核验"
SHEET_STATUS_PROCESSING = "办理中"
SHEET_STATUS_SIGNED = "已签订"
SHEET_STATUS_WITHDRAWN = "已撤回"
SHEET_STATUSES = [
    SHEET_STATUS_DRAFT,
    SHEET_STATUS_PROCESSING,
    SHEET_STATUS_SIGNED,
    SHEET_STATUS_WITHDRAWN,
]

CANDIDATE_PENDING = "待办理"
CANDIDATE_PROCESSING = "办理中"
CANDIDATE_APPROVED = "已批准"
CANDIDATE_ADOPTED = "实际采用"
CANDIDATE_BACKUP = "备选未采用"

PREPARE_ONSITE = "筹备展位"
PREPARE_ONLINE = "准备上传"
PREPARE_KEYWORD_BY_USE = {USE_ONSITE: PREPARE_ONSITE, USE_ONLINE: PREPARE_ONLINE}

# 各种入参里可能出现的同义字段名，尽量兼容调用方的命名习惯。
DATE_KEYS = ("约定日期", "agreed_date", "plan_date", "coverage_date", "date", "展期日期")
PLAN_KEYS = ("展期计划", "计划名称", "展期计划名称", "plan_name", "plan", "计划")
HOLDER_KEYS = ("权利人", "权利所有人", "holder", "owner", "right_holder")
TYPE_KEYS = ("权利类型", "rights_type", "right_type", "type", "用途类型")
NUMBER_KEYS = (
    "登记号", "登记号码", "产权登记号", "registration_no", "registration_numbers",
    "registration_number", "selected_numbers",
)
CHOICE_NO_KEYS = ("登记号", "采用登记号", "registration_no", "registration_number",
                   "selected_no", "registrationNo", "reg_no", "right_reg_no", "产权登记号")
CHOICE_USE_KEYS = ("用途", "权利用途", "授权用途", "实际用途", "实际批准用途", "use", "purpose",
                   "right_use", "approved_use", "actual_use", "use_type", "用途类型")


class ExtensionError(ValueError):
    """业务校验错误：路由层统一转成 ok=False 的回执。"""


# ---------------------------------------------------------------------------
# 日期与文本归一化
# ---------------------------------------------------------------------------

_DATE_RE = re.compile(r"^\s*(\d{4})\s*[-/.年]\s*(\d{1,2})\s*[-/.月]\s*(\d{1,2})")


def parse_date(value: Any) -> date | None:
    """把 '2026-12-04' / '2026/12/04' / '2026年12月4日' 解析为 date。

    无法解析（例如保护期限写的是「10年」）返回 None，由调用方按长期有效处理。
    """
    if value is None:
        return None
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    text = str(value).strip()
    if not text:
        return None
    match = _DATE_RE.match(text)
    if match:
        try:
            return date(int(match.group(1)), int(match.group(2)), int(match.group(3)))
        except ValueError:
            return None
    try:
        return datetime.fromisoformat(text.replace("Z", "+00:00")).date()
    except ValueError:
        return None


def normalize_use(*texts: Any) -> str | None:
    """从权利类型/备注/登记号文本中识别规范用途（现场展售 / 线上分发）。"""
    blob = " ".join(str(text or "") for text in texts)
    for use, keywords in USE_KEYWORDS.items():
        if any(keyword in blob for keyword in keywords):
            return use
    return None


def use_matches(wanted: str, row_type: str, *extra_texts: Any) -> bool:
    """权利类型筛选：支持精确、包含以及规范用途别名匹配。

    只依据「权利类型」字段和结构化用途字段判断，不扫描备注等自由文本，
    避免一条备注同时提到两种用途时造成误匹配。
    """
    wanted_text = str(wanted or "").strip()
    if not wanted_text:
        return True
    row_text = str(row_type or "").strip()
    extra = " ".join(str(text or "") for text in extra_texts)
    if row_text and (wanted_text == row_text or wanted_text in row_text or row_text in wanted_text):
        return True
    wanted_use = normalize_use(wanted_text)
    row_use = normalize_use(row_text, extra)
    if wanted_use and row_use == wanted_use:
        return True
    # 筛选词本身是某个规范用途的关键词（如「现场」「分发」）时，
    # 与权利类型中同一用途的关键词互通。
    for use, keywords in USE_KEYWORDS.items():
        if any(keyword == wanted_text or keyword in wanted_text for keyword in keywords):
            if any(keyword in f"{row_text} {extra}" for keyword in keywords):
                return True
    return False


def holder_matches(row_holder: Any, wanted_holder: str) -> bool:
    wanted = str(wanted_holder or "").strip().casefold()
    if not wanted:
        return True
    return wanted in str(row_holder or "").casefold()


def boundary_label(expiry: date | None, agreed: date) -> str:
    """边界判定：相等=当天到期（仍覆盖）；早一天=前一天已到期；更早=已到期。"""
    if expiry is None:
        return "期限未标注"
    if expiry == agreed:
        return "当天到期"
    if expiry < agreed:
        return "前一天已到期" if expiry == agreed - timedelta(days=1) else "已到期"
    return "期限覆盖"


def first_value(data: dict[str, Any], keys: tuple[str, ...], default: Any = "") -> Any:
    for key in keys:
        if key in data and data[key] is not None and str(data[key]).strip() != "":
            return data[key]
    return default


def extract_registration_numbers(data: dict[str, Any]) -> list[str]:
    """从多种请求形态中取出勾选的确切登记号，去重并保持顺序。"""
    raw: list[Any] = []
    for key in NUMBER_KEYS:
        if key in data and data[key] is not None:
            raw.append(data[key])
    for key in ("items", "selected", "checked", "results", "registrations"):
        value = data.get(key)
        if isinstance(value, list):
            for item in value:
                if isinstance(item, dict):
                    raw.append(item.get("登记号") or item.get("registration_no") or item.get("no"))
                else:
                    raw.append(item)
    numbers: list[str] = []
    for value in raw:
        if isinstance(value, (list, tuple)):
            candidates = [str(v) for v in value]
        else:
            text = str(value).strip()
            # 允许逗号、顿号、分号、空白分隔的一串登记号。
            candidates = [part.strip() for part in re.split(r"[,，;；、\s]+", text) if part.strip()]
        for candidate in candidates:
            if candidate and candidate not in numbers:
                numbers.append(candidate)
    return numbers


# ---------------------------------------------------------------------------
# 领域服务
# ---------------------------------------------------------------------------

class ExtensionService:
    """展期授权核验单与展期签订流程。"""

    # ---- 1. 可展期产权查询 -------------------------------------------------

    def search_extendable(
        self,
        *,
        agreed_date: Any = None,
        right_type: str | None = None,
        holder: str | None = None,
        plan: str | None = None,
        include_expired: bool = False,
    ) -> dict[str, Any]:
        agreed = parse_date(agreed_date) or date.today()
        type_wanted = str(right_type or "").strip()
        holder_wanted = str(holder or "").strip()
        plan_wanted = str(plan or "").strip()

        eligible: list[dict[str, Any]] = []
        expired: list[dict[str, Any]] = []
        for row in store.rows(RIGHTS_MODULE):
            if row.get("status") != "已确认":
                continue
            if not use_matches(type_wanted, row.get("权利类型", ""),
                               row.get("授权用途"), row.get("用途")):
                continue
            if not holder_matches(row.get("权利人"), holder_wanted):
                continue

            expiry = parse_date(row.get("保护期限"))
            boundary = boundary_label(expiry, agreed)
            use = normalize_use(row.get("权利类型"), row.get("授权用途"), row.get("用途"))
            covers = expiry is None or expiry >= agreed
            item = dict(row)
            item.update({
                "约定日期": agreed.isoformat(),
                "到期日": expiry.isoformat() if expiry else str(row.get("保护期限") or ""),
                "保护截止日": expiry.isoformat() if expiry else str(row.get("保护期限") or ""),
                "到期边界": boundary,
                "边界标记": boundary,
                "授权用途": use or str(row.get("权利类型") or ""),
                "规范用途": use,
                "覆盖约定日期": bool(covers),
                "可展期": bool(covers),
                "当天到期": boundary == "当天到期",
                "前一天已到期": boundary == "前一天已到期",
            })
            (eligible if covers else expired).append(item)

        same_day = [
            {"登记号": item.get("登记号"), "权利人": item.get("权利人"),
             "权利类型": item.get("权利类型"), "保护期限": item.get("保护期限")}
            for item in eligible if item["到期边界"] == "当天到期"
        ]
        previous_day = [
            {"登记号": item.get("登记号"), "权利人": item.get("权利人"),
             "权利类型": item.get("权利类型"), "保护期限": item.get("保护期限")}
            for item in expired if item["到期边界"] == "前一天已到期"
        ]
        result = {
            "ok": True,
            "items": eligible,
            "total": len(eligible),
            "eligible_total": len(eligible),
            "excluded": expired if include_expired else [],
            "excluded_total": len(expired),
            "agreed_date": agreed.isoformat(),
            "约定日期": agreed.isoformat(),
            "filters": {"约定日期": agreed.isoformat(), "权利类型": type_wanted, "权利人": holder_wanted},
            "boundary": {
                "agreed_date": agreed.isoformat(),
                "rule": "保护期限 >= 约定日期 即可展期；当天到期计入，前一天到期已失效",
                "same_day_expiry": same_day,
                "当天到期": same_day,
                "previous_day_expired": previous_day,
                "前一天已到期": previous_day,
            },
        }
        if include_expired:
            result["items_with_expired"] = eligible + expired
        return result

    # ---- 2. 核验单：创建 / 查询 / 快照 -------------------------------------

    def list_sheets(self) -> list[dict[str, Any]]:
        return list(store.rows(SHEET_MODULE))

    def get_sheet(self, sheet_id: int | str) -> dict[str, Any] | None:
        return store.find(SHEET_MODULE, int(sheet_id)) if str(sheet_id).isdigit() else \
            next((s for s in store.rows(SHEET_MODULE)
                  if str(s.get("核验单号")) == str(sheet_id) or str(s.get("单号")) == str(sheet_id)), None)

    def _snapshot_candidate(self, rights_row: dict[str, Any], *, agreed: date) -> dict[str, Any]:
        expiry = parse_date(rights_row.get("保护期限"))
        use = normalize_use(rights_row.get("权利类型"), rights_row.get("授权用途"),
                            rights_row.get("用途"))
        return {
            "rights_id": rights_row.get("id"),
            "登记号": str(rights_row.get("登记号", "")),
            "权利类型": rights_row.get("权利类型", ""),
            "权利人": rights_row.get("权利人", ""),
            "保护期限": rights_row.get("保护期限", ""),
            "到期日": expiry.isoformat() if expiry else str(rights_row.get("保护期限") or ""),
            "到期边界": boundary_label(expiry, agreed),
            "授权用途": use or str(rights_row.get("权利类型") or ""),
            "规范用途": use,
            "覆盖约定日期": bool(expiry is None or expiry >= agreed),
            "status": rights_row.get("status", ""),
            "办理状态": CANDIDATE_PENDING,
            "批准状态": CANDIDATE_PENDING,
            "实际采用": False,
        }

    def create_sheet(self, payload: dict[str, Any]) -> tuple[dict[str, Any] | None, str | None]:
        data = payload.get("values") if isinstance(payload.get("values"), dict) else dict(payload)
        agreed = parse_date(first_value(data, DATE_KEYS))
        if agreed is None:
            return None, "缺少有效的约定日期（格式 YYYY-MM-DD），无法筛选可覆盖的授权"

        numbers = extract_registration_numbers(data)
        if not numbers:
            return None, "请先勾选可覆盖约定日期的产权登记，核验单需要保留确切登记号"

        plan = str(first_value(data, PLAN_KEYS, "")).strip()
        holder = str(first_value(data, HOLDER_KEYS, "")).strip()
        type_filter = str(first_value(data, TYPE_KEYS, "")).strip()
        remark = str(data.get("备注说明") or data.get("remark") or "").strip()
        token = str(data.get("idempotency_key") or data.get("client_token") or "").strip()

        with store.edit(SHEET_MODULE):
            sheets = store.rows(SHEET_MODULE)
            if token:
                reused = next((s for s in sheets if s.get("idempotency_key") == token), None)
                if reused is not None:
                    return reused, None

            rights_rows = store.rows(RIGHTS_MODULE)
            details: list[dict[str, Any]] = []
            missing: list[str] = []
            for number in numbers:
                matches = [r for r in rights_rows if str(r.get("登记号", "")).strip() == number]
                if not matches:
                    missing.append(number)
                    continue
                details.append(self._snapshot_candidate(matches[0], agreed=agreed))
            if missing:
                return None, f"登记号不存在或已变更：{'、'.join(missing)}；请重新查询后勾选确切登记号"

            # 勾选时若仍带筛选条件，做一次一致性提示（不阻断快照固化）。
            for candidate in details:
                if holder and not holder_matches(candidate.get("权利人"), holder):
                    candidate["筛选提示"] = f"权利人「{candidate.get('权利人')}」与筛选「{holder}」不一致"

            sheet_id = max((int(s.get("id", 0)) for s in sheets), default=0) + 1
            now = datetime.now().replace(microsecond=0).isoformat()
            uses = [c["规范用途"] for c in details if c.get("规范用途")]
            sheet = {
                "id": sheet_id,
                "核验单号": f"ZQHY-{agreed.strftime('%Y%m%d')}-{sheet_id:03d}",
                "单号": f"ZQHY-{agreed.strftime('%Y%m%d')}-{sheet_id:03d}",
                "单据类型": "展期授权核验单",
                "kind": "extension_authorization_verification",
                "展期计划": plan or f"{agreed.isoformat()}展期计划",
                "约定日期": agreed.isoformat(),
                "权利人": holder or (details[0]["权利人"] if details else ""),
                "权利类型筛选": type_filter,
                "status": SHEET_STATUS_DRAFT,
                "pending": True,
                "abnormal": False,
                "登记号": list(numbers),
                "授权登记号": list(numbers),
                "授权明细": details,
                "候选用途": sorted({u for u in uses if u}),
                "实际批准用途": None,
                "实际采用用途": None,
                "采用登记号": None,
                "采用权利类型": None,
                "采用期限": None,
                "agreement_id": None,
                "协议编号": None,
                "筹备事项": None,
                "筹备状态": None,
                "筹备记录": [],
                "用款状态": "未领取",
                "用款记录": [],
                "idempotency_key": token or None,
                "备注说明": remark,
                "created_at": now,
                "updated_at": now,
            }
            sheets.append(sheet)
            return sheet, None

    # ---- 3. 提交办理与实际批准用途 -----------------------------------------

    def _mutate_sheet(self, sheet_id: int | str, mutate) -> tuple[dict[str, Any] | None, str | None]:
        sid = int(sheet_id) if str(sheet_id).isdigit() else None
        with store.edit(SHEET_MODULE):
            sheets = store.rows(SHEET_MODULE)
            sheet = next((s for s in sheets
                          if (sid is not None and int(s.get("id", 0)) == sid)
                          or str(s.get("核验单号")) == str(sheet_id)), None)
            if sheet is None:
                return None, f"展期授权核验单 {sheet_id} 不存在"
            message = mutate(sheet)
            sheet["updated_at"] = datetime.now().replace(microsecond=0).isoformat()
            return sheet, message

    def submit_sheet(self, sheet_id: int | str) -> tuple[dict[str, Any] | None, str]:
        def mutate(sheet: dict[str, Any]) -> str:
            if sheet.get("status") == SHEET_STATUS_WITHDRAWN:
                raise ExtensionError("核验单已撤回，不能提交办理")
            for candidate in sheet.get("授权明细", []):
                if candidate.get("办理状态") == CANDIDATE_PENDING:
                    candidate["办理状态"] = CANDIDATE_PROCESSING
                    candidate["批准状态"] = CANDIDATE_PROCESSING
            sheet["status"] = SHEET_STATUS_PROCESSING
            sheet["pending"] = False
            return f"核验单 {sheet['核验单号']} 已提交办理，{len(sheet.get('授权明细', []))} 项授权同时进入办理"

        try:
            sheet, message = self._mutate_sheet(sheet_id, mutate)
        except ExtensionError as exc:
            return None, str(exc)
        return sheet, message or "核验单已提交办理"

    def _resolve_choice(self, sheet: dict[str, Any], body: dict[str, Any]) -> dict[str, Any] | None:
        choice_no = str(first_value(body, CHOICE_NO_KEYS, "")).strip()
        choice_use = str(first_value(body, CHOICE_USE_KEYS, "")).strip()
        # 也兼容 choice / selected 形式。
        choice = body.get("choice") or body.get("adoption") or body.get("selected")
        if isinstance(choice, dict):
            choice_no = choice_no or str(choice.get("登记号") or choice.get("registration_no") or "").strip()
            choice_use = choice_use or str(choice.get("用途") or choice.get("use") or "").strip()
        elif isinstance(choice, str) and not choice_no and not choice_use:
            if choice in CANONICAL_USES or normalize_use(choice):
                choice_use = choice
            else:
                choice_no = choice

        candidates = sheet.get("授权明细", [])
        if choice_no:
            for candidate in candidates:
                if str(candidate.get("登记号", "")).strip() == choice_no:
                    return candidate
            # 允许传入的是 rights id。
            if choice_no.isdigit():
                for candidate in candidates:
                    if int(candidate.get("rights_id") or -1) == int(choice_no):
                        return candidate
            return None
        if choice_use:
            wanted_use = normalize_use(choice_use) or choice_use
            matched = [c for c in candidates
                       if c.get("规范用途") == wanted_use
                       or use_matches(choice_use, c.get("权利类型", ""),
                                      c.get("规范用途"), c.get("授权用途"))]
            if len(matched) == 1:
                return matched[0]
            if len(matched) > 1:
                # 同用途出现多条时要求用登记号明确。
                return None
            return None
        if len(candidates) == 1:
            return candidates[0]
        return None

    def adopt_use(self, sheet_id: int | str, body: dict[str, Any] | None = None
                  ) -> tuple[dict[str, Any] | None, str]:
        body = body or {}

        def mutate(sheet: dict[str, Any]) -> str:
            if sheet.get("status") == SHEET_STATUS_WITHDRAWN:
                raise ExtensionError("核验单已撤回，不能确定批准用途")
            candidate = self._resolve_choice(sheet, body)
            if candidate is None:
                raise ExtensionError(
                    "该核验单含多项备选用途，请用登记号或用途（现场展售/线上分发）明确本轮实际批准的授权")
            adopted_no = candidate["登记号"]
            for item in sheet.get("授权明细", []):
                if item.get("登记号") == adopted_no:
                    item["办理状态"] = CANDIDATE_APPROVED
                    item["批准状态"] = CANDIDATE_ADOPTED
                    item["实际采用"] = True
                else:
                    item["办理状态"] = CANDIDATE_APPROVED
                    item["批准状态"] = CANDIDATE_BACKUP
                    item["实际采用"] = False
            use = candidate.get("规范用途") or candidate.get("授权用途") or candidate.get("权利类型")
            sheet["实际批准用途"] = use
            sheet["实际采用用途"] = use
            sheet["采用登记号"] = adopted_no
            sheet["采用权利类型"] = candidate.get("权利类型", "")
            sheet["采用期限"] = candidate.get("保护期限", "")
            if sheet.get("status") == SHEET_STATUS_DRAFT:
                sheet["status"] = SHEET_STATUS_PROCESSING
            return f"核验单 {sheet['核验单号']} 实际批准用途为「{use}」，采用登记号 {adopted_no}"

        try:
            sheet, message = self._mutate_sheet(sheet_id, mutate)
        except ExtensionError as exc:
            return None, str(exc)
        return sheet, message or "已记录实际批准用途"

    def approval_view(self, sheet_id: int | str) -> dict[str, Any] | None:
        sheet = self.get_sheet(sheet_id)
        if sheet is None:
            return None
        return {
            "ok": True,
            "sheet_id": sheet.get("id"),
            "核验单号": sheet.get("核验单号"),
            "status": sheet.get("status"),
            "约定日期": sheet.get("约定日期"),
            "权利人": sheet.get("权利人"),
            "candidates": sheet.get("授权明细", []),
            "候选用途": sheet.get("候选用途", []),
            "实际批准用途": sheet.get("实际批准用途"),
            "实际采用用途": sheet.get("实际采用用途"),
            "采用登记号": sheet.get("采用登记号"),
            "采用权利类型": sheet.get("采用权利类型"),
            "采用期限": sheet.get("采用期限"),
            "agreement_id": sheet.get("agreement_id"),
            "协议编号": sheet.get("协议编号"),
        }

    # ---- 4. 用核验单签订合作协议（幂等，关联登记号与期限） ------------------

    def _find_agreement_by_sheet(self, sheet_no: str) -> dict[str, Any] | None:
        for coop in store.rows(COOPERATION_MODULE):
            if coop.get("展期核验单号") == sheet_no or coop.get("核验单号") == sheet_no \
                    or coop.get("extension_sheet_no") == sheet_no:
                return coop
        return None

    def _build_cooperation(self, sheet: dict[str, Any], adopted: dict[str, Any],
                           now_iso: str, body: dict[str, Any]) -> dict[str, Any]:
        use = sheet.get("实际批准用途") or adopted.get("规范用途") or adopted.get("授权用途")
        sign_date = str(first_value(body, ("签署日期", "sign_date", "签订日期"),
                                    date.today().isoformat()))
        partner = str(first_value(body, ("合作方", "partner"), sheet.get("权利人") or "")).strip()
        agreement_no = f"COOP-EXT-{sheet['id']:04d}"
        return {
            "status": "已确认",
            "pending": False,
            "abnormal": False,
            "合作方": partner,
            "合作内容": (
                f"依据展期授权核验单 {sheet['核验单号']} 签订展期合作协议："
                f"本轮实际采用「{use}」授权（登记号 {adopted['登记号']}，"
                f"权利类型：{adopted.get('权利类型', '')}），约定日期 {sheet.get('约定日期')}，"
                f"授权期限至 {adopted.get('保护期限', '')}。"
            ),
            "签署日期": sign_date,
            "协议期限": adopted.get("保护期限", ""),
            "登记编号": agreement_no,
            "负责人": str(first_value(body, ("负责人",), "合作经办人")),
            "生效版本": "v1",
            "备注说明": (
                f"展期核验单 {sheet['核验单号']}；计划：{sheet.get('展期计划', '')}；"
                f"实际批准用途：{use}；采用登记号：{adopted['登记号']}；"
                f"期限：{adopted.get('保护期限', '')}"
            ),
            # —— 服务端关联字段：协议与实际采用的登记号、期限绑定 ——
            "单据类型": "展期合作协议",
            "展期核验单id": sheet.get("id"),
            "展期核验单号": sheet["核验单号"],
            "核验单号": sheet["核验单号"],
            "展期计划": sheet.get("展期计划", ""),
            "约定日期": sheet.get("约定日期"),
            "授权用途": use,
            "实际批准用途": use,
            "采用登记号": adopted["登记号"],
            "采用权利类型": adopted.get("权利类型", ""),
            "采用期限": adopted.get("保护期限", ""),
            "保护期限": adopted.get("保护期限", ""),
            "签署时间": now_iso,
        }

    def _link_sheet_to_agreement(self, sheet_id: int | str, agreement: dict[str, Any],
                                 adopted: dict[str, Any] | None = None) -> dict[str, Any]:
        def mutate(sheet: dict[str, Any]) -> str:
            sheet["status"] = SHEET_STATUS_SIGNED
            sheet["pending"] = False
            sheet["agreement_id"] = agreement.get("id")
            sheet["协议编号"] = agreement.get("登记编号") or agreement.get("协议编号")
            if adopted is not None:
                use = adopted.get("规范用途") or adopted.get("授权用途")
                sheet["实际批准用途"] = use
                sheet["实际采用用途"] = use
                sheet["采用登记号"] = adopted["登记号"]
                sheet["采用权利类型"] = adopted.get("权利类型", "")
                sheet["采用期限"] = adopted.get("保护期限", "")
                for item in sheet.get("授权明细", []):
                    if item.get("登记号") == adopted["登记号"]:
                        item["批准状态"] = CANDIDATE_ADOPTED
                        item["实际采用"] = True
                    else:
                        item["批准状态"] = CANDIDATE_BACKUP
            return "已关联协议"

        sheet, _ = self._mutate_sheet(sheet_id, mutate)
        return sheet or self.get_sheet(sheet_id)  # type: ignore[return-value]

    def sign_agreement(self, sheet_id: int | str, body: dict[str, Any] | None = None
                       ) -> tuple[dict[str, Any] | None, str]:
        body = body or {}
        sheet = self.get_sheet(sheet_id)
        if sheet is None:
            return None, f"展期授权核验单 {sheet_id} 不存在"
        if sheet.get("status") == SHEET_STATUS_WITHDRAWN:
            return None, "核验单已撤回，不能签订协议"

        # 幂等第一重：核验单上已记录协议。
        if sheet.get("agreement_id"):
            agreement = store.find(COOPERATION_MODULE, int(sheet["agreement_id"]))
            if agreement is not None:
                return {
                    "sheet": self.get_sheet(sheet_id),
                    "agreement": agreement,
                    "idempotent": True,
                    "duplicate": True,
                }, f"核验单 {sheet['核验单号']} 已签订协议 {agreement.get('登记编号')}，" \
                   f"原展期协议有效，未重复办理"

        # 幂等第二重：按核验单号反查协议（覆盖“提交中断、状态未落库”的重试）。
        existing = self._find_agreement_by_sheet(sheet["核验单号"])
        if existing is not None:
            linked = self._link_sheet_to_agreement(sheet_id, existing)
            return {
                "sheet": linked,
                "agreement": existing,
                "idempotent": True,
                "duplicate": True,
            }, f"查询到原核验单已提交的协议 {existing.get('登记编号')}，按原单办理，未另办有效的展期"

        candidate = self._resolve_choice(sheet, body)
        if candidate is None:
            return None, "核验单包含两项及以上备选用途，本轮合同只有一项经营用款，" \
                         "请明确实际采用的登记号或用途（现场展售/线上分发）后再签订"

        agreed = parse_date(sheet.get("约定日期"))
        term = parse_date(candidate.get("保护期限"))
        if agreed and term and term < agreed:
            return None, f"采用登记号 {candidate['登记号']} 的期限截止 {candidate.get('保护期限')}，" \
                         f"不能覆盖约定日期 {sheet.get('约定日期')}"

        # 先落协议（独立事务），再回写核验单；任一步中断后重试都会走上面的反查幂等。
        now_iso = datetime.now().replace(microsecond=0).isoformat()
        coop = self._build_cooperation(sheet, candidate, now_iso, body)
        with store.edit(COOPERATION_MODULE):
            coops = store.rows(COOPERATION_MODULE)
            coop["id"] = max((int(r.get("id", 0)) for r in coops), default=0) + 1
            coops.append(coop)

        linked_sheet = self._link_sheet_to_agreement(sheet_id, coop, adopted=candidate)
        message = (
            f"已用核验单 {sheet['核验单号']} 签订合作协议 {coop['登记编号']}，"
            f"实际采用{candidate.get('规范用途') or candidate.get('授权用途')}授权"
            f"（登记号 {candidate['登记号']}，期限 {candidate.get('保护期限')}）"
        )
        return {"sheet": linked_sheet, "agreement": coop, "idempotent": False, "duplicate": False}, message

    # ---- 5. 签订后的筹备动作 ------------------------------------------------

    def prepare(self, sheet_id: int | str, body: dict[str, Any] | None = None
                ) -> tuple[dict[str, Any] | None, str]:
        body = body or {}
        wanted_action = str(first_value(body, ("action", "筹备动作", "步骤"), "")).strip()
        complete = bool(body.get("complete") or body.get("完成"))

        def mutate(sheet: dict[str, Any]) -> str:
            if sheet.get("status") != SHEET_STATUS_SIGNED:
                raise ExtensionError("协议尚未签订，不能启动展期筹备；请先用核验单签订协议")
            use = sheet.get("实际批准用途") or sheet.get("实际采用用途")
            expected = PREPARE_KEYWORD_BY_USE.get(use or "")
            if wanted_action:
                if use and wanted_action not in (expected or "") and \
                        not (use == USE_ONSITE and "展位" in wanted_action) and \
                        not (use == USE_ONLINE and "上传" in wanted_action):
                    raise ExtensionError(
                        f"实际批准用途为「{use}」，对应筹备事项应为「{expected}」，不能执行「{wanted_action}」")
                task_name = wanted_action
            else:
                if not expected:
                    raise ExtensionError("核验单尚未确定实际批准用途，无法生成筹备事项")
                task_name = expected
            records = sheet.setdefault("筹备记录", [])
            task = next((t for t in records if t.get("事项") == task_name), None)
            if task is None:
                task = {"事项": task_name, "用途": use, "状态": "已开始",
                        "登记号": sheet.get("采用登记号"),
                        "时间": datetime.now().replace(microsecond=0).isoformat()}
                records.append(task)
            task["状态"] = "已完成" if complete else "筹备中"
            task["更新时间"] = datetime.now().replace(microsecond=0).isoformat()
            sheet["筹备事项"] = task_name
            sheet["筹备状态"] = task["状态"]
            return f"「{task_name}」已{'完成' if complete else '启动'}（用途：{use}，登记号：{sheet.get('采用登记号')}）"

        try:
            sheet, message = self._mutate_sheet(sheet_id, mutate)
        except ExtensionError as exc:
            return None, str(exc)
        return sheet, message or "筹备动作已记录"

    # ---- 6. 经营用款领取闸门 ------------------------------------------------

    def funding_block_reason(self, sheet: dict[str, Any]) -> str | None:
        if sheet.get("status") != SHEET_STATUS_SIGNED or not sheet.get("agreement_id"):
            return f"核验单 {sheet.get('核验单号')} 对应的展期协议尚未签订，经营用途不得领取用款"
        agreement = self._find_agreement_by_sheet(sheet["核验单号"])
        if agreement is None and not store.find(COOPERATION_MODULE, int(sheet["agreement_id"])):
            return f"核验单 {sheet.get('核验单号')} 未关联到有效协议，经营用途不得领取用款"
        return None

    def claim_funds(self, sheet_id: int | str, body: dict[str, Any] | None = None
                    ) -> tuple[dict[str, Any] | None, str]:
        body = body or {}
        sheet = self.get_sheet(sheet_id)
        if sheet is None:
            return None, f"展期授权核验单 {sheet_id} 不存在"
        block = self.funding_block_reason(sheet)
        if block:
            return None, block

        # 同一张核验单本轮只有一项经营用款：重复领取返回原拨付记录。
        existing = next((r for r in store.rows(FUNDING_MODULE)
                         if r.get("展期核验单号") == sheet["核验单号"]
                         or r.get("核验单号") == sheet["核验单号"]), None)
        if existing is not None:
            return {"sheet": sheet, "funding": existing, "idempotent": True}, \
                   f"该核验单的经营用款 {existing.get('登记编号') or existing.get('id')} 已领取，未重复拨付"

        amount = first_value(body, ("拨付金额", "金额", "amount", "amount"), 0)
        try:
            amount_value = float(amount)
        except (TypeError, ValueError):
            amount_value = 0.0
        use = sheet.get("实际批准用途") or sheet.get("实际采用用途") or "展期经营用途"
        now_iso = datetime.now().replace(microsecond=0).isoformat()
        funding = {
            "status": "已确认",
            "pending": False,
            "abnormal": False,
            "拨款项目": sheet.get("展期计划", f"展期经营用款-{sheet['核验单号']}"),
            "拨付金额": amount_value,
            "用途说明": f"展期经营用款（{use}）：依据核验单 {sheet['核验单号']} 与协议 "
                       f"{sheet.get('协议编号') or ''}，采用登记号 {sheet.get('采用登记号')}",
            "拨付日期": str(first_value(body, ("拨付日期", "date"), date.today().isoformat())),
            "登记编号": f"FUND-EXT-{sheet['id']:04d}",
            "负责人": str(first_value(body, ("负责人",), "合作经办人")),
            "生效版本": "v1",
            "备注说明": f"已签订协议后核拨；实际用途：{use}；关联登记号：{sheet.get('采用登记号')}；"
                       f"期限：{sheet.get('采用期限')}",
            "单据类型": "展期经营用款",
            "展期核验单id": sheet.get("id"),
            "展期核验单号": sheet["核验单号"],
            "协议编号": sheet.get("协议编号"),
            "授权用途": use,
            "采用登记号": sheet.get("采用登记号"),
            "采用期限": sheet.get("采用期限"),
            "领取时间": now_iso,
        }
        with store.edit(FUNDING_MODULE):
            rows = store.rows(FUNDING_MODULE)
            funding["id"] = max((int(r.get("id", 0)) for r in rows), default=0) + 1
            rows.append(funding)

        def mark(s: dict[str, Any]) -> str:
            s["用款状态"] = "已领取"
            s.setdefault("用款记录", []).append({
                "funding_id": funding["id"], "登记编号": funding["登记编号"],
                "拨付金额": amount_value, "时间": now_iso,
            })
            return "用款已登记"

        self._mutate_sheet(sheet_id, mark)
        return {"sheet": self.get_sheet(sheet_id), "funding": funding, "idempotent": False}, \
               f"经营用款已凭已签订的核验单领取（{funding['登记编号']}，用途：{use}）"

    # ---- 7. 核验单通用动作分派（兼容 /actions 风格调用） --------------------

    def run_sheet_action(self, sheet_id: int | str, action: str,
                         payload: dict[str, Any] | None = None
                         ) -> tuple[dict[str, Any] | None, str]:
        payload = payload or {}
        action = str(action or "").strip()
        if action in ("提交办理", "提交核验", "提交", "submit"):
            return self.submit_sheet(sheet_id)
        if action in ("确定用途", "核验批准", "批准用途", "确定实际用途", "adopt", "approve"):
            body = dict(payload)
            if payload.get("remark") and not body.get("用途") and not body.get("登记号"):
                # remark 里可能直接带「现场展售」或登记号。
                text = str(payload.get("remark"))
                use = normalize_use(text)
                if use:
                    body["用途"] = use
                elif re.search(r"[A-Za-z0-9\-]+0[23]$", text):
                    body["登记号"] = text.strip()
            return self.adopt_use(sheet_id, body)
        if action in ("签订协议", "签署协议", "签订展期协议", "sign"):
            return self.sign_agreement(sheet_id, payload)
        if action in (PREPARE_ONSITE, PREPARE_ONLINE, "筹备", "筹备展位", "准备上传", "prepare"):
            body = dict(payload)
            if action in (PREPARE_ONSITE, PREPARE_ONLINE):
                body["action"] = action
            return self.prepare(sheet_id, body)
        if action in ("领取用款", "核拨经营用款", "领取经营用款", "claim-fund"):
            return self.claim_funds(sheet_id, payload)
        if action in ("撤回核验单", "撤回", "withdraw"):
            def mutate(sheet: dict[str, Any]) -> str:
                if sheet.get("status") == SHEET_STATUS_SIGNED:
                    raise ExtensionError("核验单已签订协议，不能撤回；请走协议撤回流程")
                sheet["status"] = SHEET_STATUS_WITHDRAWN
                sheet["abnormal"] = True
                sheet["pending"] = False
                return f"核验单 {sheet['核验单号']} 已撤回"
            try:
                sheet, message = self._mutate_sheet(sheet_id, mutate)
            except ExtensionError as exc:
                return None, str(exc)
            return sheet, message or "核验单已撤回"
        return None, f"动作「{action}」不属于展期授权核验单可执行范围"


extension_service = ExtensionService()

# 语义别名：便于不同调用方按「查询 / 核验单」的命名习惯接入。
ExtensionService.query_extendable = ExtensionService.search_extendable  # type: ignore[attr-defined]
ExtensionService.query_available = ExtensionService.search_extendable  # type: ignore[attr-defined]
ExtensionService.create_verification_sheet = ExtensionService.create_sheet  # type: ignore[attr-defined]
ExtensionService.list_verification_sheets = ExtensionService.list_sheets  # type: ignore[attr-defined]
ExtensionService.get_verification_sheet = ExtensionService.get_sheet  # type: ignore[attr-defined]
ExtensionService.sign_with_sheet = ExtensionService.sign_agreement  # type: ignore[attr-defined]
ExtensionService.prepare_extension = ExtensionService.prepare  # type: ignore[attr-defined]
ExtensionService.claim_operating_funds = ExtensionService.claim_funds  # type: ignore[attr-defined]


# ---------------------------------------------------------------------------
# 供既有模块复用的闸门与查询助手
# ---------------------------------------------------------------------------

def extension_funding_gate_for_entry(entry: dict[str, Any]) -> str | None:
    """通用经费动作「核拨经费」的展期经营用款闸门。

    经费记录显式关联核验单号时按核验单状态判定；仅在用途说明提到展期经营用款、
    且对应展期计划已有签订的核验单时放行。
    """
    sheet_no = entry.get("展期核验单号") or entry.get("核验单号")
    if sheet_no:
        sheet = extension_service.get_sheet(sheet_no)
        if sheet is None:
            return f"经费关联的展期核验单 {sheet_no} 不存在，不能核拨经营用款"
        return extension_service.funding_block_reason(sheet)

    text = f"{entry.get('用途说明', '')} {entry.get('备注说明', '')} {entry.get('拨款项目', '')}"
    if "展期" in text and ("经营用款" in text or "核验单" in text):
        plan = entry.get("拨款项目", "")
        for sheet in extension_service.list_sheets():
            if sheet.get("status") == SHEET_STATUS_SIGNED and (
                    not plan or plan in str(sheet.get("展期计划", ""))
                    or str(sheet.get("展期计划", "")) in plan):
                return None
        return "展期经营用途尚未凭已签订的展期授权核验单签订协议，不得领取用款"
    return None


def search_extendable_rights(**kwargs: Any) -> dict[str, Any]:
    """模块级便捷函数，供 business 路由 / 其他服务调用。"""
    return extension_service.search_extendable(**kwargs)


# 便于排查时查看快照结构。
def dump_sheets_json() -> str:
    return json.dumps(extension_service.list_sheets(), ensure_ascii=False, indent=2)
