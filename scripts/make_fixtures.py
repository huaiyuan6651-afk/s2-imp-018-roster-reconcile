# -*- coding: utf-8 -*-
"""生成虚构夹具：40 源行 / 34 入库 / 2 error / 4 dup；62 联系人 = 55+4+3。

所有企业名称为虚构，不含真实企业与个人信息。数字口径与投标稿一致。
"""
import csv
import json
import os

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
FIX = os.path.join(ROOT, "fixtures")

CHARS = "0123456789ABCDEFGHJKLMNPQRTUWXY"  # 31 字符标准集（校验位不判）
assert len(CHARS) == 31


def uscc(i):
    # i 从 1 起；乘数 7 与 31 互质，保证 1..34 互不碰撞
    s = "".join(CHARS[(i * 7 + k * 3) % 31] for k in range(18))
    return s


def name(i):
    return "虚构会员企业%03d" % i


def build(companies, dups, errors, path, meta):
    fields = ["line_no", "name", "uscc", "tier_code", "status", "expire_date",
              "manager", "mobile_1", "mobile_2", "email_1", "email_2",
              "row_kind", "action", "deleted_at"]
    rows = []
    ln = 1
    for c in companies:
        rows.append({
            "line_no": ln, "name": c["name"], "uscc": c["uscc"],
            "tier_code": c["tier_code"], "status": c["status"],
            "expire_date": c["expire_date"], "manager": c["manager"],
            "mobile_1": c.get("mobile_1", ""), "mobile_2": c.get("mobile_2", ""),
            "email_1": c.get("email_1", ""), "email_2": c.get("email_2", ""),
            "row_kind": "normal", "action": c.get("action", "create"),
            "deleted_at": c.get("deleted_at", ""),
        })
        ln += 1
    for d in dups:
        rows.append({
            "line_no": ln, "name": d["name"], "uscc": d["uscc"],
            "tier_code": "BRONZE", "status": "active", "expire_date": "2027-06-30",
            "manager": "虚构客户经理", "mobile_1": "", "mobile_2": "",
            "email_1": "", "email_2": "", "row_kind": "duplicate", "action": "create",
            "deleted_at": "",
        })
        ln += 1
    for e in errors:
        rows.append({
            "line_no": ln, "name": e["name"], "uscc": "",
            "tier_code": "", "status": "", "expire_date": "", "manager": "",
            "mobile_1": "", "mobile_2": "", "email_1": "", "email_2": "",
            "row_kind": "error", "action": "create", "deleted_at": "",
        })
        ln += 1
    with open(path, "w", encoding="utf-8-sig", newline="") as f:
        w = csv.DictWriter(f, fieldnames=fields)
        w.writeheader()
        w.writerows(rows)
    with open(path.replace(".csv", ".meta.json"), "w", encoding="utf-8") as f:
        json.dump(meta, f, ensure_ascii=False, indent=2)
    return len(rows)


