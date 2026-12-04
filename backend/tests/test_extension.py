"""展期授权核验单端到端测试。

覆盖任务约定的全部关键规则：
- 按约定日期 + 权利类型 + 权利人查询可展期登记，边界区分当天到期/前一天已到期；
- 核验单快照保留确切登记号，再次搜索、撤回另一产权都不改变授权对象；
- 两项备选授权同时办理时可查询实际批准的现场展售/线上分发；
- 提交中断后查原单重复签订不产生第二份有效展期协议；
- 协议关联实际采用的登记号与期限；
- 现场筹备展位、线上准备上传；未签订协议不得领取经营用款。
"""
from __future__ import annotations

import pytest


PLAN = "自动化展期计划"
HOLDER = "自动化测试合作方云锦公司"
AGREED = "2027-03-15"

# 内置种子场景（与 seed.py 中的示例数据对应）。
SEED_PLAN = "苏绣冬日展期计划"
SEED_HOLDER = "锦绣云裳文化传播有限公司"
SEED_AGREED = "2026-12-18"

NO_ONSITE = "TEST-EXT-02"   # 仅现场展售
NO_ONLINE = "TEST-EXT-03"   # 仅线上分发
NO_SAME_DAY = "TEST-EXT-BD-04"
NO_PREV_DAY = "TEST-EXT-BD-01"
NO_OTHER_HOLDER = "TEST-EXT-OTHER-05"
NO_OTHER_TYPE = "TEST-EXT-PAT-06"
NO_WITHDRAW = "TEST-EXT-WD-09"


@pytest.fixture
def client(reset_store):
    from app.main import app as fastapi_app
    from fastapi.testclient import TestClient
    return TestClient(fastapi_app)


def _make_right(client, *, no, rtype, holder=HOLDER, expiry="2028-12-31", confirm=True):
    resp = client.post("/api/rights", json={"values": {
        "权利类型": rtype, "登记号": no, "权利人": holder, "保护期限": expiry,
        "登记编号": f"RIGH-{no}", "负责人": "合作经办人",
    }})
    assert resp.status_code == 200
    data = resp.json()
    assert data["ok"] is True, data
    rid = data["entry"]["id"]
    if confirm:
        action = client.post(f"/api/rights/{rid}/actions", json={"action": "登记产权"})
        assert action.json()["ok"] is True, action.json()
    return rid


def _seed_scenario(client):
    """构造题目描述的双备选 + 边界 + 过滤干扰数据（独立权利人/日期，避免与种子混淆）。"""
    _make_right(client, no=NO_ONSITE, rtype="现场展售", expiry="2028-03-14")
    _make_right(client, no=NO_ONLINE, rtype="线上分发", expiry="2028-12-31")
    _make_right(client, no=NO_SAME_DAY, rtype="现场展售", expiry=AGREED)
    _make_right(client, no=NO_PREV_DAY, rtype="线上分发", expiry="2027-03-14")
    _make_right(client, no=NO_OTHER_HOLDER, rtype="现场展售",
                holder="另一家自动化测试研究院", expiry="2029-01-01")
    _make_right(client, no=NO_OTHER_TYPE, rtype="外观设计专利", expiry="2029-06-30")
    _make_right(client, no=NO_WITHDRAW, rtype="现场展售", expiry="2029-01-01")


def _query(client, **params):
    return client.get("/api/extension/available", params=params)


# ---- 1. 查询：三条件同时满足 + 边界日期区分 ------------------------------

def test_query_requires_date_type_holder_and_boundary(client):
    _seed_scenario(client)

    resp = _query(client, **{"约定日期": AGREED, "权利类型": "现场展售", "权利人": HOLDER})
    assert resp.status_code == 200
    data = resp.json()
    numbers = [item["登记号"] for item in data["items"]]
    assert NO_ONSITE in numbers
    assert NO_SAME_DAY in numbers          # 当天到期仍命中
    assert NO_ONLINE not in numbers         # 权利类型不符
    assert NO_PREV_DAY not in numbers      # 前一天已到期
    assert NO_OTHER_HOLDER not in numbers  # 权利人不符
    assert NO_OTHER_TYPE not in numbers    # 权利类型不符

    same = next(item for item in data["items"] if item["登记号"] == NO_SAME_DAY)
    assert same["到期边界"] == "当天到期"
    assert same["覆盖约定日期"] is True
    onsite = next(item for item in data["items"] if item["登记号"] == NO_ONSITE)
    assert onsite["到期边界"] == "期限覆盖"
    assert onsite["授权用途"] == "现场展售"

    # 边界汇总把当天到期列出；前一天到期的线上边界在专项用例中验证。
    boundary = data["boundary"]
    assert [x["登记号"] for x in boundary["same_day_expiry"]] == [NO_SAME_DAY]
    assert boundary["previous_day_expired"] == []


