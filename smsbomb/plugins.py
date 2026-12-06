# -*- coding: utf-8 -*-
"""需要特殊流程的源（图形码 / token / 二次提交）。

这些站点无法用一段静态模板描述，所以走 handler。每个 handler 的签名统一：

    handler(phone: str, src: Source) -> dict
        {"verdict": ..., "body": ..., "status": int, "stage": str, "tries": int}

接入顺序：`engine.send()` 先看 `src.handler`，有就走这里，没有就渲染模板直发。
"""
from __future__ import annotations

import json
import random
import re
import time

from . import captcha, judge, net

PLUGINS: dict = {}


def plugin(name: str):
    def deco(fn):
        PLUGINS[name] = fn
        return fn

    return deco


def _result(verdict: str, body: str, status: int = 200, **extra) -> dict:
    return {"verdict": verdict, "body": judge.summarize(body, 300),
            "status": status, **extra}


# ------------------------------------------------------------------ 网易
@plugin("netease")
def send_netease(phone: str, src) -> dict:
    """qiye.163.com 的 JSONP 发码口。纯 11 位号，不带 +86。"""
    url = ("https://services.qiye.163.com/service/official/sendCode"
           "?jsonpcallback=cb&mobile=%s&_=%d" % (phone, int(time.time() * 1000)))
    h = {"User-Agent": net.UA_MOBILE, "Referer": "https://qiye.163.com/"}
    r = net.request(url, "GET", h)
    return _result(judge.verdict(r["body"], r["status"], ("短信验证码已发送", '"code":200')),
                   r["body"], r["status"])


# ---------------------------------------------------------------- 阿卡索
@plugin("acadsoc")
def send_acadsoc(phone: str, src) -> dict:
    """B2B_SendSmsCode 走独立通道，和 C 端通道不是同一个频控域。"""
    url = "https://www.acadsoc.com.cn/Ajax/Web.UI.Fun.User.aspx?method=B2B_SendSmsCode"
    h = {
        "Content-Type": "application/x-www-form-urlencoded",
        "Referer": "https://www.acadsoc.com.cn/register",
        "Origin": "https://www.acadsoc.com.cn",
    }
    r = net.request(url, "POST", h, {"phone": phone})
    return _result(judge.verdict(r["body"], r["status"], ('"code":0', '"code": 0')),
                   r["body"], r["status"])


# ---------------------------------------------------------------- 豆瓣
@plugin("douban")
def send_douban(phone: str, src) -> dict:
    """豆瓣：先要码，识别错了换图重试（实测第 2 次基本必中）。参数名必须是
    captcha_id + captcha_solution，其余组合一律回 captcha_required。"""
    api = "https://accounts.douban.com/j/mobile/login/request_phone_code"
    h = {
        "Content-Type": "application/x-www-form-urlencoded; charset=UTF-8",
        "Referer": "https://accounts.douban.com/passport/login",
        "Origin": "https://accounts.douban.com",
        "X-Requested-With": "XMLHttpRequest",
    }

    def fetch():
        r = net.request(api, "POST", h,
                        {"area_code": "+86", "number": phone, "analytics": "analytics_log"})
        try:
            d = json.loads(r["body"])
        except Exception:
            return None, "not json: " + r["body"][:100]
        if d.get("status") == "success":
            return {"already": True}, None
        p = d.get("payload") or {}
        if not (p.get("captcha_id") and p.get("captcha_image_url")):
            return None, "no captcha payload: " + r["body"][:120]
        img = net.fetch_bytes(p["captcha_image_url"],
                              {"Referer": "https://accounts.douban.com/"})
        ans, raw = captcha.solve_text(img)
        return {"id": p["captcha_id"], "ans": ans, "raw": raw}, None

    cap, err = fetch()
    if err:
        return _result("NEED_CAPTCHA", err)
    if cap.get("already"):
        return _result("SENT", "first shot succeeded without captcha", stage="direct")

    for i in range(1, 9):
        r = net.request(api, "POST", h, {
            "area_code": "+86", "number": phone, "analytics": "analytics_log",
            "captcha_id": cap["id"], "captcha_solution": cap["ans"],
        })
        try:
            d = json.loads(r["body"])
        except Exception:
            d = {}
        if d.get("status") == "success":
            return _result("SENT", r["body"], r["status"], stage="sent", tries=i,
                           ocr=cap["raw"])
        msg = str(d.get("message", "")) + str(d.get("description", ""))
        if "captcha" in msg or "验证码" in msg:     # 识别不准 → 换图重打
            cap, err = fetch()
            if err:
                return _result("NEED_CAPTCHA", err, tries=i)
            if cap.get("already"):
                return _result("SENT", "sent during retry", stage="direct2", tries=i)
            continue
        return _result(judge.verdict(r["body"], r["status"]), r["body"], r["status"],
                       stage="other", tries=i)
    return _result("NEED_CAPTCHA", "ocr 8 次未过", stage="exhausted")


