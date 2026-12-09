# -*- coding: utf-8 -*-
"""最小导入桩：读虚构 CSV → 拆分联系人 / 判重 / 分类 → 生成 reconcile 的 ctx。

上游导入器（文件解析与字段映射本体）不在本单范围；这里只提供可复跑的桩，
让 reconcile() 能拿到真实的内存入库结果。生产对接点见 README。
"""
from __future__ import annotations

import csv
import json
import os
from datetime import datetime, timezone, timedelta

from .mappers.roster import (
    Company, Contact, MemberRosterMapper, RosterError,
    _usable_mobile, _usable_email, COV_MIN,
)

CST = timezone(timedelta(hours=8))

REQUIRED_COLUMNS = {
    "line_no", "name", "uscc", "tier_code", "status", "expire_date",
    "manager", "mobile_1", "mobile_2", "email_1", "email_2",
    "row_kind", "action", "deleted_at",
}


def _read_rows(csv_path: str):
    with open(csv_path, encoding="utf-8-sig", newline="") as f:
        reader = csv.DictReader(f)
        if not reader.fieldnames or "tier_code" not in reader.fieldnames:
            raise RosterError("E_ROSTER_NO_TIER", 422,
                              "源文件缺 tier_code 列")
        missing = REQUIRED_COLUMNS - set(reader.fieldnames)
        if missing:
            raise RosterError("E_ROSTER_NO_TIER", 422,
                              "源文件缺列: " + ",".join(sorted(missing)))
        return list(reader)


def build_ctx(csv_path: str, meta_path: str | None = None) -> dict:
    rows = _read_rows(csv_path)
    if not rows:
        raise RosterError("E_ROSTER_EMPTY", 422, "源文件 0 行，拒绝导入")

    meta = {}
    if meta_path and os.path.exists(meta_path):
        meta = json.load(open(meta_path, encoding="utf-8"))

    companies, contacts = [], []
    dup_rows, error_rows = [], []
    n_create = n_update = n_unchanged = 0
    seen_uscc = {}

    for r in rows:
        line_no = int(r["line_no"])
        kind = r["row_kind"]
        if kind == "error":
            error_rows.append({"line_no": line_no, "name": r["name"],
                               "reason": "关键字段缺失或格式非法"})
            continue

        uscc = r["uscc"].strip()
        if uscc and uscc in seen_uscc:
            # 文件内重复并入：不新增企业，重复行记入 N_DUP
            dup_rows.append({"line_no": line_no, "name": r["name"],
                             "into": seen_uscc[uscc]})
            continue

        c = Company(
            name=r["name"], uscc=uscc, tier_code=r["tier_code"],
            status=r["status"], expire_date=r["expire_date"],
            manager=r["manager"], line_no=line_no,
            deleted_at=r.get("deleted_at", ""),
        )
        if uscc:
            seen_uscc[uscc] = r["name"]

        # 联系人拆分：每格一条；格内两号已预先分到 mobile_1/mobile_2 两格
        raw = [
            ("mobile", r["mobile_1"]), ("mobile", r["mobile_2"]),
            ("email", r["email_1"]), ("email", r["email_2"]),
        ]
        local_seen = set()
        for kind_c, value in raw:
            value = value.strip()
            if not value:
                continue
            if kind_c == "mobile":
                c.mobiles.append(value)
                valid = _usable_mobile(value)
                reason = "" if valid else "INVALID_MOBILE"
            else:
                c.emails.append(value)
                valid = _usable_email(value)
                reason = "" if valid else "INVALID_EMAIL"
            if value in local_seen:
                disposition, reason = "dup", "DUP_IN_ROW"
            elif not valid:
                disposition = "err"
            else:
                disposition = "in"
            local_seen.add(value)
            contacts.append(Contact(c.name, value, kind_c, disposition, reason))

        companies.append(c)
        action = r.get("action", "unchanged")
        if action == "create":
            n_create += 1
        elif action == "update":
            n_update += 1
        else:
            n_unchanged += 1

    c_in = sum(1 for x in contacts if x.disposition == "in")
    c_dup = sum(1 for x in contacts if x.disposition == "dup")
    c_err = sum(1 for x in contacts if x.disposition == "err")

    # 主样例预埋：入库企业里 1 家 GOLD 被错导为 SILVER（源仍 GOLD）
    tier_override = meta.get("tier_override") or {}
    for c in companies:
        if c.name in tier_override:
            c.tier_code = tier_override[c.name]

    return {
        "batch_no": meta.get("batch_no", "BATCH-20261130-001"),
        "imported_at": meta.get("imported_at",
                                datetime(2026, 11, 30, 1, 36, tzinfo=CST).isoformat()),
        "source_rows": rows,
        "companies": companies,
        "contacts": contacts,
        "n_src": len(rows),
        "n_in": len(companies),
        "n_create": n_create, "n_update": n_update,
        "n_unchanged": n_unchanged,
        "n_err": len(error_rows), "n_dup": len(dup_rows),
        "c_split": len(contacts), "c_in": c_in,
        "c_dup": c_dup, "c_err": c_err,
        "dup_rows": dup_rows, "error_rows": error_rows,
        "expected_member_count": meta.get("expected_member_count"),
        "expected_names": meta.get("expected_names", []),
        "company_mobiles": {c.name: list(c.mobiles) for c in companies},
        "company_emails": {c.name: list(c.emails) for c in companies},
    }


def reconcile_from_csv(csv_path: str, meta_path: str | None = None) -> dict:
    ctx = build_ctx(csv_path, meta_path)
    return MemberRosterMapper().reconcile(ctx)


def empty_report(batch_no: str = "BATCH-EMPTY") -> dict:
    """空文件（E_ROSTER_EMPTY 422）仍出 7 项，按稿件约定均 passed=True。"""
    ctx = {
        "batch_no": batch_no,
        "imported_at": datetime(2026, 11, 30, 1, 36, tzinfo=CST).isoformat(),
        "source_rows": [], "companies": [], "contacts": [],
        "n_src": 0, "n_in": 0, "n_create": 0, "n_update": 0,
        "n_unchanged": 0, "n_err": 0, "n_dup": 0,
        "c_split": 0, "c_in": 0, "c_dup": 0, "c_err": 0,
        "dup_rows": [], "error_rows": [],
        "expected_member_count": None, "expected_names": [],
    }
    return MemberRosterMapper().reconcile(ctx)