def test_query_online_type_reports_previous_day_expired(client):
    _seed_scenario(client)
    resp = _query(client, **{"约定日期": AGREED, "权利类型": "线上分发", "权利人": HOLDER})
    data = resp.json()
    numbers = [item["登记号"] for item in data["items"]]
    assert numbers == [NO_ONLINE]
    assert [x["登记号"] for x in data["boundary"]["previous_day_expired"]] == [NO_PREV_DAY]
    prev = data["boundary"]["previous_day_expired"][0]
    assert prev["保护期限"] == "2027-03-14"


def test_boundary_shifts_when_agreed_date_moves_one_day(client):
    _seed_scenario(client)
    # 约定日期后移一天：原“当天到期”的 BD-04 变成前一天已到期并移出结果。
    resp = _query(client, **{"约定日期": "2027-03-16", "权利类型": "现场展售", "权利人": HOLDER})
    data = resp.json()
    numbers = [item["登记号"] for item in data["items"]]
    assert NO_SAME_DAY not in numbers
    assert NO_ONSITE in numbers
    assert [x["登记号"] for x in data["boundary"]["previous_day_expired"]] == [NO_SAME_DAY]


def test_query_alias_paths_and_service(client):
    _seed_scenario(client)
    for path in ("/api/extension-check/available", "/api/renewal/available",
                 "/api/rights/extension/available", "/api/business/extension/available"):
        resp = client.get(path, params={"约定日期": AGREED, "权利类型": "现场展售", "权利人": HOLDER})
        assert resp.status_code == 200, path
        assert any(it["登记号"] == NO_ONSITE for it in resp.json()["items"]), path

    from app.services.rights import RightsService
    result = RightsService().query_extendable(
        agreed_date=AGREED, right_type="线上分发", holder=HOLDER)
    assert [it["登记号"] for it in result["items"]] == [NO_ONLINE]


# ---- 2. 核验单快照：确切登记号固化，不受再搜索/撤回影响 ------------------

def _create_sheet(client, numbers, *, plan=PLAN, holder=HOLDER, date=AGREED, envelope=True):
    body = {"values": {
        "展期计划": plan, "约定日期": date, "权利人": holder,
        "权利类型": "现场展售+线上分发", "登记号": numbers,
    }} if envelope else {
        "展期计划": plan, "约定日期": date, "权利人": holder, "登记号": numbers,
    }
    return client.post("/api/extension/sheets", json=body)


def test_sheet_snapshot_keeps_exact_numbers_immune_to_research_and_withdraw(client):
    _seed_scenario(client)
    resp = _create_sheet(client, [NO_ONSITE, NO_ONLINE])
    assert resp.json()["ok"] is True, resp.json()
    sheet = resp.json()["entry"]
    sid = sheet["id"]
    sheet_no = sheet["核验单号"]
    assert sheet["登记号"] == [NO_ONSITE, NO_ONLINE]
    assert [c["登记号"] for c in sheet["授权明细"]] == [NO_ONSITE, NO_ONLINE]
    assert sheet["授权明细"][0]["保护期限"] == "2028-03-14"

    # 再次搜索（改变查询条件/分页）不影响核验单。
    again = _query(client, **{"约定日期": AGREED, "权利类型": "线上分发", "权利人": HOLDER})
    assert [it["登记号"] for it in again.json()["items"]] == [NO_ONLINE]

    # 撤回“另一产权”（WD-09），核验单授权对象不变。
    wd_id = client.get("/api/rights").json()
    wd_row = next(r for r in wd_id["items"] if r["登记号"] == NO_WITHDRAW)
    action = client.post(f"/api/rights/{wd_row['id']}/actions", json={"action": "撤回记录"})
    assert action.json()["ok"] is True

    fetched = client.get(f"/api/extension/sheets/{sid}").json()
    assert fetched["核验单号"] == sheet_no
    assert fetched["登记号"] == [NO_ONSITE, NO_ONLINE]
    assert [c["登记号"] for c in fetched["授权明细"]] == [NO_ONSITE, NO_ONLINE]
    assert fetched["授权明细"][0]["到期边界"] == "期限覆盖"

    # 列表接口也能在产权侧定位到这张核验单。
    listed = client.get("/api/extension/sheets").json()
    assert listed["total"] == 1
    assert listed["items"][0]["id"] == sid

    # 通用资源风格路径同样可查。
    generic = client.get(f"/api/extension_sheet/{sid}")
    assert generic.status_code == 200
    assert generic.json()["登记号"] == [NO_ONSITE, NO_ONLINE]


