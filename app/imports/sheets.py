# -*- coding: utf-8 -*-
"""会员名册导入确认单 xlsx 生成。"""
from __future__ import annotations

import os
from openpyxl import Workbook
from openpyxl.styles import Font, Alignment, PatternFill, Border, Side

COLS = ["企业名称", "信用代码后6位", "会员等级", "状态", "到期日",
        "主联系人是否齐全", "客户经理", "确认"]
MAX_ROWS = 5000


def _usable_mobile(v):
    import re
    return bool(v) and "*" not in v and bool(re.fullmatch(r"1\d{10}", v))


def _usable_email(v):
    return bool(v) and "@" in v and "." in v.split("@")[-1]


def write_confirm_sheet(rpt: dict, companies: list, company_mobiles: dict,
                        company_emails: dict, path: str) -> dict:
    """生成确认单；返回 {sheets, data_rows, path}。超 5000 行拆页。"""
    wb = Workbook()
    base = wb.active
    base.title = "确认单"
    sheets = []
    n = 0
    ws = base
    row = 4
    header_fill = PatternFill("solid", fgColor="D9E1F2")
    thin = Side(style="thin", color="B0B0B0")
    border = Border(left=thin, right=thin, top=thin, bottom=thin)
    _head(ws, rpt, header_fill, border)
    sheets.append(ws.title)

    # 软删除企业不入确认单，与 reconcile 的 N_IN 口径一致
    active_companies = [c for c in companies if not c.deleted_at]
    for c in active_companies:
        if row > MAX_ROWS + 3:
            # 首页名为「确认单」，后续为「确认单_1」「确认单_2」…
            ws = wb.create_sheet("确认单_%d" % len(sheets))
            _head(ws, rpt, header_fill, border)
            sheets.append(ws.title)
            row = 4
        mobiles = company_mobiles.get(c.name, [])
        emails = company_emails.get(c.name, [])
        complete = "是" if (any(_usable_mobile(m) for m in mobiles) and
                            any(_usable_email(e) for e in emails)) else "否"
        from .mappers.roster import USCC_RE
        # 只写合法 18 位信用代码的后 6 位；无效/缺失代码留空，不伪造尾号
        tail6 = (c.uscc or "")[-6:] if USCC_RE.fullmatch(c.uscc or "") else None
        ws.cell(row=row, column=1, value=c.name)
        ws.cell(row=row, column=2, value=tail6)
        ws.cell(row=row, column=3, value=c.tier_code)
        ws.cell(row=row, column=4, value=c.status)
        ws.cell(row=row, column=5, value=c.expire_date)
        ws.cell(row=row, column=6, value=complete)
        ws.cell(row=row, column=7, value=c.manager)
        ws.cell(row=row, column=8, value=None)  # 确认列留空
        for col in range(1, 9):
            ws.cell(row=row, column=col).border = border
        row += 1
        n += 1

    os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
    try:
        wb.save(path)
    except Exception as exc:                      # E_ROSTER_XLSX -> 500 回退 CSV
        from .mappers.roster import RosterError
        csv_path = os.path.splitext(path)[0] + ".csv"
        import csv as _csv
        with open(csv_path, "w", encoding="utf-8-sig", newline="") as f:
            w = _csv.writer(f)
            w.writerow(COLS)
            for c in companies:
                from .mappers.roster import USCC_RE
                tail6 = (c.uscc or "")[-6:] if USCC_RE.fullmatch(c.uscc or "") else ""
                mobiles = company_mobiles.get(c.name, [])
                emails = company_emails.get(c.name, [])
                complete = "是" if (any(_usable_mobile(m) for m in mobiles) and
                                    any(_usable_email(e) for e in emails)) else "否"
                w.writerow([c.name, tail6, c.tier_code, c.status,
                            c.expire_date, complete, c.manager, ""])
        raise RosterError("E_ROSTER_XLSX", 500,
                          "xlsx 写失败已回退 CSV: %s (%s)" % (csv_path, exc))
    return {"sheets": sheets, "data_rows": n, "path": path}


def _head(ws, rpt, fill, border):
    ws["A1"] = "批次号：%s" % rpt["batch_no"]
    ws["A2"] = "导入时间：%s" % rpt["imported_at"]
    for i, title in enumerate(COLS, 1):
        cell = ws.cell(row=3, column=i, value=title)
        cell.font = Font(bold=True)
        cell.fill = fill
        cell.alignment = Alignment(horizontal="center")
        cell.border = border
