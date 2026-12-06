# -*- coding: utf-8 -*-
"""图形码识别（可选依赖 ddddocr + Pillow）。

沪江那类站点给的是**算式图**（`12÷2=?`），ddddocr 会把它读成 `12+2=?` 或把 `÷` 读成 `2`，
所以这里先放大 3 倍再识别，然后把 `÷ × −` 归一成 `* / -` 并求值；
识别不出算式就退化成普通 4 位字符码。

未安装 ddddocr 时这里会抛 `CaptchaUnavailable`，上层降级为 NEED_CAPTCHA，不影响其他源。
"""
from __future__ import annotations

import io
import re
from typing import Any

_ocr: Any = None
_ocr_failed = False


class CaptchaUnavailable(RuntimeError):
    pass


def ocr():
    global _ocr, _ocr_failed
    if _ocr is None:
        if _ocr_failed:
            raise CaptchaUnavailable("ddddocr 不可用（pip install ddddocr）")
        try:
            import ddddocr

            _ocr = ddddocr.DdddOcr(show_ad=False)
        except Exception as e:
            _ocr_failed = True
            raise CaptchaUnavailable("ddddocr 不可用：%r" % (e,))
    return _ocr


def _upscale(img: bytes, times: int = 3) -> bytes:
    """放大再识别，算式图必须这么做，否则 ÷ 会被读成 2。"""
    try:
        from PIL import Image
    except Exception:
        return img
    im = Image.open(io.BytesIO(img)).convert("L")
    im = im.resize((im.width * times, im.height * times), Image.LANCZOS)
    buf = io.BytesIO()
    im.save(buf, format="PNG")
    return buf.getvalue()


def solve_math(img: bytes) -> tuple[str, str, str]:
    """返回 (答案, 原始识别文本, 类型)，类型为 '算式' / '字符'。"""
    txt = ocr().classification(_upscale(img))
    s = (
        txt.replace("÷", "/").replace("×", "*").replace("X", "*").replace("x", "*")
        .replace("−", "-").replace("–", "-").replace("＋", "+")
        .replace("=", "").replace("?", "").replace(" ", "")
    )
    m = re.search(r"(\d+)\s*([*/+\-])\s*(\d+)", s)
    if m:
        a, op, b = int(m.group(1)), m.group(2), int(m.group(3))
        val = None
        if op == "*":
            val = a * b
        elif op == "/":
            val = a // b if b else None
        elif op == "+":
            val = a + b
        elif op == "-":
            val = a - b
        if val is not None:
            return str(val), txt, "算式"
    return re.sub(r"[^0-9A-Za-z]", "", txt)[:4], txt, "字符"


def solve_text(img: bytes, length: int = 0) -> tuple[str, str]:
    """普通字符码；length>0 时截断。"""
    txt = ocr().classification(img)
    ans = re.sub(r"[^0-9A-Za-z]", "", txt)
    return (ans[:length] if length else ans), txt
