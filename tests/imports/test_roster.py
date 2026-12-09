# -*- coding: utf-8 -*-
"""会员名册对账：投标稿 11 个验证点 + 官方 4 条验收的自动断言。"""
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from app.imports.loader import (  # noqa: E402
    build_ctx, reconcile_from_csv, empty_report,
)
from app.imports.mappers.roster import (  # noqa: E402
    MemberRosterMapper, RosterError, CHECK_IDS, USCC_RE,
)
from app.imports.sheets import write_confirm_sheet, COLS  # noqa: E402

FIX = ROOT / "fixtures"
MAIN = ("roster_batch.csv", "roster_batch.meta.json")
TIER = ("roster_tier_only.csv", "roster_tier_only.meta.json")
LOWC = ("roster_low_cov.csv", "roster_low_cov.meta.json")


def ctx_of(pair):
    return build_ctx(str(FIX / pair[0]), str(FIX / pair[1]))


def rpt_of(pair):
    return reconcile_from_csv(str(FIX / pair[0]), str(FIX / pair[1]))


def ck(rpt, cid):
    return next(c for c in rpt["checks"] if c["id"] == cid)


# ---------- 验收1 / AC1：7 项齐备 ----------
def test_seven_checks():
    rpt = rpt_of(MAIN)
    assert {c["id"] for c in rpt["checks"]} == set(CHECK_IDS)
    assert len(rpt["checks"]) == 7
    assert rpt["check_ids"] == list(CHECK_IDS)
    for c in rpt["checks"]:
        for k in ("title", "passed", "severity", "expected", "actual", "diff", "rows"):
            assert k in c, (c["id"], k)


# ---------- 验收2 / AC2：等级不一致 ----------
def test_tier_mismatch():
    rpt = rpt_of(TIER)
    c = ck(rpt, "tier_dist")
    assert c["passed"] is False
    assert "GOLD" in c["diff"] and "SILVER" in c["diff"]
    assert c["diff"]["GOLD"]["src"] - c["diff"]["GOLD"]["in"] == 1
    assert all(x["passed"] for x in rpt["checks"] if x["id"] != "tier_dist")


def test_tier_fixed_back_to_gold():
    """把错导企业改回 GOLD -> tier_dist passed=True。"""
    ctx = ctx_of(TIER)
    for comp in ctx["companies"]:
        if comp.name == "虚构会员企业001":
            comp.tier_code = "GOLD"
    assert ck(MemberRosterMapper().reconcile(ctx), "tier_dist")["passed"] is True


# ---------- 验收3 / AC3：expected_count 名单 ----------
def test_expected_count():
    rpt = rpt_of(MAIN)
    c = ck(rpt, "expected_count")
    assert c["passed"] is False
    d = c["diff"]
    assert len(d["extra"]) == 2 and len(d["missing"]) == 1
    assert len(d["extra"]) - len(d["missing"]) == c["actual"] - c["expected"]
    assert (c["actual"], c["expected"]) == (11, 10)
    ctx = ctx_of(MAIN)
    active = sorted(x.name for x in ctx["companies"] if x.status == "active")
    assert set(d["extra"]) <= set(active)
    assert not (set(d["missing"]) & set(active))


# ---------- 验收4 / AC4：确认单行数与截图 ----------
def test_sheet_rows_and_header(tmp_path):
    from openpyxl import load_workbook
    ctx = ctx_of(MAIN)
    rpt = MemberRosterMapper().reconcile(ctx)
    p = str(tmp_path / "confirm.xlsx")
    info = write_confirm_sheet(rpt, ctx["companies"], ctx["company_mobiles"],
                               ctx["company_emails"], p)
    wb = load_workbook(p)
    ws = wb["确认单"]
    assert info["data_rows"] == ws.max_row - 3 == rpt["totals"]["n_in"] == 34
    assert [x.value for x in ws[3]] == COLS
    assert rpt["batch_no"] in ws["A1"].value
    assert rpt["imported_at"] in ws["A2"].value
    assert all(ws.cell(row=r, column=8).value is None for r in range(4, ws.max_row + 1))
    # 有效信用代码写后 6 位；无效/缺失代码留空，不伪造尾号
    for r in range(4, ws.max_row + 1):
        v = ws.cell(row=r, column=2).value
        assert v is None or len(str(v)) == 6


# ---------- 验收5：企业行守恒 ----------
def test_org_rows():
    t = rpt_of(MAIN)["totals"]
    assert (t["n_src"], t["n_in"], t["n_err"], t["n_dup"]) == (40, 34, 2, 4)
    assert t["n_src"] == t["n_in"] + t["n_err"] + t["n_dup"]


# ---------- 验收6：联系人守恒 ----------
def test_contacts():
    t = rpt_of(MAIN)["totals"]
    assert (t["c_split"], t["c_in"], t["c_dup"], t["c_err"]) == (62, 55, 4, 3)
    assert t["c_split"] == t["c_in"] + t["c_dup"] + t["c_err"]