def test_create_sheet_requires_date_and_numbers(client):
    _seed_scenario(client)
    bad = client.post("/api/extension/sheets", json={"values": {"约定日期": "", "登记号": [NO_ONSITE]}})
    assert bad.json()["ok"] is False
    bad2 = client.post("/api/extension/sheets", json={"values": {"约定日期": AGREED, "登记号": []}})
    assert bad2.json()["ok"] is False
    missing = client.post("/api/extension/sheets", json={
        "values": {"约定日期": AGREED, "登记号": ["NOT-EXIST-99"]}})
    assert missing.json()["ok"] is False
    assert "NOT-EXIST-99" in missing.json()["message"]


def test_sheet_idempotent_creation_with_token(client):
    _seed_scenario(client)
    body = {"values": {"约定日期": AGREED, "权利人": HOLDER, "登记号": [NO_ONSITE],
                       "idempotency_key": "token-abc"}}
    r1 = client.post("/api/extension/sheets", json=body).json()
    r2 = client.post("/api/extension/sheets", json=body).json()
    assert r1["entry"]["id"] == r2["entry"]["id"]
    assert client.get("/api/extension/sheets").json()["total"] == 1


# ---- 3. 双授权同时办理，查询实际批准用途 -------------------------------

def test_dual_candidates_processing_and_actual_use_query(client):
    _seed_scenario(client)
    sheet = _create_sheet(client, [NO_ONSITE, NO_ONLINE]).json()["entry"]
    sid = sheet["id"]

    submitted = client.post(f"/api/extension/sheets/{sid}/submit", json={})
    assert submitted.json()["ok"] is True
    approval = client.get(f"/api/extension/sheets/{sid}/approval").json()
    assert approval["status"] == "办理中"
    assert {c["办理状态"] for c in approval["candidates"]} == {"办理中"}
    assert approval["实际批准用途"] is None

    # 两项备选且本轮只有一项用款：不指定采用对象不能签订。
    sign_bad = client.post(f"/api/extension/sheets/{sid}/sign", json={})
    assert sign_bad.json()["ok"] is False
    assert "登记号" in sign_bad.json()["message"] or "用途" in sign_bad.json()["message"]

    # 明确采用 02 现场展售。
    sign = client.post(f"/api/extension/sheets/{sid}/sign",
                       json={"登记号": NO_ONSITE}).json()
    assert sign["ok"] is True, sign
    sheet_after = client.get(f"/api/extension/sheets/{sid}").json()
    assert sheet_after["实际批准用途"] == "现场展售"
    assert sheet_after["采用登记号"] == NO_ONSITE
    assert sheet_after["采用期限"] == "2028-03-14"
    assert sheet_after["status"] == "已签订"

    approval = client.get(f"/api/extension/sheets/{sid}/approval").json()
    assert approval["实际批准用途"] == "现场展售"
    adopted = next(c for c in approval["candidates"] if c["登记号"] == NO_ONSITE)
    backup = next(c for c in approval["candidates"] if c["登记号"] == NO_ONLINE)
    assert adopted["批准状态"] == "实际采用"
    assert backup["批准状态"] == "备选未采用"


def test_online_use_records_online_distribution_and_preparation(client):
    _seed_scenario(client)
    sid = _create_sheet(client, [NO_ONSITE, NO_ONLINE]).json()["entry"]["id"]
    sign = client.post(f"/api/extension/sheets/{sid}/sign",
                       json={"用途": "线上分发"}).json()
    assert sign["ok"] is True, sign
    sheet = client.get(f"/api/extension/sheets/{sid}").json()
    assert sheet["实际批准用途"] == "线上分发"
    assert sheet["采用登记号"] == NO_ONLINE

    prep = client.post(f"/api/extension/sheets/{sid}/prepare", json={}).json()
    assert prep["ok"] is True
    sheet = client.get(f"/api/extension/sheets/{sid}").json()
    assert sheet["筹备事项"] == "准备上传"
    assert sheet["筹备状态"] == "筹备中"

    # 用途与筹备动作不匹配时拒绝。
    wrong = client.post(f"/api/extension/sheets/{sid}/prepare",
                        json={"action": "筹备展位"}).json()
    assert wrong["ok"] is False


