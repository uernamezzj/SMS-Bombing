# `data/sources.json` 字段说明

一条源 = 一段可渲染的请求模板 + 一组状态。新增源通常**不需要改代码**。

| 字段 | 类型 | 说明 |
|---|---|---|
| `key` | str | 唯一标识，CLI 里用它点名 |
| `name` | str | 显示名 |
| `sig` | str | 短信签名（实收确认后才填） |
| `method` | str | `GET` / `POST` |
| `url` | str | 含占位符的地址 |
| `headers` | obj | 请求头；`Content-Type` 决定 payload 编码方式 |
| `payload` | obj \| str \| null | dict 时按 Content-Type 编 JSON / 表单；str 时原样发出 |
| `ok_words` | list | 该源专属的成功词（不填用全局词表） |
| `handler` | str \| null | 指向 `smsbomb/plugins.py` 的 `PLUGINS` 键；需要过码/二次提交时用 |
| `bandwidth` | str | `UNLIMITED` / `LIMITED` / `LOCKED` / `BROWSER_ONLY` |
| `window` | int | 同号冷却秒数（`LIMITED` 用） |
| `cap` | int | 最多打几次（`LIMITED` 默认 2；`UNLIMITED` 填总量配额） |
| `status` | str | 见下表 |
| `note` | str | 一句话说清它的坑 |
| `login_url` | str | `BROWSER_ONLY` 源的登录页 |

## 占位符

| 占位 | 渲染结果 |
|---|---|
| `{phone}` | `13800000000` |
| `{cc}` | `+86-13800000000` |
| `{intl}` | `8613800000000` |
| `{rand}` | 6 位随机小数（防缓存；很多接口要求每次不同） |
| `{ts}` | 毫秒时间戳 |
| `{uuid}` | 随机 uuid4 hex |

## `status` 取值

| 值 | 含义 |
|---|---|
| `REAL` | 手机实收确认 |
| `HOLLOW` | 返回成功但零到达 |
| `QUOTA_OUT` | 曾真发，总量配额已耗尽 |
| `DEAD_QUOTA` | 曾真发，配额耗尽后接口转死 |
| `RATE_HARD` | 该号码被硬锁（403 / 易盾） |
| `RATE_IP` | IP 级频控 |
| `BLOCKED_CAPTCHA` | 图形码前置，未打通 |
| `FIRST_FREE` | 首条免码，之后要码 |
| `UNTESTED` | 未测 |

## 加一条源的流程

```bash
# 1) 先零成本验证参数名（打 12345）
python -m smsbomb send <key> 12345 --dry-run     # 看渲染对不对
python -m smsbomb send <key> 12345               # 看服务端参数校验

# 2) 回「手机格式有误 / 号码不正确」才值得打真号
python -m smsbomb send <key> <你的号>

# 3) 收到短信后对账，把 status 从 UNTESTED 改成 REAL
python -m smsbomb ledger join <你的号> --file receipts.txt --apply
```

## 什么情况下写 handler

满足任一条就写 handler，否则一律用模板：

- 发码前要先取图形码 / token（豆瓣、沪江、很火）
- 要二次提交（先 `captcha_required`，识别后再带 `captcha_id` + `captcha_solution`）
- URL 里有必须现算的签名（sign / rsign / FEC）

模板加 `handler` 后，`url/payload` 仅作注释用途，实际请求由 handler 发出。