# ---------- 验收7：状态分布逐项一致 ----------
def test_status_dist():
    rpt = rpt_of(MAIN)
    c = ck(rpt, "status_dist")
    assert c["passed"] is True and c["diff"] == {}
    assert set(c["expected"]) == set(c["actual"]) == {"active", "expired", "frozen"}


# ---------- 验收8：覆盖率 ----------
def test_credit_cov():
    rpt = rpt_of(MAIN)
    c = ck(rpt, "credit_cov")
    assert rpt["totals"]["coverage"] == round(28 / 34, 2) == 0.82
    assert c["passed"] is True and c["severity"] == "info"
    assert c["actual"] == 0.82
    low = rpt_of(LOWC)
    lc = ck(low, "credit_cov")
    assert low["totals"]["coverage"] == round(26 / 34, 2) == 0.76
    assert lc["passed"] is False and lc["severity"] == "warning"
    assert all(bool(USCC_RE.fullmatch(x)) for x in
               [c.uscc for c in ctx_of(MAIN)["companies"] if len(c.uscc) == 18])


def test_zero_entities_no_divzero():
    ctx = ctx_of(MAIN)
    ctx["companies"] = []
    rpt = MemberRosterMapper().reconcile(ctx)
    assert ck(rpt, "credit_cov")["actual"] == 0.0


# ---------- 验收9：主联系人缺失 ----------
def test_primary_missing():
    rpt = rpt_of(MAIN)
    c = ck(rpt, "primary_missing")
    assert len(c["rows"]) == 3
    assert {x["reason"] for x in c["rows"]} == {"BOTH"}
    assert "虚构会员企业032" in {x["name"] for x in c["rows"]}


# ---------- 验收10：确认单字段 ----------
def test_sheet_columns(tmp_path):
    ctx = ctx_of(MAIN)
    rpt = MemberRosterMapper().reconcile(ctx)
    p = str(tmp_path / "c.xlsx")
    write_confirm_sheet(rpt, ctx["companies"], ctx["company_mobiles"],
                        ctx["company_emails"], p)
    from openpyxl import load_workbook
    ws = load_workbook(p)["确认单"]
    assert [x.value for x in ws[3]] == [
        "企业名称", "信用代码后6位", "会员等级", "状态", "到期日",
        "主联系人是否齐全", "客户经理", "确认",
    ]


# ---------- 验收11：边界 ----------
def test_empty_file_still_seven_checks():
    rpt = empty_report("BATCH-EMPTY")
    assert len(rpt["checks"]) == 7
    assert all(c["passed"] for c in rpt["checks"])
    with pytest.raises(RosterError) as e:
        build_ctx(str(FIX / "roster_empty.csv"), None)
    assert e.value.code == "E_ROSTER_EMPTY" and e.value.http == 422


def test_missing_tier_column():
    p = FIX / "no_tier.csv"
    p.write_text("line_no,name,uscc,status\nx,n,u,a\n", encoding="utf-8-sig")
    try:
        with pytest.raises(RosterError) as e:
            build_ctx(str(p), None)
        assert e.value.code == "E_ROSTER_NO_TIER"
    finally:
        p.unlink()


def test_duplicate_batch_idempotent():
    ctx = ctx_of(MAIN)
    r1 = MemberRosterMapper().reconcile(ctx)
    r2 = MemberRosterMapper().reconcile(dict(ctx))
    assert r1["batch_no"] == r2["batch_no"]
    assert r1["checks"] == r2["checks"]


def test_sheet_split_over_5000(tmp_path):
    ctx = ctx_of(MAIN)
    rpt = MemberRosterMapper().reconcile(ctx)
    companies = []
    mobiles, emails = {}, {}
    for i in range(5005):
        n = "虚构企业分页%05d" % i
        companies.append(type(ctx["companies"][0])(
            name=n, uscc=USCC_RE.pattern and "0" * 18, tier_code="BRONZE",
            status="active", expire_date="2027-01-01", manager="虚构客户经理"))
        mobiles[n], emails[n] = [], []
    # 用一个假的 n_in 一致报告
    rpt2 = dict(rpt)
    info = write_confirm_sheet(rpt2, companies, mobiles, emails,
                               str(tmp_path / "big.xlsx"))
    assert info["data_rows"] == 5005
    from openpyxl import load_workbook
    wb = load_workbook(str(tmp_path / "big.xlsx"))
    total = sum(1 for ws in wb.worksheets
                for r in range(4, ws.max_row + 1) if ws.cell(row=r, column=1).value)
    assert total == 5005


def test_expected_none_skipped():
    rpt = rpt_of(LOWC)
    c = ck(rpt, "expected_count")
    assert c["actual"]["skipped"] is True


