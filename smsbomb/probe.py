# -*- coding: utf-8 -*-
"""零成本探活：用**非法号码**打一遍，不产生任何真实短信。

为什么用 `12345` 而不是空号 `13800000000`：
- 空号对异步提交的站点毫无意义（先返回成功，后台才校验）；
- `12345` 会撞上“手机号格式不正确 / 不合法 / 不能为空”这类**参数校验**，
  正好用来判断三件事：
    * 回“格式不正确” → **参数名写对、通道活着**（最理想，可以打真号）
    * 回“不能为空”   → **参数名写错了**（换个字段名再试）
    * 回固定“成功”   → **空转**（不校验号码，永远回成功，不能计入活源）
"""
from __future__ import annotations

from collections import Counter
from concurrent.futures import ThreadPoolExecutor

from .engine import Engine

BAD_PHONE = "12345"


def probe(engine: Engine, keys: list[str] | None = None, phone: str = BAD_PHONE,
          workers: int = 12) -> list[dict]:
    reg = engine.reg
    keys = keys or [k for k, s in reg.sources.items() if s.sendable]
    def one(k: str) -> dict:
        r = engine.send(k, phone)
        return {"key": k, "name": r.get("name", ""), "verdict": r.get("verdict"),
                "status": r.get("status"), "body": r.get("body", "")}
    with ThreadPoolExecutor(max_workers=workers) as ex:
        return list(ex.map(one, keys))


def summarize(rows: list[dict]) -> dict:
    return dict(Counter(r["verdict"] for r in rows).most_common())


def alive(rows: list[dict]) -> list[dict]:
    """判活口径：只有“明确告诉我号码不合法”的才算活；固定成功文案不算。"""
    out = []
    for r in rows:
        b = r["body"] or ""
        if any(w in b for w in ("格式", "不合法", "不正确", "非法", "号码错误", "手机号错误")):
            out.append(r)
    return out