def main():
    os.makedirs(FIX, exist_ok=True)
    companies = []
    # 34 家唯一企业：28 有效信用代码，6 无效（空串或短码）
    for i in range(1, 35):
        code = uscc(i) if i <= 28 else ("" if i % 2 else "SHORT%d" % i)
        status = "active" if i <= 11 else ("expired" if i <= 24 else "frozen")
        tier = ["GOLD", "SILVER", "BRONZE"][i % 3]
        c = {
            "name": name(i), "uscc": code, "tier_code": tier, "status": status,
            "expire_date": "2027-12-31", "manager": "虚构客户经理%02d" % (i % 9 + 1),
            "action": "create" if i <= 20 else ("update" if i <= 30 else "unchanged"),
        }
        companies.append(c)

    # 联系人 62 条：24 家×2 有效 = 48 in；4 家×(1 in+1 dup)=4 in+4 dup；
    # 3 家×(1 in+1 err)=3 in+3 err；3 家空号（主联系人缺失）
    for i, c in enumerate(companies):
        idx = i + 1
        if idx >= 32:            # 31、32、33、34 家 -> 只让 32/33/34 空号，31 保留
            pass
        if idx >= 32:
            continue
        if idx <= 24:
            c["mobile_1"] = "138%08d" % (10000000 + idx)
            c["email_1"] = "虚构联系人%d@example.test" % idx
        elif idx <= 28:          # 25-28：email_2 与 email_1 重复 -> 1 in + 1 dup（有邮箱，不算缺失）
            c["mobile_1"] = ""
            c["email_1"] = "虚构联系人%d@example.test" % idx
            c["email_2"] = "虚构联系人%d@example.test" % idx
        elif idx <= 31:          # 29-31：1 in + 1 err
            c["mobile_1"] = "138%08d" % (10000000 + idx)
            c["email_1"] = "非法邮箱-%d" % idx
        # idx 32/33/34 留空 -> 主联系人缺失 3 家

    # 让 34 家都无号会多算；确保恰好 3 家空号（32,33,34）
    # 上面 idx>=32 continue，正好 32/33/34 空号。

    dups = [{"name": name(i), "uscc": uscc(i)} for i in (1, 2, 3, 4)]
    errors = [{"name": "错误行%03d" % i} for i in (1, 2)]

    active_names = [name(i) for i in range(1, 12)]  # 11 家 active
    # expected=10：9 家在 active + 1 家不在 active；active=11 -> extra=2, missing=1
    expected_names = [name(i) for i in range(2, 11)] + [name(30)]  # 2..10 在active(9家) + 30(non-active)
    meta = {
        "batch_no": "BATCH-20261130-001",
        "imported_at": "2026-11-30T01:36:00+08:00",
        "expected_member_count": 10,
        "expected_names": expected_names,
    }
    n1 = build(companies, dups, errors,
               os.path.join(FIX, "roster_batch.csv"), meta)

    # 等级专属夹具：源 GOLD 入库 SILVER，其余 6 项 passed=True
    # cov 保持 28/34=0.82；expected 留空；无主联系人缺失（补齐 32/33/34）
    tier_companies = [dict(c) for c in companies]
    # 29-31 移除 1 条 err 邮箱（-3）；32-34 各补 1 个有效手机（+3），
    # 总数保持 62。29-31 仍有手机，32-34 也有手机，
    # 按「无可用手机且无可用邮箱才算缺失」口径，全部不缺失。
    for j, idx in enumerate((32, 33, 34)):
        src = tier_companies[28 + j]          # 原 29/30/31 家
        src["email_1"] = ""                   # -1 条 err
        c = tier_companies[idx - 1]
        c["mobile_1"] = "138%08d" % (10000000 + idx)   # +1 条 in
    meta_tier = {
        "batch_no": "BATCH-TIER-ONLY",
        "imported_at": "2026-11-30T01:36:00+08:00",
        "expected_member_count": None,
        "expected_names": [],
        "tier_override": {name(1): "SILVER"},  # 源 GOLD? 由下改成 GOLD 后再 override
    }
    # 让 name(1) 源为 GOLD
    tier_companies[0]["tier_code"] = "GOLD"
    n2 = build(tier_companies, dups, errors,
               os.path.join(FIX, "roster_tier_only.csv"), meta_tier)

    # 覆盖率专属夹具：26/34 = 0.76 -> warning
    low_companies = [dict(c) for c in companies]
    for i in (27, 28):
        low_companies[i - 1]["uscc"] = ""
    meta_low = {
        "batch_no": "BATCH-LOW-COV",
        "imported_at": "2026-11-30T01:36:00+08:00",
        "expected_member_count": None, "expected_names": [],
    }
    n3 = build(low_companies, dups, errors,
               os.path.join(FIX, "roster_low_cov.csv"), meta_low)

    # 空文件
    open(os.path.join(FIX, "roster_empty.csv"), "w", encoding="utf-8-sig").write(
        "line_no,name,uscc,tier_code,status,expire_date,manager,mobile_1,"
        "mobile_2,email_1,email_2,row_kind,action,deleted_at\n")
    print("generated rows:", n1, n2, n3)


if __name__ == "__main__":
    main()