# -------------------------------------------------------------- 沪江系
@plugin("hujiang")
def send_hujiang(phone: str, src) -> dict:
    """沪江 / CCtalk / hitalk 共用一套 UCenter：取码必须带 token，
    提交必须同时给 imgcode + token，否则 IsValidate=false。cctalk 只吃 GET。"""
    last = ""
    for host in ("pass.hujiang.com", "pass.cctalk.com"):
        referer = "https://%s/" % host
        try:
            raw = net.request(
                "https://captcha.yeshj.com/api_v2?w=200&h=96&t=%d" % int(time.time() * 1000),
                "GET", {"Referer": referer}, timeout=12)["body"]
            d = json.loads(re.search(r"\{.*\}", raw).group(0))
            tok = d["token"]
            img_url = ("https:" + d["img"]) if d["img"].startswith("//") else d["img"]
            img = net.fetch_bytes(img_url, {"Referer": referer})
            ans, raw_txt, kind = captcha.solve_math(img)
        except Exception as e:
            last = "captcha fail: %r" % (e,)
            continue

        params = {
            "mobile": "+86-" + phone, "imgcode": ans, "token": tok,
            "sendtype": "mobilemsgpwd", "msgtype": 1, "captchaVersion": 2,
        }
        if "cctalk" in host:
            qs = "&".join("%s=%s" % (k, v) for k, v in params.items())
            url = "https://pass.cctalk.com/intraApi/v1/sms/send?action=SendMsg&" + qs
            r = net.request(url, "GET", {"Referer": referer})
        else:
            url = "https://pass.hujiang.com/Handler/UCenter.json?action=SendMsg"
            r = net.request(url, "POST", {"Referer": referer,
                                          "Content-Type": "application/x-www-form-urlencoded; charset=UTF-8",
                                          "Origin": referer[:-1]}, params)
        last = r["body"]
        if "验证码错误" in last or "1004" in last:
            continue
        v = "RATE_LIMITED" if judge.is_rate(last) else (
            "SENT" if ('"IsValidate":true' in last.replace(" ", "") or '"Code":0' in last.replace(" ", "")) else "UNKNOWN")
        return _result(v, last, r["status"], host=host, ocr=raw_txt, kind=kind)
    return _result("NEED_CAPTCHA" if last else "FAIL", last or "captcha unavailable")


# ---------------------------------------------------------------- 很火
@plugin("henhuo")
def send_henhuo(phone: str, src) -> dict:
    """很火 App：验证码按号码绑定，取图必须带 phone，不带必然回 2004。"""
    base = "http://www.henhuoapp.com/api/method/"
    ref = {"Referer": "http://www.henhuoapp.com/"}

    def fetch_code():
        for _ in range(3):
            r = net.request(base + "imgCode?phone=%s&r=%d" % (phone, random.randint(1, 999999)),
                            "GET", ref, timeout=12)
            if r["body"].startswith("\x89PNG") or r["ok"]:
                pass
            img = net.fetch_bytes(base + "imgCode?phone=%s&r=%d" % (phone, random.randint(1, 999999)),
                                  ref, timeout=12)
            if not img.startswith(b"\x89PNG"):
                time.sleep(0.6)
                continue
            ans, raw = captcha.solve_text(img, 4)
            if len(ans) == 4:
                return ans, raw
        return None, None

    for i in range(1, 7):
        code, raw = fetch_code()
        if not code:
            continue
        r = net.request(base + "getCode?phone=%s&imgcode=%s&type=1" % (phone, code), "GET", ref)
        s = r["body"]
        if "2004" in s:                      # 验证码错，换图
            time.sleep(0.8)
            continue
        v = "SENT" if ('"code":"1"' in s or "成功" in s) else judge.verdict(s, r["status"])
        return _result(v, s, r["status"], ocr=raw, tries=i)
    return _result("NEED_CAPTCHA", "captcha failed 6 times")


# -------------------------------------------------------------- 画啦啦
@plugin("draw")
def send_draw(phone: str, src) -> dict:
    """画啦啦：首条免码，第 2 条起回 4011 要图形码（同号窗口内）。"""
    url = "https://gw-sp.61info.cn/bizcenter-usercenter/o/login/sendCaptcha"
    h = {
        "Content-Type": "application/json;charset=UTF-8",
        "Referer": "https://www.61draw.com/",
        "Origin": "https://gw-sp.61info.cn",
    }
    r = net.request(url, "POST", h, {"mobile": phone, "telCode": "1"})
    return _result(judge.verdict(r["body"], r["status"], ('"code":0', '"succeed":true')),
                   r["body"], r["status"])
