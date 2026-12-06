# -*- coding: utf-8 -*-
"""命令行入口。

    python -m smsbomb list
    python -m smsbomb send muchong 13800000000
    python -m smsbomb probe
    python -m smsbomb barrage 13800000000 --minutes 10
    python -m smsbomb ledger join 13800000000 --file receipts.txt
"""
from __future__ import annotations

import argparse
import json
import sys
from collections import Counter
from pathlib import Path

from . import barrage as barrage_mod
from . import ledger, probe as probe_mod
from .engine import Engine
from .sources import Registry


def _bw_flag(s) -> str:
    return {"UNLIMITED": "高频", "LIMITED": "%ds" % s.window,
            "LOCKED": "锁死", "BROWSER_ONLY": "浏览器"}.get(s.bandwidth, s.bandwidth)


def cmd_list(a) -> int:
    reg = Registry()
    if a.json:
        print(json.dumps([s.__dict__ for s in reg.sources.values()],
                         ensure_ascii=False, indent=1))
        return 0
    print("%-12s %-12s %-11s %-10s %-8s %s" % ("KEY", "NAME", "STATUS", "BANDWIDTH", "SIG", "NOTE"))
    print("-" * 108)
    for s in sorted(reg.sources.values(), key=lambda x: (x.status != "REAL", x.key)):
        print("%-12s %-12s %-11s %-10s %-8s %s" % (
            s.key, s.name[:12], s.status, _bw_flag(s), (s.sig or "-")[:8], s.note[:40]))
    c = Counter(s.status for s in reg.sources.values())
    print("\n%d 个源 | %s" % (len(reg.sources), dict(c)))
    real = [s.key for s in reg.sources.values() if s.status == "REAL"]
    print("实收确认：%d -> %s" % (len(real), ", ".join(real)))
    return 0


def cmd_send(a) -> int:
    eng = Engine(dry_run=a.dry_run)
    r = eng.send(a.key, a.phone)
    print(json.dumps(r, ensure_ascii=False, indent=1)[:1200])
    if a.dry_run:
        print("\n[DRY-RUN] 只渲染请求，没有发出。")
    return 0


def cmd_burst(a) -> int:
    eng = Engine()
    keys = a.keys.split(",") if a.keys else eng.reg.sendable_keys()
    rows = eng.burst(a.phone, keys, rounds=a.rounds, gap=a.gap)
    for r in rows:
        print("%-3s %-11s %-13s %s" % (r.get("ts", ""), r.get("key", ""), r.get("verdict", ""),
                                      (r.get("body") or "")[:70]))
    print("\n", dict(Counter(r.get("verdict") for r in rows)))
    return 0


def cmd_barrage(a) -> int:
    eng = Engine(dry_run=a.dry_run)
    keys = a.keys.split(",") if a.keys else None
    barrage_mod.run(eng, a.phone, minutes=a.minutes, unlimited_gap=a.unlimited_gap,
                    keys=keys, with_browser=a.with_browser,
                    only_unlimited=a.only_unlimited, cap_override=a.cap)
    return 0


def cmd_probe(a) -> int:
    eng = Engine()
    keys = a.keys.split(",") if a.keys else None
    rows = probe_mod.probe(eng, keys=keys, phone=a.phone, workers=a.workers)
    for r in rows:
        print("%-11s %-13s %-4s %s" % (r["key"], r["verdict"], r["status"], (r["body"] or "")[:80]))
    print("\n形态分布：", probe_mod.summarize(rows))
    alive = probe_mod.alive(rows)
    print("参数名正确、通道活着：%d -> %s" % (len(alive), ", ".join(r["key"] for r in alive) or "-"))
    out = Path("logs/probe_result.json")
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(rows, ensure_ascii=False, indent=1), encoding="utf-8")
    print("->", out)
    return 0


