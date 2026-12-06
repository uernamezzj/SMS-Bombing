# -*- coding: utf-8 -*-
"""源定义装载。

`data/sources.json` 是唯一事实来源：每条源是一段**可渲染的请求模板**，
不含任何函数。这样做的好处是加源不用改代码，只用改 JSON。

模板占位符：
    {phone}   纯 11 位手机号
    {cc}      `+86-<phone>`
    {intl}    `86<phone>`
    {rand}    6 位随机小数（防缓存）
    {ts}      毫秒时间戳
    {uuid}    随机 uuid4

字段说明见 `docs/SOURCES.md`。
"""
from __future__ import annotations

import json
import random
import time
import uuid
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "data"


def _render(value: Any, phone: str) -> Any:
    """递归渲染占位符。"""
    if isinstance(value, str):
        return (
            value.replace("{phone}", phone)
            .replace("{cc}", "+86-" + phone)
            .replace("{intl}", "86" + phone)
            .replace("{rand}", "%.6f" % random.random())
            .replace("{ts}", str(int(time.time() * 1000)))
            .replace("{uuid}", uuid.uuid4().hex)
        )
    if isinstance(value, dict):
        return {k: _render(v, phone) for k, v in value.items()}
    if isinstance(value, list):
        return [_render(v, phone) for v in value]
    return value


@dataclass
class Source:
    key: str
    name: str
    method: str = "POST"
    url: str = ""
    headers: dict = field(default_factory=dict)
    payload: Any = None
    ok_words: list = field(default_factory=list)
    handler: str | None = None
    bandwidth: str = "LIMITED"      # UNLIMITED / LIMITED / LOCKED / BROWSER_ONLY
    window: int = 60                # 同号冷却秒数（LIMITED 用）
    cap: int = 2                    # LIMITED 最多打几次
    status: str = "UNTESTED"        # REAL / HOLLOW / QUOTA_OUT / RATE_HARD / DEAD...
    sig: str = ""                   # 短信签名（实收确认）
    note: str = ""
    login_url: str = ""             # BROWSER_ONLY 源的登录页

    def render(self, phone: str) -> dict:
        return {
            "url": _render(self.url, phone),
            "method": self.method.upper(),
            "headers": _render(self.headers, phone),
            "payload": _render(self.payload, phone),
        }

    @property
    def sendable(self) -> bool:
        return self.bandwidth != "BROWSER_ONLY" and self.status != "LOCKED"


class Registry:
    def __init__(self, path: Path | None = None):
        self.path = path or (DATA / "sources.json")
        self.sources: dict[str, Source] = {}
        self.reality: dict = {}
        self._load()

    def _load(self) -> None:
        raw = json.loads(self.path.read_text(encoding="utf-8"))
        for item in raw:
            s = Source(**{k: v for k, v in item.items() if k in Source.__dataclass_fields__})
            self.sources[s.key] = s
        rp = DATA / "reality.json"
        if rp.exists():
            self.reality = json.loads(rp.read_text(encoding="utf-8"))

    def get(self, key: str) -> Source | None:
        return self.sources.get(key)

    def by_bandwidth(self, bw: str) -> list[Source]:
        return [s for s in self.sources.values() if s.bandwidth == bw]

    def sendable_keys(self) -> list[str]:
        return [k for k, s in self.sources.items() if s.sendable]
