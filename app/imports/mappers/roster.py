# -*- coding: utf-8 -*-
"""MemberRosterMapper.reconcile() —— 会员名册对账钩子。

由导入器在事务末尾调用；只做「向对账报告追加 7 个检查项」，不做文件解析本体。
所有输入来自 ctx；不访问外部服务，数据全部虚构。
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field

USCC_RE = re.compile(r"^[0-9A-HJ-NPQRTUWXY]{18}$")
COV_MIN = 0.80

CHECK_IDS = (
    "org_rows", "contacts", "tier_dist", "status_dist",
    "credit_cov", "primary_missing", "expected_count",
)

CHECK_TITLES = {
    "org_rows": "企业行守恒",
    "contacts": "联系人守恒",
    "tier_dist": "会员等级分布逐项一致",
    "status_dist": "会员状态分布逐项一致",
    "credit_cov": "信用代码覆盖率",
    "primary_missing": "主联系人缺失清单",
    "expected_count": "期望会员企业数核对",
}


class RosterError(Exception):
    def __init__(self, code: str, http: int, message: str):
        super().__init__(message)
        self.code, self.http, self.message = code, http, message


@dataclass
class Company:
    name: str
    uscc: str
    tier_code: str
    status: str
    expire_date: str
    manager: str
    mobiles: list = field(default_factory=list)
    emails: list = field(default_factory=list)
    line_no: int = 0
    deleted_at: str = ""


@dataclass
class Contact:
    company: str
    value: str
    kind: str            # mobile | email
    disposition: str     # in | dup | err
    reason: str = ""


def _check(cid, passed, expected, actual, diff=None, rows=None, severity="info"):
    return {
        "id": cid, "title": CHECK_TITLES[cid], "passed": bool(passed),
        "severity": severity, "expected": expected, "actual": actual,
        "diff": diff if diff is not None else {}, "rows": rows or [],
    }


def _usable_mobile(v: str) -> bool:
    return bool(v) and "*" not in v and bool(re.fullmatch(r"1\d{10}", v))


def _usable_email(v: str) -> bool:
    return bool(v) and "@" in v and "." in v.split("@")[-1]


def _dist(values):
    d = {}
    for v in values:
        d[v] = d.get(v, 0) + 1
    return d


class MemberRosterMapper:
    """对账钩子：reconcile(ctx) -> dict。

    ctx 必备键：batch_no, imported_at, source_rows, companies, contacts,
    n_src, n_in, n_err, n_dup, c_split, c_in, c_dup, c_err, dup_rows,
    error_rows, expected_member_count(可空), expected_names(list)。
    """

    def reconcile(self, ctx: dict) -> dict:
        # 软删除企业不入 N_IN、不入确认单、不参与各分布
        companies = [c for c in ctx["companies"] if not c.deleted_at]
        contacts = ctx["contacts"]
        source_rows = ctx["source_rows"]
        # 全部从原始输入独立重算，不依赖导入器传入的汇总值，避免同源恒等式
        n_src = len(source_rows)
        n_in = len(companies)          # deleted_at 非空不入 N_IN
        n_err = sum(1 for r in source_rows if r.get("row_kind") == "error")
        n_dup = sum(1 for r in source_rows if r.get("row_kind") == "duplicate")
        c_split = len(contacts)
        c_in = sum(1 for c in contacts if c.disposition == "in")
        c_dup = sum(1 for c in contacts if c.disposition == "dup")
        c_err = sum(1 for c in contacts if c.disposition == "err")

        checks = []

        # 1. 企业行守恒 N_SRC == N_IN + N_ERR + N_DUP
        checks.append(_check(
            "org_rows", n_src == n_in + n_err + n_dup,
            n_src, {"n_in": n_in, "n_err": n_err, "n_dup": n_dup,
                    "n_src": n_src},
            {} if n_src == n_in + n_err + n_dup else
            {"gap": n_src - (n_in + n_err + n_dup)},
            ctx.get("dup_rows", []),
        ))

        # 2. 联系人守恒 C_SPLIT == C_IN + C_DUP + C_ERR
        checks.append(_check(
            "contacts", c_split == c_in + c_dup + c_err,
            c_split, {"c_in": c_in, "c_dup": c_dup, "c_err": c_err,
                      "c_split": c_split},
            {} if c_split == c_in + c_dup + c_err else
            {"gap": c_split - (c_in + c_dup + c_err)},
            [{"company": c.company, "value": c.value, "kind": c.kind,
              "disposition": c.disposition, "reason": c.reason} for c in contacts],
        ))

        # 3. 等级分布逐项一致（源 vs 入库），差异写明等级
        # 源口径：源文件按信用代码去重后的企业行（排除 error / duplicate 并入行）
        # 源侧也排除软删除企业，保证源/入库同一口径
        deleted_names = {c.name for c in ctx["companies"] if c.deleted_at}
        normal_rows = [r for r in source_rows
                       if r.get("row_kind") == "normal"
                       and r.get("name") not in deleted_names]
        src_tier = _dist(r.get("tier_code") for r in normal_rows
                         if r.get("tier_code"))
        in_tier = _dist(c.tier_code for c in companies)
        tier_diff = {}
        for t in sorted(set(src_tier) | set(in_tier)):
            if src_tier.get(t, 0) != in_tier.get(t, 0):
                tier_diff[t] = {"src": src_tier.get(t, 0),
                                "in": in_tier.get(t, 0)}
        checks.append(_check(
            "tier_dist", not tier_diff,
            src_tier, in_tier, tier_diff,
        ))

        # 4. 状态分布逐项一致
        src_status = _dist(r.get("status") for r in normal_rows
                           if r.get("status"))
        in_status = _dist(c.status for c in companies)
        status_diff = {}
        for s in sorted(set(src_status) | set(in_status)):
            if src_status.get(s, 0) != in_status.get(s, 0):
                status_diff[s] = {"src": src_status.get(s, 0),
                                  "in": in_status.get(s, 0)}
        checks.append(_check(
            "status_dist", not status_diff,
            src_status, in_status, status_diff,
        ))

        # 5. 信用代码覆盖率（校验位不判）
        valid = [c for c in companies if bool(USCC_RE.fullmatch(c.uscc or ""))]
        n_ent = len(companies)
        cov = round(len(valid) / n_ent, 2) if n_ent else 0.0
        # 空文件（E_ROSTER_EMPTY）按稿件约定 7 项均 passed=true，不判覆盖率失败
        ok = (cov >= COV_MIN) if n_ent else True
        checks.append(_check(
            "credit_cov", ok,
            COV_MIN, cov,
            {} if ok else {"shortfall": round(COV_MIN - cov, 2),
                           "valid": len(valid), "n_ent": n_ent},
            [{"name": c.name, "uscc_tail6": (c.uscc or "")[-6:]}
             for c in companies if c not in valid],
            severity="info" if ok else "warning",
        ))

        # 6. 主联系人缺失清单（掩码号码不算可用）
        # 任务书口径：没有任何可用手机号或邮箱的企业 -> BOTH。
        # 只有手机号或只有邮箱不算缺失，不进清单。
        missing = []
        for c in companies:
            no_mobile = not any(_usable_mobile(m) for m in c.mobiles)
            no_email = not any(_usable_email(e) for e in c.emails)
            if no_mobile and no_email:
                missing.append({"name": c.name, "reason": "BOTH"})
        checks.append(_check(
            "primary_missing", True, "列出全部无可用手机号或邮箱的企业",
            len(missing), {}, missing,
        ))

        # 7. expected_member_count vs status=active 企业数
        expected = ctx.get("expected_member_count")
        active = sorted(c.name for c in companies if c.status == "active")
        if expected is None:
            checks.append(_check(
                "expected_count", True, None,
                {"active": len(active), "skipped": True}, {},
                [], severity="info",
            ))
        else:
            expected_names = sorted(set(ctx.get("expected_names") or []))
            extra = sorted(set(active) - set(expected_names))
            miss = sorted(set(expected_names) - set(active))
            # 客户名单长度须等于 expected_member_count，否则名单本身不可信
            name_len_bad = len(expected_names) != expected
            ok = (len(extra) == 0 and len(miss) == 0 and not name_len_bad)
            checks.append(_check(
                "expected_count", ok,
                expected, len(active),
                {"extra": extra, "missing": miss,
                 "name_list_len": len(expected_names),
                 "name_len_bad": name_len_bad},
                [{"side": "extra", "name": n} for n in extra] +
                [{"side": "missing", "name": n} for n in miss],
                severity="info" if ok else "warning",
            ))

        return {
            "batch_no": ctx["batch_no"],
            "imported_at": ctx["imported_at"],
            "checks": checks,
            "totals": {
                "n_src": n_src, "n_in": n_in, "n_create": ctx.get("n_create", 0),
                "n_update": ctx.get("n_update", 0),
                "n_unchanged": ctx.get("n_unchanged", 0),
                "n_err": n_err, "n_dup": n_dup,
                "c_split": c_split, "c_in": c_in, "c_dup": c_dup, "c_err": c_err,
                "n_ent": n_ent, "valid_uscc": len(valid), "coverage": cov,
            },
            "check_ids": [c["id"] for c in checks],
        }