def cmd_ledger(a) -> int:
    if a.action == "stats":
        log = ledger.load_log()
        print("日志条数 %d" % len(log))
        print(dict(Counter(r["key"] for r in log).most_common()))
        print(dict(Counter(r["verdict"] for r in log).most_common()))
        return 0
    text = Path(a.file).read_text(encoding="utf-8") if a.file else \
        (ledger.RECEIPTS.read_text(encoding="utf-8") if ledger.RECEIPTS.exists() else "")
    if not text.strip():
        print("没有回执。把「时间 签名」一行一条写进 logs/receipts.txt，或用 --file 指定。")
        return 2
    rc = ledger.parse_receipts(text)
    res = ledger.join(rc, ledger.load_log(), tol=a.tol)
    print("%-12s %5s %5s %6s %s" % ("KEY", "SENT", "RECV", "RATE", "判定"))
    print("-" * 44)
    for k, v in sorted(res["table"].items(), key=lambda x: -x[1]["received"]):
        print("%-12s %5d %5d %6.2f %s" % (k, v["sent"], v["received"], v["rate"], v["claim"]))
    if res["unmatched"]:
        print("\n未匹配上的回执（可能来自未落账的通道）：")
        for u in res["unmatched"]:
            print("  %s  %s" % (u["t"], u["sig"]))
    if a.apply:
        ledger.apply(res["table"])
        print("\n已写回 data/reality.json")
    return 0


def cmd_browser(a) -> int:
    from . import browser as browser_mod
    src = Registry().get(a.key)
    if not src or not src.login_url and not a.url:
        print("需要 --url，或该源在 sources.json 里有 login_url")
        return 2
    r = browser_mod.send(a.phone, a.url or src.login_url, port=a.port, wait=a.wait)
    print(json.dumps(r, ensure_ascii=False, indent=1))
    return 0


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="smsbomb", description="短信通道实收审计工具")
    sub = p.add_subparsers(dest="cmd", required=True)

    s = sub.add_parser("list", help="列出全部源与实收状态")
    s.add_argument("--json", action="store_true")
    s.set_defaults(fn=cmd_list)

    s = sub.add_parser("send", help="单源发一条")
    s.add_argument("key")
    s.add_argument("phone")
    s.add_argument("--dry-run", action="store_true", help="只渲染请求，不发")
    s.set_defaults(fn=cmd_send)

    s = sub.add_parser("burst", help="多源轮转")
    s.add_argument("phone")
    s.add_argument("--rounds", type=int, default=1)
    s.add_argument("--gap", type=float, default=0.0)
    s.add_argument("--keys", default="")
    s.set_defaults(fn=cmd_burst)

    s = sub.add_parser("barrage", help="双策略编排（高频源连打 / 有限源最多 2 次）")
    s.add_argument("phone")
    s.add_argument("--minutes", type=float, default=10)
    s.add_argument("--unlimited-gap", type=float, default=3.0)
    s.add_argument("--cap", type=int, default=None)
    s.add_argument("--keys", default="")
    s.add_argument("--with-browser", action="store_true")
    s.add_argument("--only-unlimited", action="store_true")
    s.add_argument("--dry-run", action="store_true")
    s.set_defaults(fn=cmd_barrage)

    s = sub.add_parser("probe", help="非法号零成本探活")
    s.add_argument("--keys", default="")
    s.add_argument("--phone", default=probe_mod.BAD_PHONE)
    s.add_argument("--workers", type=int, default=12)
    s.set_defaults(fn=cmd_probe)

    s = sub.add_parser("ledger", help="实收对账")
    s.add_argument("action", choices=["stats", "join"])
    s.add_argument("phone", nargs="?")
    s.add_argument("--file", default="")
    s.add_argument("--tol", type=int, default=90, help="时间窗秒数")
    s.add_argument("--apply", action="store_true", help="写回 reality.json")
    s.set_defaults(fn=cmd_ledger)

    s = sub.add_parser("browser", help="浏览器兜底（需先开 --remote-debugging-port）")
    s.add_argument("phone")
    s.add_argument("key")
    s.add_argument("--url", default="")
    s.add_argument("--port", type=int, default=9222)
    s.add_argument("--wait", type=float, default=3.0)
    s.set_defaults(fn=cmd_browser)
    return p


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    return args.fn(args)


if __name__ == "__main__":
    sys.exit(main())
