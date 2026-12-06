# -*- coding: utf-8 -*-
"""判定逻辑的回归测试。

这些用例全部来自实测回来的真实响应体，改判定顺序时先跑它们。
"""
import unittest

from smsbomb import judge
from smsbomb.sources import Registry


class TestVerdict(unittest.TestCase):
    def test_hollow_shaped_success(self):
        # 51 分米对非法号也返回成功 -> 形态是 SENT，但真伪要靠对账
        self.assertEqual(judge.verdict('{"code":200,"msg":"发送成功","data":[]}'), "SENT")

    def test_bad_number_is_fail(self):
        self.assertEqual(judge.verdict('{"code":"95","msg":"手机格式有误。"}'), "FAIL")
        self.assertEqual(judge.verdict('{"status":1,"msg":"号码不正确"}'), "FAIL")
        self.assertEqual(judge.verdict('{"status":"failed","message":"phone_format_error"}'), "FAIL")

    def test_nested_failure_overrides_outer_ok(self):
        body = '{"code":0,"msg":null,"value":{"code":"-11","msg":"手机号码的格式不正确。"}}'
        self.assertEqual(judge.verdict(body), "FAIL")

    def test_failure_word_without_success(self):
        body = '{"code":"0","message":"12345短信发送失败","respCode":"0"}'
        self.assertEqual(judge.verdict(body), "FAIL")

    def test_rate_beats_success(self):
        body = '{"success":false,"msg":"操作过于频繁，请稍后再试","data":[]}'
        self.assertEqual(judge.verdict(body), "RATE_LIMITED")

    def test_rate_detection(self):
        self.assertTrue(judge.is_rate('{"code":"98","msg":"短信发送数量超限制"}'))
        self.assertTrue(judge.is_rate('{"code":403,"desc":"输入过于频繁，请稍后再试"}'))
        self.assertFalse(judge.is_rate('{"code":0,"msg":"成功"}'))

    def test_captcha_required(self):
        self.assertEqual(judge.verdict('{"Code":1004,"Message":"图片验证码错误"}'), "NEED_CAPTCHA")
        self.assertEqual(judge.verdict('{"message":"请输入图片验证码"}'), "NEED_CAPTCHA")

    def test_unicode_escaped_body(self):
        # 真实响应常是 \u 转义，不解码会把“号码不正确”判成 UNKNOWN
        self.assertEqual(judge.verdict('{"status":1,"msg":"\\u53f7\\u7801\\u4e0d\\u6b63\\u786e"}'), "FAIL")

    def test_empty_body(self):
        self.assertEqual(judge.verdict(""), "EMPTY")

    def test_http_error(self):
        self.assertEqual(judge.verdict("boom", 500), "FAIL")


class TestRegistry(unittest.TestCase):
    def test_registry_loads_and_renders(self):
        reg = Registry()
        self.assertGreaterEqual(len(reg.sources), 20)
        src = reg.get("muchong")
        self.assertIsNotNone(src)
        spec = src.render("13800000000")
        self.assertIn("13800000000", spec["payload"])
        self.assertNotIn("{rand}", spec["url"])

    def test_bandwidth_split(self):
        reg = Registry()
        unlimited = [s.key for s in reg.by_bandwidth("UNLIMITED")]
        self.assertIn("muchong", unlimited)
        limited = [s.key for s in reg.by_bandwidth("LIMITED")]
        self.assertIn("douban", limited)

    def test_browser_sources_not_directly_sendable(self):
        reg = Registry()
        self.assertFalse(reg.get("maoyan").sendable)


if __name__ == "__main__":
    unittest.main()
