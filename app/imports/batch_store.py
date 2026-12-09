# -*- coding: utf-8 -*-
"""批次幂等存储：同 batch_no 重复提交 -> 200 覆盖式幂等，checks 一致。"""
from __future__ import annotations

import threading
from .mappers.roster import RosterError

_LOCK = threading.Lock()
_STORE = {}          # batch_no -> report
_RECEIVED = {}       # batch_no -> 提交次数


def submit(batch_no: str, rpt: dict) -> dict:
    """覆盖式幂等：同批次重复提交返回已存报告（200），checks 不变。"""
    with _LOCK:
        _RECEIVED[batch_no] = _RECEIVED.get(batch_no, 0) + 1
        if batch_no in _STORE:
            return {"status": 200, "idempotent": True,
                    "report": _STORE[batch_no]}
        _STORE[batch_no] = rpt
        return {"status": 200, "idempotent": False, "report": rpt}


def reject_duplicate(batch_no: str) -> None:
    """严格模式：同 batch_no 二次提交报 409（供调用方选择）。"""
    with _LOCK:
        if batch_no in _STORE:
            raise RosterError("E_ROSTER_DUP_BATCH", 409,
                              "batch_no 已存在: %s" % batch_no)


def submissions(batch_no: str) -> int:
    return _RECEIVED.get(batch_no, 0)


def reset() -> None:
    with _LOCK:
        _STORE.clear()
        _RECEIVED.clear()
