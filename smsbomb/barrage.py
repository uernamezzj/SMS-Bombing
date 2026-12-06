# -*- coding: utf-8 -*-
"""双策略编排器。

用户定的规则，也是实测出来的唯一可行打法：

- **UNLIMITED 源**（没有 60s 同号冷却）：按 `--unlimited-gap` 秒连打，
  直到撞上总量配额（例如小木虫 `code:98 短信发送数量超限制`，约 23 条/时段）。
- **LIMITED 源**：最多打 `cap` 次（默认 2），两次之间等 `window` 秒；
  只要命中一次频控词，**立刻封闭该源**，不再重试——继续试只会把号码越打越脏。

所有源都封闭后提前退出。每次发送都经 `Engine`，因此全部落账到 `send_log.jsonl`。
"""
from __future__ import annotations

import json
import re
import time
from collections import Counter
from pathlib import Path

from . import judge
from .engine import Engine

ROOT = Path(__file__).resolve().parent.parent


def run(engine: Engine, phone: str, minutes: float = 10.0,
        unlimited_gap: float = 3.0, keys: list[str] | None = None,
        with_browser: bool = False, only_unlimited: bool = False,
        cap_override: int | None = None, verbose: bool = True) -> dict:
    reg = engine.reg
    pool = []
    for k, s in reg.sources.items():
        if keys and k not in keys:
            continue
        if s.bandwidth == "BROWSER_ONLY" and not with_browser:
            continue
        if not with_browser and k in ("gaotu", "juhe", "maoyan", "weimob"):
            continue
        if s.status == "LOCKED":
            continue
        if only_unlimited and s.bandwidth != "UNLIMITED":
            continue
        pool.append(s)

    st = {}
    for s in pool:
        st[s.key] = {
            "mode": "U" if s.bandwidth == "UNLIMITED" else "L",
            "sent": 0, "ok": 0, "closed": False, "why": "",
            "window": 0 if s.bandwidth == "UNLIMITED" else max(20, s.window),
            "cap": (cap_override or s.cap) if s.bandwidth != "UNLIMITED" else (s.cap or 23),
            "next": time.time(),
            "gap": unlimited_gap if s.bandwidth == "UNLIMITED" else 0,
        }

    if verbose:
        u = [s.key for s in pool if s.bandwidth == "UNLIMITED"]
        l = ["%s/%ss" % (s.key, s.window) for s in pool if s.bandwidth != "UNLIMITED"]
        print("UNLIMITED(高频 %ss): %s" % (unlimited_gap, ",".join(u) or "-"))
        print("LIMITED(最多%s次): %s" % (cap_override or 2, ", ".join(l) or "-"))
        print("=" * 72)

    rows: list[dict] = []
    t_end = time.time() + minutes * 60
    n = 0
    while time.time() < t_end:
        ready = [k for k, s in st.items() if not s["closed"] and s["next"] <= time.time()]
        if not ready:
            if all(s["closed"] for s in st.values()):
                if verbose:
                    print("\n全部源已封闭，提前退出")
                break
            nxt = min(s["next"] for s in st.values() if not s["closed"])
            time.sleep(min(2.0, max(0.05, nxt - time.time())))
            continue

        for k in ready:
            s = st[k]
            n += 1
            r = engine.send(k, phone)
            v = r.get("verdict", "?")
            body = r.get("body", "") or ""
            hit = judge.is_rate(body) or v == "RATE_LIMITED"
            if hit and v == "SENT":
                v = "RATE_LIMITED"
            s["sent"] += 1
            tagn = "U" if s["mode"] == "U" else "L%d" % s["sent"]
            if verbose:
                tail = ""
                if hit:
                    tail = "  << CLOSED: 撞频控"
                elif s["mode"] == "L" and s["sent"] >= s["cap"]:
                    tail = "  << CLOSED: 已发满%d次" % s["cap"]
                elif s["mode"] == "U" and s["sent"] >= s["cap"]:
                    tail = "  << CLOSED: 达配额%d" % s["cap"]
                print("[%s] #%03d %-11s %-3s %-13s %s%s" % (
                    r.get("ts", time.strftime("%H:%M:%S")), n, k, tagn, v,
                    judge.summarize(body, 90), tail))
            rows.append({"n": n, **r})

            if hit:
                s["closed"], s["why"] = True, "撞限制:" + judge.summarize(body, 50)
                continue
            if v == "SENT":
                s["ok"] += 1
            if s["sent"] >= s["cap"]:
                s["closed"] = True
                s["why"] = "发满%d次" % s["cap"]
                continue
            s["next"] = time.time() if engine.dry_run else time.time() + s["window"]

        if all(x["closed"] for x in st.values()):
            if verbose:
                print("\n全部源已封闭，提前退出")
            break

    summary = {
        "phone": phone,
        "requests": len(rows),
        "by_key": {k: {"sent": s["sent"], "ok": s["ok"], "closed": s["closed"], "why": s["why"]}
                   for k, s in st.items()},
        "verdicts": dict(Counter(r.get("verdict") for r in rows).most_common()),
        "rows": rows,
    }
    out = ROOT / "logs" / ("barrage_%s.json" % time.strftime("%H%M%S"))
    if not engine.dry_run:
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(json.dumps(summary, ensure_ascii=False, indent=1), encoding="utf-8")
    if verbose:
        print("\n总请求 %d 条 / %.1f 分钟" % (len(rows), minutes))
        for k, s in summary["by_key"].items():
            print("  %-11s %s 发 %d 成 %d %s" % (
                k, "U" if st[k]["mode"] == "U" else "L", s["sent"], s["ok"],
                ("CLOSED:" + s["why"]) if s["closed"] else "open"))
        print("->", "(dry-run，未落盘)" if engine.dry_run else out)
    summary["out"] = str(out)
    return summary
