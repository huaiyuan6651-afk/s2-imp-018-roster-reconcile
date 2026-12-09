# -*- coding: utf-8 -*-
"""打印 7 行 id=... passed=...（验收1 的可复跑条件）。"""
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from app.imports.loader import reconcile_from_csv  # noqa: E402

FIX = os.path.join(ROOT, "fixtures")


def main():
    rpt = reconcile_from_csv(
        os.path.join(FIX, "roster_batch.csv"),
        os.path.join(FIX, "roster_batch.meta.json"),
    )
    for c in rpt["checks"]:
        print("%s passed=%s severity=%s" % (c["id"], str(c["passed"]).lower(),
                                            c["severity"]))
    t = rpt["totals"]
    print("---- totals ----")
    print("N_SRC=%d N_IN=%d N_ERR=%d N_DUP=%d -> %d==%d+%d+%d" % (
        t["n_src"], t["n_in"], t["n_err"], t["n_dup"], t["n_src"],
        t["n_in"], t["n_err"], t["n_dup"]))
    print("C_SPLIT=%d C_IN=%d C_DUP=%d C_ERR=%d -> %d==%d+%d+%d" % (
        t["c_split"], t["c_in"], t["c_dup"], t["c_err"], t["c_split"],
        t["c_in"], t["c_dup"], t["c_err"]))
    print("COV=%d/%d=%.2f" % (t["valid_uscc"], t["n_ent"], t["coverage"]))


if __name__ == "__main__":
    main()
