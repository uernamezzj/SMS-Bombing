# -*- coding: utf-8 -*-
"""统一 HTTP 层。

设计要点：
- **强制直连**（`ProxyHandler({})`）：本机若开着 sing-box / Clash 的 fake-ip，
  系统代理会让请求打到 198.18.x.x 黑洞，这里一律绕过系统代理。
- 容忍自签证书（部分政企/教育站点）。
- 统一返回 dict：`{ok, status, ms, body, url}`，上层只认 body + status。
"""
from __future__ import annotations

import json
import ssl
import time
import urllib.error
import urllib.parse
import urllib.request
from typing import Any, Mapping

UA_DESKTOP = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
)
UA_MOBILE = (
    "Mozilla/5.0 (iPhone; CPU iPhone OS 17_2 like Mac OS X) AppleWebKit/605.1.15 "
    "(KHTML, like Gecko) Version/17.2 Mobile/15E148 Safari/604.1"
)

_CTX = ssl._create_unverified_context()
OPENER = urllib.request.build_opener(
    urllib.request.ProxyHandler({}),
    urllib.request.HTTPSHandler(context=_CTX),
)


def request(
    url: str,
    method: str = "GET",
    headers: Mapping[str, str] | None = None,
    payload: Any = None,
    timeout: float = 15.0,
) -> dict:
    """发一个请求。

    payload 为 dict 时按 Content-Type 自动选 JSON / 表单；
    为 str / bytes 时原样发出；为 None 则无 body。
    """
    hdr = {"User-Agent": UA_DESKTOP, "Accept": "*/*", "Accept-Language": "zh-CN,zh;q=0.9"}
    if headers:
        hdr.update({str(k): str(v) for k, v in headers.items()})
    hdr.pop("Content-Length", None)
    hdr.pop("Accept-Encoding", None)

    body: bytes | None = None
    if payload is not None and method.upper() != "GET":
        ctype = str(hdr.get("Content-Type", "")).lower()
        if isinstance(payload, (dict, list)):
            if "json" in ctype:
                body = json.dumps(payload, ensure_ascii=False).encode()
            else:
                body = urllib.parse.urlencode(payload, doseq=True).encode()
                hdr.setdefault("Content-Type", "application/x-www-form-urlencoded")
        elif isinstance(payload, bytes):
            body = payload
        else:
            body = str(payload).encode()

    req = urllib.request.Request(url, data=body, headers=hdr, method=method.upper())
    t0 = time.time()
    try:
        with OPENER.open(req, timeout=timeout) as r:
            return {
                "ok": True,
                "status": r.status,
                "ms": int((time.time() - t0) * 1000),
                "body": r.read(6000).decode("utf-8", "ignore"),
                "url": url,
            }
    except urllib.error.HTTPError as e:
        try:
            text = e.read(4000).decode("utf-8", "ignore")
        except Exception:
            text = ""
        return {"ok": False, "status": e.code, "ms": 0, "body": text, "url": url}
    except Exception as e:  # 超时 / DNS / 连接重置
        return {"ok": False, "status": 0, "ms": 0, "body": "ERR " + repr(e)[:120], "url": url}


def fetch_bytes(url: str, headers: Mapping[str, str] | None = None, timeout: float = 15.0) -> bytes:
    """取二进制（图形验证码图片）。"""
    hdr = {"User-Agent": UA_DESKTOP}
    if headers:
        hdr.update({str(k): str(v) for k, v in headers.items()})
    with OPENER.open(urllib.request.Request(url, headers=hdr), timeout=timeout) as r:
        return r.read()
