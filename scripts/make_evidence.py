# -*- coding: utf-8 -*-
"""生成证据：样例确认单 PNG + pytest 输出 + 7 行报告输出。

PNG 用 PIL 直接绘制表格（无 LibreOffice 环境）；数据来自 xlsx 实际单元格，
与 write_confirm_sheet 输出一致，非伪造截图。
"""
import os
import subprocess
import sys
from openpyxl import load_workbook
from PIL import Image, ImageDraw, ImageFont

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
EVIDENCE = os.path.join(ROOT, "evidence")

FONT_CJK = r"C:\Windows\Fonts\msyh.ttc"
FONT_MONO = r"C:\Windows\Fonts\consola.ttf"


def render_sheet(xlsx_path, png_path, title="会员名册导入确认单（样例）"):
    wb = load_workbook(xlsx_path)
    ws = wb["确认单"]
    rows = list(ws.iter_rows(min_row=1, max_row=min(ws.max_row, 18),
                             max_col=8, values_only=True))
    f14 = ImageFont.truetype(FONT_CJK, 14)
    f16 = ImageFont.truetype(FONT_CJK, 16)
    fmono = ImageFont.truetype(FONT_MONO, 13)
    col_w = [190, 110, 85, 80, 100, 130, 120, 70]
    pad, lh = 12, 26
    W = sum(col_w) + pad * 2
    H = lh * (len(rows) + 3) + pad
    img = Image.new("RGB", (W, H), (250, 250, 252))
    d = ImageDraw.Draw(img)
    d.text((pad, 8), title, font=f16, fill=(30, 40, 60))
    y0 = lh + 6
    for ri, row in enumerate(rows):
        y = y0 + ri * lh
        is_head = (ri == 2)
        for ci, val in enumerate(row):
            x = pad + sum(col_w[:ci])
            d.rectangle([x, y, x + col_w[ci], y + lh - 2],
                        outline=(190, 195, 205), width=1)
            if is_head:
                d.rectangle([x, y, x + col_w[ci], y + lh - 2],
                            fill=(220, 229, 242))
            txt = "" if val is None else str(val)
            font = fmono if ci == 1 and not is_head else f14
            d.text((x + 5, y + 4), txt, font=font,
                   fill=(20, 25, 35) if is_head else (45, 50, 60))
    img.save(png_path)
    return png_path


def main():
    os.makedirs(EVIDENCE, exist_ok=True)
    from app.imports.loader import build_ctx
    from app.imports.mappers.roster import MemberRosterMapper
    from app.imports.sheets import write_confirm_sheet

    ctx = build_ctx(os.path.join(ROOT, "fixtures", "roster_batch.csv"),
                    os.path.join(ROOT, "fixtures", "roster_batch.meta.json"))
    rpt = MemberRosterMapper().reconcile(ctx)
    xlsx = os.path.join(EVIDENCE, "roster_confirm_sheet.xlsx")
    info = write_confirm_sheet(rpt, ctx["companies"], ctx["company_mobiles"],
                               ctx["company_emails"], xlsx)
    render_sheet(xlsx, os.path.join(EVIDENCE, "roster_confirm_sheet.png"))

    py = sys.executable
    for script, out in (("scripts/print_report.py", "report.txt"),):
        r = subprocess.run([py, os.path.join(ROOT, script)],
                           capture_output=True, text=True, encoding="utf-8")
        open(os.path.join(EVIDENCE, out), "w", encoding="utf-8").write(
            r.stdout + r.stderr)
    r = subprocess.run([py, "-m", "pytest", "tests/imports", "-q"],
                       cwd=ROOT, capture_output=True, text=True, encoding="utf-8")
    open(os.path.join(EVIDENCE, "pytest.txt"), "w", encoding="utf-8").write(
        r.stdout + r.stderr)
    print("data_rows=%d sheets=%s" % (info["data_rows"], info["sheets"]))
    print(r.stdout[-200:])


if __name__ == "__main__":
    main()