# ---------- R1 修复：错误码 / 分页 / 软删除 ----------
def test_dup_batch_409_and_idempotent_200():
    from app.imports import batch_store
    batch_store.reset()
    rpt = rpt_of(MAIN)
    first = batch_store.submit(rpt["batch_no"], rpt)
    second = batch_store.submit(rpt["batch_no"], dict(rpt))
    assert first["status"] == 200 and first["idempotent"] is False
    assert second["status"] == 200 and second["idempotent"] is True
    assert first["report"]["checks"] == second["report"]["checks"]
    with pytest.raises(RosterError) as e:
        batch_store.reject_duplicate(rpt["batch_no"])
    assert e.value.code == "E_ROSTER_DUP_BATCH" and e.value.http == 409
    batch_store.reset()


def test_xlsx_failure_falls_back_csv(tmp_path):
    ctx = ctx_of(MAIN)
    rpt = MemberRosterMapper().reconcile(ctx)
    # 传一个目录作为 xlsx 路径 -> openpyxl 保存失败
    with pytest.raises(RosterError) as e:
        write_confirm_sheet(rpt, ctx["companies"], ctx["company_mobiles"],
                            ctx["company_emails"], str(tmp_path))
    assert e.value.code == "E_ROSTER_XLSX" and e.value.http == 500
    assert "E_ROSTER_XLSX" not in e.value.message  # 消息是回退说明


def test_page_split_exactly_5000(tmp_path):
    ctx = ctx_of(MAIN)
    rpt = MemberRosterMapper().reconcile(ctx)
    companies = []
    mobiles, emails = {}, {}
    for i in range(5005):
        n = "虚构企业分页%05d" % i
        companies.append(type(ctx["companies"][0])(
            name=n, uscc="0" * 18, tier_code="BRONZE", status="active",
            expire_date="2027-01-01", manager="虚构客户经理"))
        mobiles[n], emails[n] = [], []
    p = str(tmp_path / "big.xlsx")
    write_confirm_sheet(dict(rpt), companies, mobiles, emails, p)
    from openpyxl import load_workbook
    wb = load_workbook(p)
    counts = [sum(1 for r in range(4, ws.max_row + 1)
                  if ws.cell(row=r, column=1).value) for ws in wb.worksheets]
    assert counts[0] == 5000, counts
    assert sum(counts) == 5005


def test_deleted_at_excluded(tmp_path):
    ctx = ctx_of(MAIN)
    ctx["companies"][0].deleted_at = "2026-11-15T10:00:00+08:00"
    rpt = MemberRosterMapper().reconcile(ctx)
    assert rpt["totals"]["n_in"] == 33
    assert all(c.name != "虚构会员企业001" for c in ctx["companies"]
               if not c.deleted_at)


# ---------- R3 终审修复 ----------
def test_deleted_not_in_sheet(tmp_path):
    ctx = ctx_of(MAIN)
    ctx["companies"][0].deleted_at = "2026-11-15T10:00:00+08:00"
    rpt = MemberRosterMapper().reconcile(ctx)
    p = str(tmp_path / "del.xlsx")
    write_confirm_sheet(rpt, ctx["companies"], ctx["company_mobiles"],
                        ctx["company_emails"], p)
    from openpyxl import load_workbook
    wb = load_workbook(p)
    ws = wb["确认单"]
    names = [ws.cell(row=r, column=1).value for r in range(4, ws.max_row + 1)]
    assert "虚构会员企业001" not in names
    assert ws.max_row - 3 == rpt["totals"]["n_in"] == 33


def test_reconcile_recomputes_from_source():
    """篡改 ctx 传入汇总值不改变结果：重建自原始输入。"""
    ctx = ctx_of(MAIN)
    ctx["n_err"] = 999
    ctx["n_dup"] = 999
    ctx["c_in"] = 0
    rpt = MemberRosterMapper().reconcile(ctx)
    t = rpt["totals"]
    assert (t["n_err"], t["n_dup"]) == (2, 4)
    assert t["c_in"] == 55
    assert ck(rpt, "org_rows")["passed"] is True
    assert ck(rpt, "contacts")["passed"] is True


def test_tier_fixture_has_no_missing_primary():
    rpt = rpt_of(TIER)
    assert ck(rpt, "primary_missing")["rows"] == []
    assert ck(rpt, "tier_dist")["passed"] is False
    assert all(x["passed"] for x in rpt["checks"] if x["id"] != "tier_dist")


def test_expected_name_list_length_checked():
    ctx = ctx_of(MAIN)
    ctx["expected_names"] = ctx["expected_names"][:-1]  # 9 家 vs expected=10
    rpt = MemberRosterMapper().reconcile(ctx)
    c = ck(rpt, "expected_count")
    assert c["passed"] is False
    assert c["diff"]["name_len_bad"] is True
