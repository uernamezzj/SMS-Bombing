# -*- coding: utf-8 -*-
"""浏览器兜底（实验性）。

有一类源纯 HTTP 永远打不通，因为发码按钮前面挂着**页面级**风控：
腾讯 TCaptcha 点选、极验滑块、阿里 FEC（`_fec_sbu/fec_wrapper.js`）、
美团 yoda（`101190` + `h5_fingerprint` 现算）。这些 token/指纹必须在真实页面里生成。

用原生 CDP（`--remote-debugging-port`），不依赖 Selenium/Playwright：

    chrome --remote-debugging-port=9222 --user-data-dir=/tmp/cdp-profile
    python -m smsbomb browser 1318xxxxxxx maoyan --port 9222

注意：本模块只负责「打开页面 → 切短信 tab → 填号 → 点发送 → 收集命中请求」，
**不负责过码**。点选/滑块要么人工点一下，要么接打码平台。
"""
from __future__ import annotations

import json
import re
import time
import urllib.request

from . import judge

SMS_HINTS = ("sms", "code", "captcha", "verify", "sendcode", "sendmsg", "passcode",
             "verification", "otp")

FILL_JS = r"""
(function(phone){
  const ins = [...document.querySelectorAll('input')];
  const pick = ins.find(i => /phone|mobile|tel|account/i.test(i.name + i.id + i.placeholder + (i.type||'')))
            || ins.find(i => i.type === 'tel' || i.type === 'text');
  if (!pick) return 'NO_INPUT';
  pick.focus();
  pick.value = phone;
  pick.dispatchEvent(new Event('input', {bubbles:true}));
  pick.dispatchEvent(new Event('change', {bubbles:true}));
  return 'FILLED ' + (pick.name || pick.id || pick.placeholder || 'input');
})(%s)
"""

CLICK_JS = r"""
(function(){
  const nodes = [...document.querySelectorAll('button,a,span,div')];
  const hit = nodes.find(n => /获取验证码|发送验证码|获取短信|发送短信|立即获取|免费获取/.test((n.innerText||'').trim()))
           || nodes.find(n => /获取验证码|发送验证码/.test((n.innerText||'')));
  if (!hit) return 'NO_BTN';
  hit.click();
  return 'CLICKED ' + (hit.innerText||'').trim().slice(0,20);
})()
"""


class CDP:
    def __init__(self, port: int = 9222):
        self.port = port
        self.ws = None
        self.seq = 0
        self.events: list[dict] = []

    def _targets(self):
        with urllib.request.urlopen("http://127.0.0.1:%d/json" % self.port, timeout=5) as r:
            return json.load(r)

    def connect(self, url: str | None = None):
        from websocket import create_connection          # websocket-client

        pages = [t for t in self._targets() if t.get("type") == "page"]
        if not pages:
            raise RuntimeError("没有可用 page target，先手动开一个标签页")
        self.ws = create_connection(pages[0]["webSocketDebuggerUrl"], timeout=20,
                                    enable_multithread=True)
        self.send("Page.enable")
        self.send("Network.enable")
        if url:
            self.send("Page.navigate", {"url": url})
            time.sleep(4)
        return self

    def send(self, method: str, params: dict | None = None) -> dict:
        self.seq += 1
        self.ws.send(json.dumps({"id": self.seq, "method": method, "params": params or {}}))
        while True:
            msg = json.loads(self.ws.recv())
            if msg.get("id") == self.seq:
                return msg
            self.events.append(msg)

    def eval(self, expr: str) -> str:
        r = self.send("Runtime.evaluate", {"expression": expr, "returnByValue": True})
        try:
            return str(r["result"]["result"].get("value"))
        except Exception:
            return ""

    def drain(self, seconds: float = 3.0) -> list[dict]:
        """把这段时间内收到的 Network 事件读完。"""
        end = time.time() + seconds
        self.ws.settimeout(0.5)
        while time.time() < end:
            try:
                self.events.append(json.loads(self.ws.recv()))
            except Exception:
                continue
        return self.events

    def close(self):
        if self.ws:
            try:
                self.ws.close()
            except Exception:
                pass


def send(phone: str, login_url: str, port: int = 9222, wait: float = 3.0) -> dict:
    cdp = CDP(port).connect(login_url)
    try:
        fill = cdp.eval(FILL_JS % json.dumps(phone))
        time.sleep(0.4)
        click = cdp.eval(CLICK_JS)
        events = cdp.drain(wait)
    finally:
        cdp.close()

    urls = []
    for e in events:
        p = e.get("params", {})
        u = (p.get("request") or {}).get("url") or (p.get("response") or {}).get("url") or ""
        if u and any(h in u.lower() for h in SMS_HINTS):
            urls.append(u)
    v = "SENT" if urls and not any(judge.is_rate(u) for u in urls) else "CHECK"
    return {"verdict": v, "status": 200,
            "body": " | ".join([fill, click] + urls[:4])[:600]}
