# -*- coding: utf-8 -*-
"""从实测记录生成 `data/sources.json`。

一次性脚本，保留在仓库里是为了让「源是怎么来的」可追溯：
`sources_verified.json`（原样抓到的完整请求）+ `reality.json`（实收状态）
→ 归一化成引擎能吃的模板。
"""
from __future__ import annotations

import json
from pathlib import Path

SRC = Path("D:/Projects/Python/sms_recon")
OUT = Path(__file__).resolve().parent.parent / "data"
OUT.mkdir(parents=True, exist_ok=True)

verified = json.loads((SRC / "sources_verified.json").read_text(encoding="utf-8"))
reality = json.loads((SRC / "reality.json").read_text(encoding="utf-8"))

META = {
    "muchong":    ("小木虫", "好未来", "UNLIMITED", 0, 23, "QUOTA_OUT", "无同号冷却，11 连发全中；但总量配额约 23 条/时段，撞了 code:98"),
    "9377":       ("9377 游戏", "9377 游戏 GAMES", "LIMITED", 60, 2, "DEAD_QUOTA", "60s 窗口可复现 7/10，配额耗尽后 ret:-2"),
    "kmszpt":     ("昆明数字平台", "", "LIMITED", 60, 2, "HOLLOW", "返回发送成功但零到达"),
    "51fenmi":    ("51 分米", "", "LIMITED", 60, 2, "HOLLOW", "返回 code:200 但零到达"),
    "16888":      ("16888 汽车", "", "LIMITED", 60, 2, "HOLLOW", "返回 ret:ok 但零到达"),
    "eqxiu":      ("易企秀", "", "LIMITED", 60, 2, "HOLLOW", "返回操作成功但零到达"),
    "diantoushi": ("点头石", "", "LIMITED", 60, 2, "HOLLOW", "无频控，疑似空转"),
    "daojia":     ("天鹅到家", "", "LIMITED", 60, 2, "HOLLOW", "返回 success 但零到达"),
    "feeclouds":  ("费耘网", "", "LIMITED", 60, 2, "HOLLOW", "纯文本 success，零到达"),
    "lejiao":     ("乐教乐学", "", "LIMITED", 60, 2, "HOLLOW", "result:0 成功，零到达"),
    "netease_cg": ("网易云游戏", "网易", "LIMITED", 300, 2, "RATE_HARD", "首枪 {} 成功、二枪 403；本号已被易盾标记 need_yidun_validate_fail_enough"),
    "eheren":     ("e 赫兰", "", "LIMITED", 60, 2, "HOLLOW", "code:1 成功，零到达"),
    "wbtrans":    ("万邦物流", "", "LIMITED", 60, 2, "HOLLOW", "文案回显手机号，零到达"),
    "fkw":        ("凡科网", "", "LIMITED", 60, 2, "HOLLOW", "existed:false 放行，零到达"),
    "ztgame":     ("巨人网络", "巨人网络", "LIMITED", 120, 2, "RATE_IP", "参数名是 phone 不是 mobile；IP 级频繁，success:false 即未下发"),
    "caiyun":     ("彩云小译", "", "LIMITED", 60, 2, "HOLLOW", "需要 Cy-Token，token 会掉；零到达"),
    "clssn":      ("劳动保障新闻网", "", "LIMITED", 60, 2, "BLOCKED_CAPTCHA", "先要图形码，未打通"),
}

HANDLED = [
    {"key": "netease", "name": "网易企业邮", "handler": "netease", "sig": "网易",
     "bandwidth": "LIMITED", "window": 180, "cap": 2, "status": "RATE_HARD",
     "note": "JSONP 发码口；本号 403 输入过于频繁，只有 12:18 那批 4 条出去过"},
    {"key": "douban", "name": "豆瓣", "handler": "douban", "sig": "豆瓣网",
     "bandwidth": "LIMITED", "window": 180, "cap": 2, "status": "REAL",
     "note": "6 位字符码；参数名必须 captcha_id + captcha_solution；识别错就换图重打"},
    {"key": "hujiang", "name": "沪江系", "handler": "hujiang", "sig": "沪江",
     "bandwidth": "LIMITED", "window": 60, "cap": 2, "status": "REAL",
     "note": "api_v2 取码带 token，提交必须 imgcode+token；沪江/CCtalk/hitalk 共享 60s"},
    {"key": "henhuo", "name": "很火 App", "handler": "henhuo",
     "sig": "速通互联/北京速通互联/北京云渚", "bandwidth": "LIMITED", "window": 120, "cap": 2,
     "status": "REAL", "note": "验证码按号码绑定，取图必须带 phone；即「狠货」那三家通道"},
    {"key": "acadsoc", "name": "阿卡索 B2B", "handler": "acadsoc", "sig": "阿卡索",
     "bandwidth": "LIMITED", "window": 60, "cap": 2, "status": "REAL",
     "note": "B2B_SendSmsCode 走独立通道，和 C 端不是同一个频控域"},
    {"key": "draw", "name": "画啦啦", "handler": "draw", "sig": "",
     "bandwidth": "LIMITED", "window": 120, "cap": 2, "status": "FIRST_FREE",
     "note": "首条免码，第 2 条起回 4011 要图形码"},
]

