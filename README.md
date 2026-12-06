# SMS-Bombing · 短信通道实收审计

> **本项目是一个个人学习 / 安全研究项目，不是产品，不提供任何可用性与合规性保证。**
> 仅用于在**已获得明确授权**的前提下，评估自有或受托系统的短信通道健壮性与风控有效性。
> 严禁用于对任何未经授权的号码、站点或人进行骚扰。使用者须自行承担全部法律责任。

这个项目研究的不是“怎么发”，而是**“发出去的这个接口，到底有没有真发”**。

## 核心结论

大量所谓“短信接口”返回 `发送成功`，实际一条都不到。只看响应文案做判活，
得到的清单九成是废的；能站得住的只有**时间戳对账**。

因此本项目沉淀的是**方法 + 工具**：怎么零成本筛掉空壳，怎么从响应形态反推频控，
怎么用“到达时刻”反查“哪次调用”，以及怎么把源按有无频控分成两套打法。

> 仓库收录了哪些源、各自是什么状态，见 `data/sources.json` 与 `data/reality.json`；
> 本文不展开逐源明细。

---

## 三条铁律

1. **“发送成功”不等于下发。**
   同一套建站模板甚至返回 `{"message":"发送失败，请检查短信配置是否正确"}` —— 通道根本没配，
   但前端提示照样是“已发送”。

2. **“风控拦截”不等于没发。**
   有的接口返回风控错误码、页面还提示要人机验证，短信却已经发出去了。
   判定顺序必须是：**频控词 > 过码词 > 强失败 > 成功词**，不能见“失败”就放弃。

3. **唯一可信判据是时间戳对账。**
   用 `logs/send_log.jsonl` 的调用时刻，去对手机短信的到达时刻（默认 ±90s 窗口）。
   次要证据是**同号二次请求是否被频控拦住** —— 空壳接口永远不会频控，
   所以“被拦住”反而是它在真发的证明。

---

## 安装

核心只用标准库，零依赖：

```bash
pip install .                 # 基础
pip install ".[captcha]"      # 过码：ddddocr + Pillow
pip install ".[browser]"      # 浏览器兜底：websocket-client
```

---

## 用法

### 1. 列表

```bash
python -m smsbomb list
python -m smsbomb list --json
```

### 2. 零成本探活（打非法号，不产生任何短信）

```bash
python -m smsbomb probe --workers 12
```

| 返回 | 含义 |
|---|---|
| `手机格式有误 / 号码不正确` | **参数名写对、通道活着**，可以打真号 |
| `手机号码不能为空` | **参数名写错了**，换字段名 |
| `发送成功`（对非法号也成功） | **空壳**，直接丢 |

这一条能省掉绝大部分无谓请求，也是一份“接口清单”是否可信的分水岭：
只验证了“HTTP 200 + 成功文案”的清单，基本没有参考价值。

### 3. 单源 / 多源

```bash
python -m smsbomb send <key> 13800000000
python -m smsbomb send <key> 13800000000 --dry-run     # 只渲染请求，不发
python -m smsbomb burst 13800000000 --rounds 3 --gap 3 --keys k1,k2,k3
```

### 4. 双策略编排

规则：**无频控源高频连打；有频控源最多 2 枪，撞限立刻封源。**

```bash
python -m smsbomb barrage 13800000000 --minutes 10 --unlimited-gap 3
python -m smsbomb barrage 13800000000 --only-unlimited
```

- `UNLIMITED`：按 `--unlimited-gap` 秒连打，撞总量配额自动封闭
- `LIMITED`：两次之间等 `window` 秒，最多 `cap` 次；命中任何频控词立即 `CLOSED`
- 全部封闭后提前退出，不空转

继续硬试只会把号码越打越脏，所以“撞限即封”比“重试到成功”更有效。

### 5. 实收对账（唯一能定真伪的步骤）

```bash
# logs/receipts.txt 一行一条：「时间 签名」
# 12:55 某某平台
# 12:26 某某游戏
python -m smsbomb ledger join 13800000000 --file logs/receipts.txt --apply
python -m smsbomb ledger stats 13800000000
```

输出每个源「到达 / 发送」的命中率，命中率 0 的自动标 `HOLLOW` 并写回 `data/reality.json`。

### 6. 浏览器兜底（实验性）

```bash
# 先以 --remote-debugging-port=9222 启动本地浏览器
python -m smsbomb browser 13800000000 <key> --port 9222
```

---

## 数据模型

源全部由 `data/sources.json` 描述，**加源不用改代码**：

