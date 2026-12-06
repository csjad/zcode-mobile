# ZCode Link

[![check](https://github.com/csjad/zcode-mobile/actions/workflows/check.yml/badge.svg)](https://github.com/csjad/zcode-mobile/actions/workflows/check.yml)
[![License: MIT](https://img.shields.io/badge/license-MIT-blue.svg)](LICENSE)
[![Python](https://img.shields.io/badge/python-3.9%2B%20%C2%B7%20%E7%BA%AF%E6%A0%87%E5%87%86%E5%BA%93-3776ab.svg)](bridge/zcode_bridge.py)
[![Android](https://img.shields.io/badge/Android-8.0%2B-3ddc84.svg)](android)
[![Release](https://img.shields.io/github/v/release/csjad/zcode-mobile?include_prereleases&sort=semver)](https://github.com/csjad/zcode-mobile/releases)

把电脑上的 ZCode 变成手机上的实时控制台：**看任务栏、看每个任务的思考/工具调用/待办，直接下发指令，改定时任务，切换模型**。

<p>
  <img src="docs/screenshots/05-任务列表.png" width="200" alt="任务列表">
  <img src="docs/screenshots/02-会话详情.png" width="200" alt="会话详情">
  <img src="docs/screenshots/06-定时任务.png" width="200" alt="定时任务">
  <img src="docs/screenshots/07-模型选择.png" width="200" alt="模型选择">
</p>

2.0 换掉了 1.x「手输 IP + 令牌」的连接方式，改成和 WorkBuddy / 豆包手机版同一套逻辑的自建版：

- **设备身份**：电脑有固定 `deviceId` 和名字，手机不用记 IP；
- **自动发现**：同一 WiFi 下 App 自动列出附近的电脑；
- **配对码**：6 位数字换一台手机专属的令牌，可单独吊销；
- **多地址回退**：记住局域网 / Tailscale / 隧道地址，换网络自动挑能通的那个；
- **原生设备管理**：右上角齿轮 → 切换电脑、重新配对、移除设备。

调研与设计细节见 `docs/01-开源调研与连接方案.md`。

---

## 一、为什么这么做

官方的两条路各有硬伤：

| 官方方案 | 实际体验 | 根本问题 |
|---|---|---|
| Remote Control（扫码） | 扫一次进一次、换手机重扫、同时只允许一个页面 | 链接本身就是临时钥匙，走云端中转；网络一抖就断 |
| Bot Channel（微信/飞书） | 只能看到"在跑/跑完了"和一两条摘要 | 消息通道天生粗粒度，看不到思考、工具调用、输出、待办 |

本项目不做远程桌面、不截屏、不改 ZCode 客户端，而是直接读 ZCode 自己写进本地 SQLite 的会话数据（`session / message / part / todo`），再以 SSE 增量推给手机。**进度是原始级的，和桌面端看到的是同一份数据。**

竞品那套"扫码连电脑"的本质是：账号身份 + 设备注册表 + 云端中转 + 会话流。自建版把账号换成设备身份，把云端换成 Tailscale/隧道，其余照搬。

---

## 二、架构

```
┌──────────────────┐   ① UDP 37020 广播发现（同 WiFi）
│  手机 App         │ ──────────────────────────────────┐
│  ZCode Link 2.0  │   ② 6 位配对码 → 设备令牌           ▼
│                  │ ◀──────────────────────────▶ ┌────────────────────┐
│                  │   ③ HTTP + SSE（Bearer/Cookie）│  ZCode Bridge      │
└──────────────────┘                               │  Python 单文件服务  │
        │                                          └──────────┬─────────┘
        │ ④ 不在同一网络：Tailscale / cloudflared / frp          │ 只读
        └─────────────────────────────────────────▶  ~/.zcode/cli/db/db.sqlite
                                                              ▲
                                                              │ 官方 CLI 下发
                                                         zcode.cjs -p "..."
```

要点：

1. **读的是 ZCode 的原始数据**：`message` 是消息，`part` 是消息里的片段（text / reasoning / tool / step-finish / todo），桌面端每写一段就落库，桥接按 `time_updated` 增量取。
2. **任务数据只读**：数据库连接是 `mode=ro` + `PRAGMA query_only=1`，手机端不会改任务内容。
3. **下发走官方 CLI**：`zcode.cjs -p "..." --cwd ... --mode yolo`。桥接会在启动时补齐 CLI 需要的 provider 配置和默认模型（改前自动备份）。
4. **默认不经过任何云**：同一 WiFi 直连 8787。需要外网时用 Tailscale 或隧道。

---

## 三、目录结构

```
ZCode-Mobile/
├─ ZCode-Mobile.apk          ← 安卓安装包（2.2.1）
├─ start-bridge.bat          ← 电脑端：双击启动桥接
├─ config.json               ← 端口、数据库、下发开关、隧道开关
├─ identity.json             ← 设备身份（deviceId / 设备名 / 6 位配对码）
├─ devices.json              ← 已配对手机及其令牌（可吊销）
├─ bridge/zcode_bridge.py    ← 桥接服务（Python 标准库，无第三方依赖）
├─ web/                      ← 控制台界面（index.html / styles.css / app.js）
├─ android/                  ← 原生壳 + 打包脚本（无需 Gradle）
├─ docs/01-开源调研与连接方案.md
├─ tools/selftest.py         ← 配对 / 令牌 / 会话 / UDP 发现 自检
├─ runtime/node.exe          ← 调用 ZCode CLI 用
└─ logs/                     ← 桥接日志、下发日志
```

---

## 四、快速开始

### 1. 电脑端

双击 `start-bridge.bat`，控制台会打印：

```
==============================================================
 ZCode Link 2.0.0
 设备名   你的电脑名
 配对码   123 456（首次运行时随机生成，以控制台输出为准）
--------------------------------------------------------------
 手机打开 App →「附近的电脑」里点这台 → 输入上面的 6 位码
--------------------------------------------------------------
 局域网   http://192.168.x.x:8787
 本机     http://127.0.0.1:8787/?k=...
 数据库   %USERPROFILE%\.zcode\cli\db\db.sqlite
==============================================================
```

首次运行会生成 `identity.json`（设备身份 + 配对码）。配对码想换：删掉 `identity.json` 重启，或在 App 里点「移除设备」后重启桥接。

> 需要放行防火墙（管理员 CMD）：
> ```bat
> netsh advfirewall firewall add rule name="ZCode Link TCP 8787" dir=in action=allow protocol=TCP localport=8787
> netsh advfirewall firewall add rule name="ZCode Link UDP 37020" dir=in action=allow protocol=UDP localport=37020
> ```

### 2. 手机端

1. 装 App：到 [Releases](https://github.com/csjad/zcode-mobile/releases) 下载最新 `ZCode-Mobile.apk`（允许未知来源）；或自己按第十一节打包。
2. 打开 App → 会自动搜索附近电脑 → 点那台电脑 → 输入 6 位配对码。
3. 之后每次打开直接进任务列表；换电脑走右上角齿轮。

发现不到电脑时：点「手动输入地址」，填控制台里打印的 `192.168.x.x:8787` 也可以。

### 3. 不在同一 WiFi

按推荐顺序：

| 方式 | 怎么做 | 适合 |
|---|---|---|
| **Tailscale**（推荐） | 电脑和手机都装、登同一账号，App 里手动填 `100.x.x.x:8787` | 长期用，免费，点对点 |
| **cloudflared** | 装 `cloudflared`，`config.json` 里 `"tunnel_enabled": true`，重启桥接，控制台会打印 `https://xxx.trycloudflare.com` | 临时用，免账号，URL 每次变 |
| **frp** | 自己有公网服务器，映射 8787 | 有服务器的人 |

**不要**在路由器上把 8787 直接映射到公网。

### 4. 官方远程（ZCode 自带，完整桌面界面）

除了上面的局域网控制台，ZCode 4.x 本身带「移动端远程控制」。APK 配对页有「官方远程」卡片，设置菜单里也有入口。

- **它是什么**：桌面端在 `zcode.z.ai` 注册 relay 设备，二维码/链接就是 `https://zcode.z.ai/remote/v4?sid=...&mid=...&name=...&app_version=...`。手机打开后是**完整的桌面工作区**（任务栏、会话、工具调用都能看，也能直接发消息）。
- **前提**：电脑上的 ZCode 正在运行，并且左下角「移动端远程控制」面板开着、显示「已就绪」；同一时间只允许一个手机页面。
- **首次要登录**：页面要求用与电脑端相同的账号登录（中国/全球 → 浏览器授权）。登录一次后 WebView 会保留 Cookie，后续直接进。
- **和局域网桥接的区别**：官方远程是 ZCode 自己的完整界面，但依赖 ZCode 的云 relay；局域网桥接不经过云，能读任务列表/下发，但界面是简化版。两条通道都保留，哪个能用用哪个。

> **2.2.1 修的关键参数**：二维码链接必须带 `app_version`，少了会被 relay 判为 `Missing or invalid Web remote control relay parameters`——页面看起来像“连接已失效”，其实是链接不完整。桥接现在从 `ZCode.exe` 的版本资源读取，读不到回退 `4.1.2`。
>
> **为什么没有自己伪造一个 ZCode 客户端连 relay**：ZCode 是 Electron + 独立 `utilityProcess` 宿主，外部进程接不进它的 `MessagePort`；手机页面的每条 RPC 最终都落到宿主里的服务，重写等于重写整个 ZCode。APK 的做法是复用官方页面和官方会话，不改 ZCode 本体、不碰授权。

---

## 五、配对与安全模型

- **配对码**：6 位数字，存在 `identity.json`。同一 IP 一分钟错 6 次锁 60 秒。
- **设备令牌**：每台手机配对后拿到独立 token（`devices.json`），App 里「移除设备」= 服务端立刻吊销。
- **鉴权**：`Authorization: Bearer <token>`、Cookie `zcm=<token>`、`?k=` 三种都认；旧的 master token 仍可用，方便浏览器调试。
- **只读**：任务数据不会被手机端改写。
- **下发开关**：`config.json` 的 `allow_send: false` 可彻底关闭手机下发。
- **暴露面**：8787 对同网段可见。带 `?k=` 的链接不要发群里。

**嫌配对麻烦？** `config.json` 里把 `require_pairing` 改成 `false`，App 里点设备直接连，完全不用输码（App 会自动识别，不再弹配对码输入框）。

代价是同一局域网内任何人都能配对你的电脑——能看到全部任务、能下发指令。**只在自家路由器下用；校园网、咖啡厅、公司网别关。**

---

## 六、界面说明

**任务首页**
- 顶部：品牌图标 + 连接状态（实时 / 重连中 / 离线）+ 齿轮（设备管理，仅 APK 内显示）
- 搜索框：按标题或工作区过滤
- 三个筛选：全部 / 运行中 / 失败
- 任务行：状态点（橙色脉冲=运行中，红=失败，灰=完成）、标题、相对时间、变更行数

**会话详情**
- 顶部 chip：工作区、状态、`+新增/-删除`；标题栏右侧只留一个连接状态圆点，长标题不被挤掉
- 「工作中 12 秒」实时计时，完成后变成「已工作 12 秒」
- 思考过程默认折叠，点开看 reasoning
- 工具调用：工具名 + 描述 + 运行状态；点开看完整输入/输出
- 待办卡片：完成/进行中/未开始，带完成度进度条
- 底部输入框：下发新指令，会生成带上下文的「接续任务」并自动跳过去

### 视觉与图标

- **图标自制**：`tools/make_icons.py` 用 Pillow 直接画出深色圆角方块 + 橙色终端提示符「`>_`」，不依赖任何第三方图形素材；生成 legacy 各密度 PNG、432px 自适应前景、原生小字形和 Web 品牌标；Android 8+ 走自适应图标，Android 13+ 额外带 monochrome（主题图标）。
- 生成脚本：`tools/make_icons.py`（依赖 Pillow）；预览图写到 `logs/icon-preview.png`（不入库）。
- 界面截图：`docs/screenshots/`（任务列表 / 会话详情 / 工具调用 / 定时 / 模型 / 设置），全部由**演示模式**生成，不含任何真实数据。
- 控制台是电脑端托管的网页：改 `web/` 下的文件**不用重打 APK**，手机上下拉刷新或重进即可；只有改 `android/` 才需要重新打包。

<p>
  <img src="docs/screenshots/05-任务列表.png" width="200" alt="任务列表">
  <img src="docs/screenshots/02-会话详情.png" width="200" alt="会话详情">
  <img src="docs/screenshots/06-定时任务.png" width="200" alt="定时任务">
  <img src="docs/screenshots/07-模型选择.png" width="200" alt="模型选择">
</p>

### 演示模式（`?demo=1`）

在控制台地址后加 `?demo=1`（例如 `http://127.0.0.1:8787/?demo=1`），前端**不请求桥接**，全部用 `web/demo-data.js` 里的虚构数据渲染真实界面。用途：

- 改样式时离线预览，不用先起桥接、不用碰真实任务；
- 重新生成脱敏截图：`node tools/screenshot.mjs <输出目录> "http://127.0.0.1:8787/?demo=1"`（需要 Node 22+ 和本机 Edge）。

改演示内容直接编辑 `web/demo-data.js`（任务名、路径、模型名都是虚构的）。

### 四个标签页（2.3）

底部标签栏（平板/横屏自动变成左侧导航栏）：

| 标签 | 能做什么 |
|---|---|
| **任务** | 原有列表 + 会话详情；右下角 **+** 新建任务（选工作区 / 模式 / 模型） |
| **定时** | 查看全部定时任务；开关启停、**立即运行**、编辑、删除；右下角 **+** 新建（cron 预设 + 实时预览下次执行时间 + 选模型） |
| **模型** | 看桌面端默认模型；点任意模型即可设为默认（带思考档位）；单独设置"手机下发时使用的模型" |
| **设置** | 设备信息、桥接版本、官方远程入口、原生连接设置、查看配对码 |

输入框右侧的模型胶囊可以随时切换"本次下发用哪个模型"；任务运行中时发送会自动**排队**，停下来后自动发出（点排队条可立即强制发送）。

### 界面设计升级（2.5）

整份 `web/styles.css` 重写为一套平面、克制的界面规范，功能与接口完全不变：

- **去掉「模板感」**：不再有渐变卡片、内高光、彩色光晕、顶部暖光和点阵背景、发光按钮、玻璃拟态。
  层级只靠「1px 细线 + 留白 + 字重」建立。
- **单一强调色**：橙色只用在主操作、当前选中、运行中状态和开关上，其余全是中性灰。
- **收敛圆角**：标签 6 / 按钮 8 / 输入 10 / 卡片 12 / 弹层 16。
- **系统字体**：去掉 Inter + Noto Sans SC 网络字体，直接用系统栈（PingFang / HarmonyOS Sans / 微软雅黑），首屏零字体加载。
- **导航**：任务筛选改成下划线标签；底部标签栏用顶部 2px 指示条代替整块高亮胶囊。
- **统计**：四个数字卡片合并成一条带分隔线的横条。
- **保留的细节**：数字等宽、顶栏吸顶、列表底部留白（悬浮 + 不再压住「删除」）、键盘焦点环、`prefers-reduced-motion` 兜底、flex 容器内文字用 `<span>` 包裹。

截图已同步更新到 `docs/screenshots/`；网页由桥接托管，**无需重打 APK**，手机下拉刷新即可看到新界面。

---

## 六·五、定时任务与模型（2.3 新增，逆向结论）

### 定时任务是怎么接上的

ZCode 桌面端的定时任务由**独立进程** `out/scheduler/index.js` 直接轮询 `~/.zcode/v2/tasks-index.sqlite` 的 `automations` 表（20 秒一次），不需要任何 IPC：

```sql
-- claimDue：到点认领
WHERE enabled = 1 AND running = 0
  AND ((retry_at IS NOT NULL AND retry_at <= now)
       OR (retry_at IS NULL AND next_run_at IS NOT NULL AND next_run_at <= now))
```

所以桥接只要**按同样的字段 INSERT 一行、并保证 `next_run_at` 是未来的时间**，桌面端调度器就会自己认领并派发。几个必须注意的点：

- **错窗保护**：`next_run_at` 比当前时间早 5 分钟以上且没派发过，调度器会记 `computer_asleep_or_app_not_running` 并重排 → 写入时必须算未来的时间。
- **全局上限 20 条**（调度器 `create()` 里 `COUNT(*) >= 20` 抛错），桥接同样校验，界面顶部显示"剩余名额"。
- **"立即运行"**：往 `automation_runs` 插一行 `trigger='manual' + dispatch_status='claimed'`，调度器的 `claimManualRuns` 最迟 20 秒内认领。
- **执行前提**：电脑开机 + ZCode 在运行；否则任务会被记为跳过。
- **写库安全**：第一次写入前用 sqlite `backup()` 做整库热备份到 `logs/tasks-index-backup-*.sqlite`；所有写入走 `BEGIN IMMEDIATE` + WAL。

已用脚本验证：桥接写入的行能被 `claimDue` / `claimManualRuns` 的原版 SQL 命中（验证脚本在 `%TEMP%\verify_claim.py`）。

### 模型是怎么接上的

- ZCode CLI（zcode 0.18.3）**没有 `--model` 参数**，`/model` 只是 TUI 斜杠命令；新建会话时读 `~/.zcode/v2/provider_config.json` 的 `config.defaultModelSelection`。
- 所以"手机选模型下发"= 下发前临时改写 `defaultModelSelection`（写前 `.zcm-bak-*` 备份、tmp + `os.replace` 原子替换），**15 秒后自动还原**，不影响桌面端。
- 模型清单来源：`provider_config.json` 的 `providerOrder` + `providerConfigRules.providerRules`（27 个 provider），模板内置模型与**思考档位**（`optionSpecs.reasoningLevel.values`）来自 `~/.zcode/v2/runtime/provider/**/zcode-builtin.json`。
- 定时任务自带 `model_selection`（`{"providerId","modelId","options":{"reasoningLevel"}}`），界面会标出"模型已不可用"的任务，点编辑重新选即可。

---

## 七、指令下发（重要说明）

### 为什么不能"原地续发"

ZCode CLI 的 `--resume` **不继承会话模型**（每个会话的模型存在 `session_entry` 的 `runtime/model_selection`，resume 分支跳过默认选择），`-p` 也没有 `--model` 参数，结果直接报 `Select a model before sending a message`。

也实测过往 `session_input` 写 `admitted` 行：桌面端只消费"当前已打开"的会话，独立 CLI 也不消费，这条路不通。

### 现在实际怎么下发

| 场景 | 行为 |
|---|---|
| 新建任务 | `POST /api/new {cwd, text}` → 在指定目录开新会话 |
| 给已有任务下发 | `POST /api/send {sessionId, text}` → **生成"接续任务"**：同工作目录 + 原任务最近对话/未完成待办 + 新指令 |

接续任务提示词：

```
这是从手机端继续之前的任务「原任务标题」（原会话 sess_xxx）。
下面是我能看到的原任务上下文，请在此基础上继续，不要从头重做：

【原任务最近对话】
[用户] ……
[助手] ……

【未完成待办】
- [pending] ……

【新的指令】
你的新指令
```

- 上下文默认最近 80 个文本片段、最多 6000 字符（`context_max_chars` 可调）。
- 新建/接续走 `new-provider / agnes-3.0-flash`（`config.json` 可改）。
- 每次下发写独立日志：`logs/new-*.log` / `logs/cont-*.log`。
- 成本提醒：接续任务会重发上下文，比原地续跑多花一点 token；不需要上下文就把 `context_max_chars` 设为 0。

---

## 八、HTTP 接口

| 方法 | 路径 | 鉴权 | 说明 |
|---|---|---|---|
| GET | `/api/health` | 否 | 健康检查（含设备名、版本） |
| GET | `/api/pair/info` | 否 | 配对前信息（设备名/局域网地址/公网地址），不含配对码 |
| POST | `/api/pair` | 配对码 | `{code, name, platform}` → `{token, id, deviceName}` |
| GET | `/api/devices` | 是 | 已配对设备列表 |
| POST | `/api/devices/revoke` | 是 | `{id}` 吊销设备 |
| POST | `/api/pair/reset` | 是 | 换一个新的 6 位配对码 |
| GET | `/api/sessions` | 是 | 任务列表（running / outcome / diff） |
| GET | `/api/session/{id}?limit=24&before=…` | 是 | 会话详情（消息 + 片段 + 待办 + 子任务） |
| GET | `/api/part/{id}` | 是 | 单条片段完整内容 |
| GET | `/api/events?session=…&since=…` | 是 | SSE：part / message / session / todos / presence |
| GET | `/api/events` | 是 | SSE：任务列表变化 |
| POST | `/api/send` | 是 | `{sessionId, text, mode?, force?, model?}` 下发（接续任务；`model` = `{providerId, modelId, reasoningLevel}`） |
| POST | `/api/new` | 是 | `{cwd, text, mode?, model?}` 新建任务 |
| GET | `/api/automations` | 是 | 定时任务列表（含 cron 文案、下次执行、模型、错误、最近运行） |
| POST | `/api/automations` | 是 | `{title, cron, prompt, workspacePath, mode, enabled, model}` 新建 |
| POST | `/api/automations/update` | 是 | `{id, ...任意字段}` 改（含启停；改 cron / 重新启用会自动重算 `next_run_at`） |
| POST | `/api/automations/delete` | 是 | `{id}` 删除（连同运行记录） |
| POST | `/api/automations/run` | 是 | `{id}` 立即运行（调度器 20 秒内认领） |
| POST | `/api/cron/preview` | 是 | `{cron}` → 中文描述 + 未来 5 次执行时间 |
| GET | `/api/models` | 是 | 供应商 + 模型 + 思考档位 + 当前默认 |
| POST | `/api/model/select` | 是 | `{providerId, modelId, reasoningLevel}` 设为桌面端默认模型 |
| GET | `/api/workspaces` | 是 | 可选工作区（项目根 + 最近打开的目录） |
| GET | `/api/remote-link` | 是 | ZCode 官方远程链接（含 `app_version`） |

局域网发现：UDP 37020，收到 `ZCM?` 回一段 JSON（`zcm:2, id, name, port, lan, publicUrl`）。

---

## 九、已知限制

1. **依赖 ZCode 的库表结构**：升级后若改了 `session/message/part` 字段，需要同步改查询。
2. **桌面端必须开着**：数据是桌面端写的，退出后手机只能看到最后状态。
3. **不能代替桌面端批准权限**：权限模式沿用桌面端设置（默认 yolo）。
4. **图片/附件只显示文件名**：`zcode-artifact://` 没有代理。
5. **不能切换工作区**：任务列表只读，新建任务只能从已存在的目录里选（项目根 + 最近打开的目录）。
6. **APK 是原生壳 + WebView 控制台**：需要 Android 7.0+；不支持 iOS。
7. **不能原地往同一个 session 追加消息**：见第七节。
8. **默认模型写进全局配置**：`~/.zcode/v2/provider_config.json` 会被补 `defaultModelSelection`（改前有 `.zcm-bak-*` 备份），也会影响桌面端新建任务的默认模型；手机单次下发用的模型是临时改写、15 秒后还原。
9. **UDP 发现怕网络隔离**：校园网/酒店 WiFi 开了客户端隔离就发现不到，只能手动填地址或 Tailscale。
10. **定时任务上限 20 条**：这是 ZCode 桌面端调度器自己的限制，不是桥接加的；超出时新建会报错。
11. **定时任务必须电脑端执行**：电脑关机或 ZCode 没开，到点的任务会被记为跳过并重排。
12. **"立即运行"没有实测触发**：写入与认领条件已用原版 SQL 验证命中，但没有真的让桌面端跑一次（避免误触发真实任务）。

---

## 十、排错

| 现象 | 排查 |
|---|---|
| App 里没有"附近的电脑" | ① 是否同一 WiFi ② 桥接是否在跑 ③ Windows 防火墙是否放行 UDP 37020 ④ 校园网可能隔离设备，改用手动地址/Tailscale |
| 配对码输对了仍失败 | 看电脑控制台的配对码是不是最新的（重启桥接不会变；改过 `identity.json` 会变） |
| 页面显示「HTTP 401」 | 令牌被吊销了（点过"移除设备"），重新配对 |
| 页面显示「拒绝连接」 | 桥接没启动，或 TCP 8787 没放行 |
| 页面显示「连接超时」 | IP 不对 / 不在同一网络 / 网络隔离 |
| 任务列表空 | `config.json` 的 `db_path` 不对；确认 `~/.zcode/cli/db/db.sqlite` 存在 |
| 有任务但详情 404 | 该 session 已被删除/归档 |
| 发送报「找不到 node」 | `runtime/node.exe` 被删了；放一个 Node 22 的 `node.exe` 进去，或改 `node_path` |
| 新建任务报 `429 / 1113 Insufficient balance` | CLI 落到了没余额的 provider。检查 `~/.zcode/v2/provider_config.json` 的 `config.defaultModelSelection` |
| 手机端状态不更新 | 看 `logs/bridge.out` 有没有异常；确认 ZCode 桌面端还开着 |
| 官方远程显示「手机连接已失效」 | 电脑端 ZCode 没开，或「移动端远程控制」面板没开/已关闭。打开面板等「已就绪」再进；2.2.1 已修 `app_version` 缺失导致的同类提示 |
| 官方远程一直停在登录页 | 用与电脑端相同的账号；先点「中国 / 全球」再点「浏览器授权登录」。WebView 已允许第三方 Cookie，仍失败可先用系统浏览器登录一次再回来 |
| iQOO / vivo（OriginOS）装不上 | 设置 → 应用 → 安装未知应用 → 允许对应的文件管理器/浏览器；安装时提示"风险应用"选继续 |
| iQOO 锁屏后收不到更新 | 设置 → 电池 → 后台耗电管理 → 把 ZCode Link 设为"允许后台高耗电"，否则息屏会断 SSE |

自检（桥接启动后跑）：

```powershell
python .\tools\selftest.py
```

会依次验证：健康检查 → 配对信息 → 错误码拒绝 → 正确配对 → Bearer 鉴权 → 会话读取 → 设备吊销 → UDP 发现。

---

## 十一、重新打包 APK

```powershell
# SDK 在默认位置（或已设 ANDROID_HOME / ANDROID_SDK_ROOT）
pwsh -NoProfile -ExecutionPolicy Bypass -File .\android\build_apk.ps1

# 装在别处就显式指定
pwsh -NoProfile -ExecutionPolicy Bypass -File .\android\build_apk.ps1 -Sdk "D:\Android\Sdk"
```

依赖：Android SDK（build-tools 35 + platform android-34）、JDK 17+。走 `aapt2 → javac → d8 → zipalign → apksigner` 全离线链路，不需要 Gradle。

- SDK 查找顺序：`-Sdk` 参数 → `ANDROID_SDK_ROOT` → `ANDROID_HOME` → `C:\Android\Sdk`
- 改版本号：`android/AndroidManifest.xml` 里的 `versionCode` / `versionName`（`aapt2` 以 manifest 为准）
- 首次构建会生成 `android/debug.keystore`（已在 `.gitignore` 里）；想用正式签名就替换成自己的 keystore
- 产物：仓库根目录的 `ZCode-Mobile.apk`（同样不入库，走 Release 分发）

> 注意用 `pwsh`（PowerShell 7）运行；Windows 自带的 PowerShell 5.1 会把脚本里的中文读成乱码导致语法错误。

### 电脑端依赖

桥接是**单个 Python 文件、纯标准库**（`http.server` / `sqlite3` / `socket`），不需要 `pip install` 任何东西。Python 3.9+ 即可。

---

## 十二、开源与安全（提交前必读）

安全边界、令牌吊销方式、漏洞报告渠道见 [SECURITY.md](SECURITY.md)。

**永远不要提交这些文件**（已在 `.gitignore` 里）：

| 文件 | 里面是什么 | 泄露后果 |
|---|---|---|
| `config.json` | 主令牌（master token） | 任何人都能读写你的 ZCode 任务、下发指令 |
| `devices.json` | 每台手机配对后的设备令牌 | 同上 |
| `identity.json` | 设备名 + 6 位配对码 | 别人可以直接配对你的电脑 |
| `tunnel.json` | cloudflared 公网地址 | 直接暴露控制台入口 |
| `logs/` | 任务库备份、会话日志、截图 | 你的真实任务、提示词、路径全在里面 |
| `android/debug.keystore` | 签名私钥 | 别人能签出「同签名」的包覆盖你的应用 |

**首次运行不需要任何配置**：没有 `config.json` 时，桥接会按 `DEFAULT_CONFIG` 生成一份，并随机生成主令牌。要改配置再参考 `config.example.json`。

**关于逆向**：本项目只读取 ZCode 落在本机的文件（`~/.zcode/v2/*.json`、`tasks-index.sqlite`）并复用 ZCode 官方远程页面，**不破解、不修改 ZCode 本体、不绕过任何授权**。`docs/01-开源调研与连接方案.md` 记录了这些机制是怎么被发现的。

**关于图标**：仓库内的图标由 `tools/make_icons.py` 用 Pillow 自绘（深色圆角方块 + 橙色提示符），不含任何第三方图形素材，可以放心公开发布。