BROWSER = [
    {"key": "gaotu", "name": "高途", "bandwidth": "BROWSER_ONLY", "sig": "高途",
     "status": "REAL", "window": 300, "cap": 2, "login_url": "https://www.gaotu.cn/login",
     "note": "浏览器点发送能真发；纯 HTTP 需要图片码 130"},
    {"key": "juhe", "name": "聚合数据", "bandwidth": "BROWSER_ONLY", "sig": "天聚地合(苏州)",
     "status": "REAL", "window": 180, "cap": 2, "login_url": "https://www.juhe.cn/register",
     "note": "浏览器注册页点发送：code:1 短信验证码发送成功"},
    {"key": "maoyan", "name": "猫眼电影", "bandwidth": "BROWSER_ONLY", "sig": "猫眼电影",
     "status": "REAL", "window": 300, "cap": 2, "login_url": "https://passport.maoyan.com/login",
     "note": "返回 101190 yoda 风控但短信真发；h5_fingerprint 由 H5guard.js 现算"},
    {"key": "weimob", "name": "微盟", "bandwidth": "BROWSER_ONLY", "sig": "微盟",
     "status": "REAL", "window": 300, "cap": 2, "login_url": "https://account.weimob.com/codeLogin",
     "note": "腾讯 TCaptcha 点选前置；浏览器点完就真发，纯 HTTP 回 rs=5 / 10401"},
]

entries: list[dict] = []
KEY_ALIAS = {"51fenmi": "fenmi"}

for key0, item in verified.items():
    key = KEY_ALIAS.get(key0, key0)
    name, sig, bw, win, cap, status, note = META.get(
        key0, (key0, "", "LIMITED", 60, 2, "UNTESTED", ""))
    url = item["url"]
    if key == "muchong" and "rd=0.857389" in url:
        url = url.replace("rd=0.857389", "rd={rand}")
    if key == "ztgame":
        url = url.replace("mobile=", "phone=")
    url = url.replace("[phone]", "{phone}")
    payload = item.get("data")
    if isinstance(payload, str) and not payload.strip():
        payload = None
    if isinstance(payload, str):
        payload = payload.replace("[phone]", "{phone}")
    elif isinstance(payload, dict):
        payload = {k: (v.replace("[phone]", "{phone}") if isinstance(v, str) else v)
                   for k, v in payload.items()}
    ok_words = []
    if key == "muchong":
        ok_words = ["短信发送成功"]
    entries.append({
        "key": key, "name": name, "sig": sig, "method": item.get("method", "POST"),
        "url": url, "headers": item.get("header") or {}, "payload": payload,
        "ok_words": ok_words, "handler": None,
        "bandwidth": bw, "window": win, "cap": cap, "status": status, "note": note,
    })

entries.extend(HANDLED)
entries.extend(BROWSER)

(OUT / "sources.json").write_text(json.dumps(entries, ensure_ascii=False, indent=1),
                                 encoding="utf-8")

real = {k: {"sig": v.get("sig", ""), "status": v.get("status", "UNTESTED"),
            "received": v.get("n", 0), "note": v.get("note", "")}
        for k, v in reality.items() if not k.startswith("_")}
(OUT / "reality.json").write_text(json.dumps(real, ensure_ascii=False, indent=1),
                                  encoding="utf-8")

print("sources:", len(entries), "| reality:", len(real))
print("keys:", [e["key"] for e in entries])