```json
{
  "key": "example",
  "name": "示例源",
  "method": "POST",
  "url": "https://example.com/api/sms/send?rd={rand}",
  "headers": {"Referer": "https://example.com/"},
  "payload": "phone={phone}&code=0",
  "ok_words": ["发送成功"],
  "handler": null,
  "bandwidth": "LIMITED",
  "window": 60,
  "cap": 2,
  "status": "UNTESTED",
  "sig": "示例签名",
  "note": "复现要点写在这里"
}
```

| 字段 | 说明 |
|---|---|
| `key` / `name` | 命令行引用名 / 展示名 |
| `method` / `url` / `headers` / `payload` | 请求模板，`payload` 可为 query 串、JSON 或 `{k:v}` |
| `ok_words` | 成功文案，命中即判 SENT |
| `handler` | 需过码 / 二次提交时指向 `plugins.py` 里的实现 |
| `bandwidth` | `UNLIMITED` / `LIMITED` / `LOCKED` / `BROWSER_ONLY` |
| `window` / `cap` | 同号冷却秒数 / 单窗口最多打几次 |
| `status` | `REAL` / `QUOTA_OUT` / `RATE_HARD` / `RATE_IP` / `DEAD_QUOTA` / `BLOCKED_CAPTCHA` / `FIRST_FREE` / `UNTESTED` |
| `sig` | 短信签名，用于把到达记录归属到源 |
| `note` | 复现要点 |

占位符：`{phone}` `{cc}`（`+86-xxx`）`{intl}`（`86xxx`）`{rand}` `{ts}` `{uuid}`。

`data/reality.json` 是实收对账的覆盖层：`{key: {sig, status, received, note}}`，
`ledger join --apply` 只写这里，不改 `sources.json`。

---

## 目录

```
smsbomb/
  net.py        统一 HTTP（强制直连，绕开 fake-ip）
  judge.py      响应形态判定（频控 > 过码 > 强失败 > 成功）
  captcha.py    图形码识别 + 算式求解
  sources.py    源装载 + 占位符渲染
  engine.py     唯一发送出口 + 全量落账
  plugins.py    过码 / 二次提交类源
  probe.py      非法号零成本探活
  barrage.py    双策略状态机
  ledger.py     实收对账（真伪的唯一判据）
  browser.py    浏览器兜底（实验性，CDP）
  cli.py        命令行入口
data/
  sources.json  源清单（唯一事实来源）
  reality.json  实收状态覆盖层
```

---

## 已知边界

打不通的往往不是“接口死了”，而是前置条件没满足：

| 前置类型 | 需要 |
|---|---|
| 点选 / 滑块类人机验证 | 打码服务或轨迹模型 |
| 页面内 JS 计算的风控参数 | 真实浏览器执行，不能纯 HTTP 复现 |
| 设备或环境指纹 | 一致性伪造，成本高 |
| 请求签名（RSA / sign / token） | 逆向签名算法 |

真正的瓶颈不是源数量，而是**单源同号频控 + 号码疲劳**：同一条通道通常只有
“每个冷却窗口 2 次”的有效带宽，撞多了会被锁号、锁 IP。要提升吞吐，靠的是
**多通道轮转 + 多个独立频控域**，而不是把同一条源反复打。

---

## 免责声明

1. **本项目仅用于学习与研究**：作者编写它的目的，是理解短信通道的判活方式、频控形态、
   验证码前置与“响应文案不可信”这一工程现象，并沉淀一套可复现的审计方法。
   它不是工具产品，不面向任何实际业务场景。
2. **仅限授权环境**：如需在真实系统上验证，必须取得系统所有者或运营方的**书面授权**，
   并在其指定的测试号码、测试时段内进行。未经授权对任何号码或站点发起请求，可能违反
   《中华人民共和国网络安全法》《个人信息保护法》《反电信网络诈骗法》及运营商规则。
3. **禁止用于骚扰**：任何以骚扰、报复、勒索、营销轰炸为目的的使用，均违背本项目初衷，
   作者明确反对并谴责此类行为。
4. **数据与代码现状**：仓库内不含任何真实手机号，所有示例号码均为占位符；
   记录是历史实测快照，多数已失效，**不保证可用**。
5. **责任承担**：使用者应自行评估行为的合法性与后果。因使用、修改或分发本项目产生的
   任何直接或间接损失、法律责任，均由使用者自行承担，作者不承担任何责任。
6. **许可**：MIT。在遵守上述声明的前提下可自由使用、修改、分发。
