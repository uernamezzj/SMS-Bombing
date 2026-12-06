# -*- coding: utf-8 -*-
"""发送引擎：模板直发 + handler 插件 + 全量落账。

`send()` 是全项目唯一出口，所有发送都会写进 `logs/send_log.jsonl`，
字段含 epoch / ts / key / phone / verdict / status / body —— 这是后面能用
「短信到达时刻」反查「哪次调用」的唯一依据（返回文案不可信）。
"""
from __future__ import annotations

import json
import time
from pathlib import Path

from . import judge, net, plugins
from .sources import Registry, Source

ROOT = Path(__file__).resolve().parent.parent
DEFAULT_LOG = ROOT / "logs" / "send_log.jsonl"


class Engine:
    def __init__(self, registry: Registry | None = None, log_path: Path | None = None,
                 dry_run: bool = False):
        self.reg = registry or Registry()
        self.log_path = Path(log_path) if log_path else DEFAULT_LOG
        self.dry_run = dry_run
        self.log_path.parent.mkdir(parents=True, exist_ok=True)

    # ------------------------------------------------------------- 发送
    def send(self, key: str, phone: str) -> dict:
        src = self.reg.get(key)
        if src is None:
            return {"verdict": "NO_SUCH_SOURCE", "body": "", "status": 0, "key": key}

        t0 = time.time()
        try:
            res = self._dispatch(src, phone)
        except Exception as e:                      # 任何异常都不能打断批量
            res = {"verdict": "ERROR", "body": repr(e)[:160], "status": 0}

        self._log(key, phone, res, t0)
        res.update({"key": key, "name": src.name, "sig": src.sig,
                    "ts": time.strftime("%H:%M:%S", time.localtime(t0))})
        return res

    def _dispatch(self, src: Source, phone: str) -> dict:
        spec = src.render(phone)
        if self.dry_run:                            # 必须在 handler 之前短路
            if src.handler:                         # 插件路径不渲染，明确告知
                return {"verdict": "DRY_RUN", "status": 0,
                        "body": "handler=%s（插件路径，dry-run 不发起请求）" % src.handler}
            return {"verdict": "DRY_RUN", "status": 0,
                    "body": json.dumps(spec, ensure_ascii=False)[:400]}

        if src.handler:
            fn = plugins.PLUGINS.get(src.handler)
            if fn is None:
                return {"verdict": "NO_HANDLER", "body": "handler %r 未实现" % src.handler,
                        "status": 0}
            return fn(phone, src)

        r = net.request(spec["url"], spec["method"], spec["headers"], spec["payload"])
        v = judge.verdict(r["body"], r["status"], tuple(src.ok_words) or None)
        return {"verdict": v, "body": judge.summarize(r["body"], 300),
                "status": r["status"], "ms": r["ms"]}

    def _log(self, key: str, phone: str, res: dict, t0: float) -> None:
        if self.dry_run:
            return
        row = {"epoch": round(t0, 2), "ts": time.strftime("%H:%M:%S", time.localtime(t0)),
               "key": key, "phone": phone,
               "verdict": res.get("verdict"), "status": res.get("status"),
               "body": judge.summarize(str(res.get("body")), 240)}
        with self.log_path.open("a", encoding="utf-8") as f:
            f.write(json.dumps(row, ensure_ascii=False) + "\n")

    # ------------------------------------------------------------- 批量
    def burst(self, phone: str, keys: list[str], rounds: int = 1, gap: float = 0.0) -> list[dict]:
        rows: list[dict] = []
        for rd in range(rounds):
            for k in keys:
                rows.append(self.send(k, phone))
                if gap:
                    time.sleep(gap)
            if rd + 1 < rounds:
                time.sleep(max(0.0, 1.0 - gap))
        return rows
