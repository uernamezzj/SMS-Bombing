# -*- coding: utf-8 -*-
"""响应判定——本项目最容易做错的地方。

三条铁律（都是踩坑换来的）：

1. **返回“发送成功”不等于短信真的下发。** 实测 17 个池化源里 16 个返回成功却零到达，
   多是建站模板没配通道（“发送失败，请检查短信配置是否正确”同一模板）。
2. **返回“风控拦截”也不等于没发。** 猫眼 `101190 user_login_yoda_verify` 拦了但是短信照到。
3. **判真伪唯一可信的外部证据是：发送时刻 × 短信到达时刻（±10s）**，
   内部证据是“同号 60s 内二次请求被频控拦住”（空转接口永远不会频控）。

因此这里只做**形态分类**，不做“真伪结论”；真伪由 `ledger.py` 的实收对账给出。
"""
from __future__ import annotations

import re

# 优先级：频控 > 过码 > 成功 > 失败
RATE_WORDS = (
    "频繁", "过于", "稍后", "超限", "超限制", "数量超", "频控", "频率",
    "已获取", "秒内", "稍后再试", "too many", "too frequent", "frequency",
    "rate limit", "already sent",
)
CAPTCHA_WORDS = (
    "图形验证码", "图片验证码", "请输入验证码", "验证码错误", "captcha",
    "slide", "滑块", "滑动验证", "点选", "yidun", "geetest", "tcaptcha",
)
OK_WORDS = (
    "发送成功", "已发送", "已下发", "验证码已发送", "短信发送成功", "操作成功", "发送完毕",
    '"code":0', '"code": 0', '"code":"0"', '"code":"1"', '"code":200', '"code": 200',
    '"status":0', '"status": 0', '"success":true', '"success": true',
    '"result":0', '"ret":"ok"', '"msg":"成功"', '"message":"成功"',
    '"desc":"success"', '"respCode":0', "success",
)
STRONG_FAIL = ("不正确", "不合法", "格式不", "有误", "不能为空", "非法", "号码错误")

FAIL_WORDS = (
    "错误", "失败", "不正确", "不合法", "不能为空", "缺少", "非法", "有误", "格式不",
    "fail", "error", "denied", "forbidden",
)


_UNI = re.compile(r"\\u([0-9a-fA-F]{4})")


def unescape(s: str) -> str:
    """把 JSON 里的 `\\u53f7\\u7801` 还原成中文——很多接口 toda 返回转义串，
    不解码会导致“号码不正确”被判成 UNKNOWN。"""
    if "\\u" not in s:
        return s
    return _UNI.sub(lambda m: chr(int(m.group(1), 16)), s)


def _norm(s: str) -> str:
    return re.sub(r"\s+", "", unescape(s or "")).lower()


def is_rate(body: str) -> bool:
    b = _norm(body)
    return any(_norm(w) in b for w in RATE_WORDS)


def is_captcha(body: str) -> bool:
    b = _norm(body)
    return any(_norm(w) in b for w in CAPTCHA_WORDS)


def verdict(body: str, status: int = 200, ok_words: tuple[str, ...] | None = None) -> str:
    """把一次响应归类成 6 个形态之一。

    SENT / RATE_LIMITED / NEED_CAPTCHA / FAIL / EMPTY / UNKNOWN
    顺序是刻意的：频繁词优先于成功词，避免 `success:false 操作过于频繁` 被误判成功。
    """
    raw = unescape(body or "")
    b = _norm(raw)

    if status in (0,) and raw.startswith("ERR"):
        return "FAIL"
    if is_rate(raw):
        return "RATE_LIMITED"
    if is_captcha(raw):
        return "NEED_CAPTCHA"

    # 内层字段明确报“格式不正确”的，即使外层 code 是 0 也不能算成功
    # 实例：acadsoc 回 {"code":0,"value":{"code":"-11","msg":"手机号码的格式不正确。"}}
    if any(w in raw for w in STRONG_FAIL):
        return "FAIL"

    # 明确写了“失败”且没写“成功”的，先判失败——`{"code":"0","message":"12345短信发送失败"}` 就是这种
    if "失败" in raw and "成功" not in raw:
        return "FAIL"

    words = ok_words or OK_WORDS
    if any(_norm(w) in b for w in words):
        return "SENT"
    if status == 200 and not b:
        return "EMPTY"
    if status >= 400:
        return "FAIL"
    if any(_norm(w) in b for w in FAIL_WORDS):
        return "FAIL"
    return "UNKNOWN"


def summarize(body: str, limit: int = 160) -> str:
    return re.sub(r"\s+", " ", body or "")[:limit]