def test_onsite_use_prepares_booth_via_action_dispatch(client):
    _seed_scenario(client)
    sid = _create_sheet(client, [NO_ONSITE, NO_ONLINE]).json()["entry"]["id"]
    client.post(f"/api/extension/sheets/{sid}/sign", json={"登记号": NO_ONSITE})
    # 统一 actions 分派：筹备展位。
    prep = client.post(f"/api/extension/sheets/{sid}/actions",
                       json={"action": "筹备展位"}).json()
    assert prep["ok"] is True, prep
    sheet = client.get(f"/api/extension/sheets/{sid}").json()
    assert sheet["筹备事项"] == "筹备展位"

    done = client.post(f"/api/extension/sheets/{sid}/prepare",
                       json={"action": "筹备展位", "complete": True}).json()
    assert done["ok"] is True
    assert client.get(f"/api/extension/sheets/{sid}").json()["筹备状态"] == "已完成"


def test_prepare_before_sign_blocked(client):
    _seed_scenario(client)
    sid = _create_sheet(client, [NO_ONSITE]).json()["entry"]["id"]
    prep = client.post(f"/api/extension/sheets/{sid}/prepare", json={}).json()
    assert prep["ok"] is False
    assert "签订协议" in prep["message"]


# ---- 4. 中断重查原单：幂等，不另办有效展期 ------------------------------

def test_sign_retry_is_idempotent_no_duplicate_agreement(client):
    _seed_scenario(client)
    sid = _create_sheet(client, [NO_ONSITE, NO_ONLINE]).json()["entry"]["id"]

    first = client.post(f"/api/extension/sheets/{sid}/sign",
                         json={"登记号": NO_ONSITE}).json()
    assert first["ok"] is True
    agreement_id = first["entry"]["agreement_id"]
    assert agreement_id is not None

    # 模拟提交中断后经办人查原单并再次提交。
    original = client.get(f"/api/extension/sheets/{sid}").json()
    assert original["id"] == sid
    retry = client.post(f"/api/extension/sheets/{sid}/sign",
                         json={"登记号": NO_ONSITE}).json()
    assert retry["ok"] is True
    assert retry["entry"]["agreement_id"] == agreement_id

    # 合作协议中只有一份关联这张核验单的有效协议。
    coops = client.get("/api/cooperation", params={"size": 200}).json()["items"]
    linked = [c for c in coops if c.get("展期核验单号") == original["核验单号"]]
    assert len(linked) == 1
    assert linked[0]["id"] == agreement_id
    assert linked[0]["status"] == "已确认"

    # 通用 actions 路径重复签订同样幂等。
    again = client.post(f"/api/extension_sheet/{sid}/actions",
                        json={"action": "签订协议", "登记号": NO_ONSITE}).json()
    assert again["ok"] is True
    coops = client.get("/api/cooperation", params={"size": 200}).json()["items"]
    linked = [c for c in coops if c.get("展期核验单号") == original["核验单号"]]
    assert len(linked) == 1


# ---- 5. 协议与实际登记号、期限关联 ---------------------------------------

def test_agreement_links_adopted_registration_and_term(client):
    _seed_scenario(client)
    sheet = _create_sheet(client, [NO_ONSITE, NO_ONLINE]).json()["entry"]
    sid = sheet["id"]
    client.post(f"/api/extension/sheets/{sid}/sign", json={"登记号": NO_ONLINE})

    coops = client.get("/api/cooperation", params={"size": 200}).json()["items"]
    agreement = next(c for c in coops if c.get("展期核验单号") == sheet["核验单号"])
    assert agreement["采用登记号"] == NO_ONLINE
    assert agreement["授权用途"] == "线上分发"
    assert agreement["采用期限"] == "2028-12-31"
    assert agreement["协议期限"] == "2028-12-31"
    assert agreement["约定日期"] == AGREED
    assert agreement["合作方"] == HOLDER

    # 协议详情接口可读。
    fetched = client.get(f"/api/cooperation/{agreement['id']}")
    assert fetched.status_code == 200
    assert fetched.json()["采用登记号"] == NO_ONLINE


