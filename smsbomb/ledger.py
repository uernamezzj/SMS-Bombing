# -*- coding: utf-8 -*-
"""实收对账。

**这是全项目唯一的“真伪判据”。** 返回文案两个方向都会骗人：
- `success` / `发送成功` 可以一条不下发（池化 17 源里 16 个如此）；
- `101190 风控拦截` 可以照样下发（猫眼）。

所以只能拿手机上的短信时间戳，和 `logs/send_log.jsonl` 里的调用时间戳做最近邻匹配。
用法：

    # 短信按「时间 签名」一行一条，或直接截图后手抄
    python -m smsbomb ledger join 1318xxxxxxx --file receipts.txt

输出：每个源「到达 / 发送」的命中率，命中率 0 的直接标 HOLLOW（空转）。
"""
from __future__ import annotations

import json
import re
from collections import Counter, defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
LOG = ROOT / "logs" / "send_log.jsonl"
RECEIPTS = ROOT / "logs" / "receipts.txt"
REALITY = ROOT / "data" / "reality.json"


def _secs(hhmm: str) -> int:
    h, m = hhmm.split(":")[:2]
    return int(h) * 3600 + int(m) * 60


def parse_receipts(text: str) -> list[dict]:
    """接受 `12:55 好未来` / `12:55:03 好未来` 这类行，忽略空行与 # 注释。"""
    out = []
    for line in text.splitlines():
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        m = re.match(r"^(\d{1,2}:\d{2}(?::\d{2})?)\s*[,\t ]+\s*(.+)$", line)
        if not m:
            continue
        t, sig = m.group(1), m.group(2).strip()
        if t.count(":") == 1:
            t += ":30"
        out.append({"t": t, "sec": _secs(t), "sig": sig})
    return out


def load_log(path: Path | None = None) -> list[dict]:
    p = Path(path) if path else LOG
    if not p.exists():
        return []
    rows = []
    for line in p.read_text(encoding="utf-8").splitlines():
        try:
            d = json.loads(line)
        except Exception:
            continue
        d["sec"] = _secs(d["ts"]) + (int(d["epoch"] % 60) if "epoch" in d else 0)
        rows.append(d)
    return rows


def join(receipts: list[dict], log: list[dict], tol: int = 90) -> dict:
    """最近邻匹配；同一源命中记一次到达。"""
    hits = defaultdict(list)
    unmatched = []
    for rc in receipts:
        best, best_d = None, 10 ** 9
        for row in log:
            d = abs(row["sec"] - rc["sec"])
            if d < best_d:
                best, best_d = row, d
        if best is not None and best_d <= tol:
            hits[best["key"]].append({"t": rc["t"], "sig": rc["sig"], "send_ts": best["ts"],
                                      "delta": best_d})
        else:
            unmatched.append(rc)
    sent = Counter(r["key"] for r in log)
    table = {}
    for k, n in sent.items():
        got = len(hits.get(k, []))
        table[k] = {"sent": n, "received": got,
                    "rate": round(got / n, 2) if n else 0,
                    "claim": "HOLLOW" if got == 0 else "REAL"}
    return {"table": table, "hits": dict(hits), "unmatched": unmatched}


def apply(table: dict, path: Path | None = None) -> dict:
    """把对账结果写回 reality.json 的 status / n。"""
    p = Path(path) if path else REALITY
    reality = json.loads(p.read_text(encoding="utf-8")) if p.exists() else {}
    for k, v in table.items():
        e = reality.setdefault(k, {})
        e["n"] = v["received"]
        e["status"] = "REAL" if v["received"] else "HOLLOW"
    p.write_text(json.dumps(reality, ensure_ascii=False, indent=1), encoding="utf-8")
    return reality