# ---- 6. 经营用款闸门 -----------------------------------------------------

def test_operating_funds_blocked_before_sign_and_allowed_after(client):
    _seed_scenario(client)
    sid = _create_sheet(client, [NO_ONSITE, NO_ONLINE]).json()["entry"]["id"]

    # 未签：专用领取接口拦截，且不产生拨付记录。
    claim = client.post(f"/api/extension/sheets/{sid}/claim-fund",
                        json={"拨付金额": 60000}).json()
    assert claim["ok"] is False
    assert "签订" in claim["message"]
    funds = client.get("/api/funding", params={"size": 200}).json()["items"]
    assert not any(f.get("展期核验单号") for f in funds)

    # 通用经费动作闸门：一张描述展期经营用款的经费单在签订前不能核拨。
    f_resp = client.post("/api/funding", json={"values": {
        "拨款项目": PLAN, "拨付金额": 60000,
        "用途说明": "展期经营用款：现场展售筹备展位", "拨付日期": AGREED}}).json()
    assert f_resp["ok"] is True
    fid = f_resp["entry"]["id"]
    block = client.post(f"/api/funding/{fid}/actions", json={"action": "核拨经费"}).json()
    assert block["ok"] is False
    assert "签订" in block["message"]
    assert client.get(f"/api/funding/{fid}").json()["status"] == "草稿"

    # 签订现场用途协议后，通用核拨放行。
    sign = client.post(f"/api/extension/sheets/{sid}/sign",
                       json={"登记号": NO_ONSITE}).json()
    assert sign["ok"] is True
    ok_action = client.post(f"/api/funding/{fid}/actions", json={"action": "核拨经费"}).json()
    assert ok_action["ok"] is True, ok_action
    assert client.get(f"/api/funding/{fid}").json()["status"] == "已确认"

    # 专用领取接口成功并幂等。
    claim1 = client.post(f"/api/extension/sheets/{sid}/claim-fund",
                         json={"拨付金额": 60000}).json()
    assert claim1["ok"] is True, claim1
    claim2 = client.post(f"/api/extension/sheets/{sid}/claim-fund",
                         json={"拨付金额": 60000}).json()
    assert claim2["ok"] is True
    assert claim2["entry"]["用款状态"] == "已领取"
    funds = client.get("/api/funding", params={"size": 200}).json()["items"]
    sheet_funds = [f for f in funds if f.get("展期核验单号")]
    assert len(sheet_funds) == 1  # 同一张核验单只有一项经营用款


# ---- 7. 内置示例场景（02 现场展售 / 03 线上分发） -----------------------

def test_seed_scenario_dual_registrations(client):
    # reset_store 已用 SEED_ROWS 重建库，直接验证题目给定的示例数据。
    onsite = _query(client, **{"约定日期": SEED_AGREED, "权利类型": "现场展售", "权利人": SEED_HOLDER}).json()
    numbers = [it["登记号"] for it in onsite["items"]]
    assert "ZY-2026-XZ-02" in numbers
    assert "ZY-2026-BD-04" in numbers  # 当天到期边界

    online = _query(client, **{"约定日期": SEED_AGREED, "权利类型": "线上分发", "权利人": SEED_HOLDER}).json()
    assert [it["登记号"] for it in online["items"]] == ["ZY-2026-XS-03"]
    assert [x["登记号"] for x in online["boundary"]["previous_day_expired"]] == ["ZY-2026-BD-01"]

    # 端到端：用内置 02/03 生成核验单并签订线上分发。
    sheet = client.post("/api/extension/sheets", json={"values": {
        "展期计划": SEED_PLAN, "约定日期": SEED_AGREED, "权利人": SEED_HOLDER,
        "登记号": ["ZY-2026-XZ-02", "ZY-2026-XS-03"]}}).json()["entry"]
    sign = client.post(f"/api/extension/sheets/{sheet['id']}/sign",
                       json={"登记号": "ZY-2026-XS-03"}).json()
    assert sign["ok"] is True
    sheet_after = client.get(f"/api/extension/sheets/{sheet['id']}").json()
    assert sheet_after["实际批准用途"] == "线上分发"
    prep = client.post(f"/api/extension/sheets/{sheet['id']}/prepare", json={}).json()
    assert prep["ok"] is True
    assert client.get(f"/api/extension/sheets/{sheet['id']}").json()["筹备事项"] == "准备上传"
