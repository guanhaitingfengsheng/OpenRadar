# OpenRadar · 硬件活动雷达

一个轻量、可配置、优先零成本的信息监控工具，默认搜索国内免费开发板、芯片样品、评估板、测评赠送和元器件免单活动。

**当前版本：v0.4（MVP）**。无虚构活动或商品报价。配置搜索 API 或启用实际商品后，运行工作流生成相应数据。

## 功能

- Tavily 基础搜索；可修改 JSON 关键词和监控主题。
- 可选 OpenRouter 免费模型：提取硬件、领取方式、申请截止日期、条件和证据。
- 对 URL 去重、过期日期过滤、三天复查、历史目录保存；搜索全部失败时保留旧目录。
- GitHub Actions 每天北京时间 09:17 自动运行，也支持手动触发。
- 本地监控中心（Windows 双击启动），可主动同步云端目录、手动本地运行、编辑本地价格配置。
- 可视化 API 与 SMTP 参数设置，Windows DPAPI 加密保存、密码掩码、手动测试邮件及显式 GitHub Secrets 同步。
- 静态活动面板，支持关键词、状态、优先级、领取方式筛选。
- 可选 SMTP 邮件摘要：新活动及达到降价阈值时发送，按活动 ID 与价格阈值跨越去重。
- 商品比价与价格锚点追踪：同型号同币种跨商家报价、日历史、趋势图、降幅提醒。
- 可选 Telegram 通知：仅发送有明确截止日期的新发现候选，失败下次尝试。
- Python 标准库实现，无第三方 Python 依赖。

## 快速部署（GitHub 公共仓库）

1. 在个人 GitHub 建立公开仓库，将本项目的全部文件（包括隐藏目录 `.github/`）放入默认分支。不要将真实密钥提交到仓库。
2. 申请搜索 API Key：[Tavily](https://app.tavily.com/)。搜索是必需的。
3. 可选：申请免费模型 API Key：[OpenRouter](https://openrouter.ai/keys)。默认使用 `openrouter/free`；未配置时系统仅显示关键词候选。
4. 推荐在本地 **参数设置** 填写、保存，再通过已登录的 GitHub CLI 同步。也可在仓库 **Settings → Secrets and variables → Actions → Secrets → New repository secret** 手工填写：

| Secret | 必需 | 用途 |
|---|---|---|
| `TAVILY_API_KEY` | 是 | 搜索活动 |
| `OPENROUTER_API_KEY` | 否 | 免费模型结构化分析 |
| `TELEGRAM_BOT_TOKEN` | 否 | 发送 Telegram 私人通知 |
| `TELEGRAM_CHAT_ID` | 否 | 接收通知的聊天 ID |

5. 在 **Actions → OpenRadar daily search → Run workflow**，选择默认分支，然后运行。成功后查看 `docs/catalog.json` 和 `docs/prices.json`；失败时查看 Actions 日志，避免复制或分享密钥。没有 Tavily Key 时，仅跳过活动搜索，不影响价格模块。
6. 可选：启用网页：**Settings → Pages → Build and deployment → Source → GitHub Actions**。在 **Settings → Secrets and variables → Actions → Variables** 新建变量 `ENABLE_PAGES`，值为 `true`，再次手动执行搜索工作流。部署成功后，在 Pages 设置或 workflow 的 deploy 步骤查看实际 URL。通常为 `https://<username>.github.io/<repo>/`，以 GitHub 显示为准。
7. 工作流默认在默认分支运行；若提交 catalog 的步骤权限不足，请检查仓库的 Actions 策略和分支保护规则是否允许工作流的 `GITHUB_TOKEN` 写入该分支。不要关闭保护规则来迁就本项目；可另行调整保存方式。

**注意：** 公共仓库中的源码、配置关键词、跟踪商品链接、锚点、报价历史、邮件去重记录（不含邮箱地址）及生成的目录和 Pages 均公开。不要将个人信息、私人搜索内容或任何敏感数据写入公开配置或活动目录。是否能免费运行取决于第三方服务的实时配额及账号设置；本项目不会购买额度，也不会自动切换付费模型。

## 查询预算

默认每天 6 个基础搜索请求（每个最多 8 条搜索结果），单日最多 16 条 AI 候选，4 条一组，因此最多 4 个 AI 请求。每月按 31 天估算上限：186 次搜索请求、124 次 AI 请求（不计手动执行）。这是**请求数量上限，不是对免费额度的承诺**；查看供应商控制台确认实时剩余额度及地区限制。遇到 HTTP 429 不反复重试，不购买额度。

默认使用 `openrouter/free`。如果希望指定免费模型，可在 Actions Variables 中添加 `OPENROUTER_MODEL`（模型名称以 `:free` 结尾）；程序拒绝非免费路由。GitHub 托管标准运行器、公开仓库的计费和滞后规则以 GitHub 当前文档为准。

- [Tavily 搜索文档](https://docs.tavily.com/documentation/best-practices/best-practices-search)
- [OpenRouter API](https://openrouter.ai/docs/faq)
- [GitHub Actions 计费](https://docs.github.com/en/billing/concepts/product-billing/github-actions)
- [GitHub Actions 定时事件规则](https://docs.github.com/en/actions/reference/workflows-and-actions/events-that-trigger-workflows#schedule)

## Windows 本地界面

**不需要安装 Node.js、数据库或前端框架。** 需要 Python 3.12（推荐）。默认北京时间在缺少系统时区数据库时以现代 UTC+8 处理。

1. 从仓库 Code → Download ZIP 下载并解压，或者 `git clone https://github.com/guanhaitingfengsheng/OpenRadar.git`。
2. 双击 `start-windows.cmd`（或终端运行 `python -X utf8 -m radar.local_ui`）。macOS/Linux 可用 `bash start-local.sh`。
3. 程序自动打开 http://127.0.0.1:8765/ 。若端口被占用，使用 `python -X utf8 -m radar.local_ui --port 8766`。
4. 点击 **同步云端数据**，即可浏览仓库中的公开活动目录与价格历史，无需本地 API 密钥。云端目录首次搜索前为空是正常的。
5. 若想手动采集，先打开 **参数设置** 填写 Tavily Key 与可选 OpenRouter Key，再点击 **立即本地采集**。价格采集不需要 API Key。旧版 `local_data/local.env` 仍支持读取，但推荐使用可视化设置。
6. 在监控中心展开 **编辑本地价格追踪配置**，按实际商品修改 JSON，保存后运行。云端和本地为独立目录、锚点与配置；云端商品追踪需要另行编辑仓库的 `config/prices.json`。
7. 关闭本地运行窗口即停止本地服务；GitHub Actions 自动任务继续执行。手动本地采集默认不发邮件或 Telegram，避免与云端重复通知。

本地服务绑定 127.0.0.1，不对外开放；写操作检查本机 Origin 和临时令牌。不要通过路由器或公网转发本地端口。所有本地配置及目录存于 Git 忽略的 `local_data/`。本地界面的同步目标为本仓库公共 main 分支。公共网页不支持本地写操作。

## 可视化参数设置与同步 GitHub

打开本地软件后，点击顶部导航 **参数设置**。搜索设置和邮件设置分区，分别保存、分别同步。所有字段均可在本地填写和修改：

- 搜索：Tavily API Key、OpenRouter API Key、免费模型。
- 邮件：SMTP 主机、登录账号、授权码/应用密码、收件地址、可选发件地址、加密方式与端口、云端邮件开关、是否推送待核实活动。
- 已保存的 API Key 与 SMTP 授权凭据不回显原值；空白密码框表示保持旧值，只有勾选“清空本机密钥”才清除本地值。
- Windows 通过当前用户的 DPAPI 加密保存 `local_data/settings.local.json`。非 Windows 系统使用权限 0600 的本地文件（**不是加密存储**）。该目录已被 Git 忽略；不应共享或复制到公开仓库。旧版 local.env 如曾存放明文，请在确认迁移后自行清理。
- “保存本机设置”只更改本机，并供本地采集使用，不会更改 GitHub；“发送测试邮件”需要主动确认，会实际向填写的收件邮箱发送测试邮件。

### 首次启用本地 → GitHub 同步

本地界面需要本机的 GitHub CLI 来写入仓库 Secrets。安装一次并通过浏览器登录（遵循 GitHub 的正常身份验证），之后可以在面板点击“同步”：

```powershell
winget install --id GitHub.cli -e
gh auth login --hostname github.com --web
```

安装后可能需要重新打开终端/软件以更新 PATH。CLI 官方文档：[登录](https://cli.github.com/manual/gh_auth_login)、[Secrets](https://cli.github.com/manual/gh_secret_set)、[Variables](https://cli.github.com/manual/gh_variable_set)。

点击“同步搜索设置到 GitHub”或“同步邮件设置到 GitHub”，确认后由 CLI 通过标准输入接收密钥、写入固定仓库 `github.com/guanhaitingfengsheng/OpenRadar` 的 Actions Secrets，不将秘钥暴露为命令行参数，不提交配置文件，也不显示 GitHub CLI 可能包含敏感内容的输出。

同步搜索不会修改邮件。同步邮件先关闭 ENABLE_EMAIL，再更新 SMTP Secrets 和非密钥 Variables，最后按本地开关恢复；同步失败后保持关闭并提示已完成的字段，请修复权限/连接后重试。未填写的 API Key 不删除云端已有 Secrets（清空本地不等于删除云端；如需撤销云端密钥请在 GitHub Secrets 页面删除）。本地不读取 GitHub Secrets 原值，也不会自动双向同步，GitHub 原有密钥如需修改应重新填入本机。SMTP_FROM 为空时同步使用发件账号作为发件地址。

## 云端邮件提醒

GitHub Actions 默认每天北京时间 09:17 搜索及采集。配置邮件后，电脑关机也能收到通知。**不必使用第三方大模型发送邮件。**

推荐使用上一节的本地设置和一键同步，或在 [仓库 Actions Secrets](https://github.com/guanhaitingfengsheng/OpenRadar/settings/secrets/actions) 手动添加以下 Secrets。邮箱服务商须已允许 SMTP 并提供适用的 SMTP 授权凭据；使用服务商后台或官方说明取得授权码/应用密码，不能把邮箱密码贴到聊天、代码或公开配置中。

| Secret | 含义 |
|---|---|
| `SMTP_HOST` | 邮箱服务商官方 SMTP 主机 |
| `SMTP_USERNAME` | SMTP 登录邮箱/账号 |
| `SMTP_PASSWORD` | SMTP 授权码、应用密码等服务商支持的凭据 |
| `SMTP_TO` | 接收提醒的邮箱，一个地址 |
| `SMTP_FROM` | 可选发件人地址，默认使用登录邮箱 |

在同一页面的 **Variables** 添加：

| Variable | 值 |
|---|---|
| `ENABLE_EMAIL` | `true`（只在完成配置后启用） |
| `SMTP_SECURITY` | `ssl`（默认，端口 465），或 `starttls`（端口 587） |
| `SMTP_PORT` | `465` 或 `587`，与上项一致 |
| `EMAIL_INCLUDE_UNVERIFIED` | 可选 `true`；默认只推送“可能开放”的活动 |

随后选择 **Actions → OpenRadar daily search → Run workflow** 手动验证。无新活动和无降价提醒时不会发送邮件，日志显示 0 条。如果 SMTP 无法从 GitHub 托管运行器连接或邮箱服务商拒绝登录，查看步骤的无敏感信息错误；不能保证每种邮箱账号都支持外部运行器 SMTP。

默认商品降价阈值为锚点的 10%，每个产品可设置不同阈值。商品需启用且 `alert_enabled` 为 true。首次达到阈值会发送，再次回升后跌破会重新提醒；持续低价或采集失败不重复发。活动按 ID 去重，过期或不明确活动默认不发。邮件仅基于当次成功刷新，并用 `state/email.json` 保存去重状态，不存储邮箱地址。SMTP 确认接受后才标记已发；若发送成功但 GitHub 提交失败，次日可能重复。

## 命令行本地运行

要求 Python 3.12。以下命令用于开发调试或直接运行采集脚本，不是本地面板的必需步骤。

Linux/macOS：

```bash
# 从终端隐藏输入密钥，不要把密钥写入脚本或 git。
read -rs -p "Tavily API key: " TAVILY_API_KEY; echo
export TAVILY_API_KEY
read -rs -p "OpenRouter API key (optional): " OPENROUTER_API_KEY; echo
export OPENROUTER_API_KEY
python -m unittest discover -s tests -v
python -m radar.main
python -m radar.prices
python -m http.server 8000 --directory docs
```

打开 `http://localhost:8000`。.env.example 仅为环境变量名称参考，程序不读取 .env 文件。

## 商品比价与价格锚点

价格模块独立于 Tavily 和 OpenRouter，不调用大模型、不额外消耗搜索 API 配额。配置入口是 [config/prices.json](config/prices.json)。首次安装自带一个**禁用的示例**，不会访问示例站点或制造历史。

### 添加商品

1. 找到同一型号、规格、状态的公开商品详情页，确认允许自动读取，并采用可直接访问的最终 HTTPS 链接。
2. 编辑 `config/prices.json`，复制示例对象、更换 ID 和名称，将 `enabled` 设为 `true`；填写币种、锚点、一个或多个商家链接及该页商品 JSON-LD 中的精确标识。
3. `match_field` 支持 sku、mpn、gtin/gtin8/gtin12/gtin13/gtin14、name，`match_value` 必须与网页的 Product 标识完全一致（忽略大小写和首尾空白）。不同商家各自填实际标识，手动确保它们确实是同一规格。建议使用厂商型号或 GTIN。
4. 在 Actions 手动运行一次。之后与领板任务共同在每天北京时间 09:17 执行。网页入口为 `price.html`，可从主页导航进入。

字段说明：

| 字段 | 示例 | 含义 |
|---|---|---|
| name | STM32 开发板（具体型号） | 追踪商品名 |
| currency | CNY / USD / JPY | 必须和每家报价一致；不自动汇率折算 |
| anchor_price | "200.00" 或 null | 固定价格锚点；null 则锁定首次有效最低报价 |
| alert_drop_percent | "10" | 低于锚点的百分比阈值 |
| alert_enabled | false | true 且对应邮件/Telegram 已配置才发送价格提醒 |
| sources | 1–多个实际公开商品页 | 跨商家报价 |
| source.id / match_field / match_value | seller-a / mpn / 具体型号 | 每个来源的唯一标识及准确商品匹配 |

以上 200 元、10% 只是配置演示，并非实测报价。锚点一旦建立不会随最新最低价下降而移动。同一追踪 ID 绑定商品标识、来源、币种和锚点设定；如需改变锚点或换商品/来源，创建新的 ID，原历史保留但不与新条件混合。

### 价格指标及提醒

- 本次最低有效报价：仅从**本次**成功读取、明确有货、合法币种、精确匹配商品标识的单一 Offer 中取最低。
- 相对锚点涨跌幅 = (本次最低有效报价 − 锚点) / 锚点 × 100%。
- 价格变化图：多商家曲线、固定锚点虚线，按日记录。近 30/90/365 天历史可筛选并展开表格；保存期低价和高价从留存有效记录计算。
- 锚点降幅阈值第一次达到时可推送 邮件或 Telegram；保持低价时不重复推送，回升再跌破时重触发。没有有效报价不算降价，不清空固定锚点。
- 一天一次记录，手动重跑更新当日报价；本日全失败不抹去当日早先有效历史，本次状态仍标为无有效报价。默认保留 365 天（可设 30–730 天）。
- 每次最多 12 个商家来源；robots.txt 查询不消耗搜索 API。未启用或无商品时不进行价格网络请求。

### 实际支持边界

首版从商品详情页公开的 [Product / Offer JSON-LD](https://developers.google.com/search/docs/appearance/structured-data/product-snippet) 提取报价。接受明确有货、价格有效的同币种 Offer；拒绝聚合价格范围、无库存、已过期、显式二手或会员专属、数量阶梯以及多价歧义。只访问符合 robots.txt 的公共 HTTPS 页面；不登录，不规避验证码或反爬措施，不执行网站脚本，不自动购买。页面不提供兼容结构化数据时会显示读取失败，而不是伪造价格。

不能保证京东、淘宝、拼多多、电商 App 或需要登录的零售网站可用；某些商家需要接入官方商品 API 或授权数据源才能支持。页面结构化价格也可能滞后或不含配送、税费及优惠券，最终以商家结算价为准。初版不主动全网找每件商品的商家，也不提供跨币种换算。GitHub 配置中文件和价格历史是公开的，请只使用可公开的无身份信息链接。

## 更改主题或频率

修改 `config/tasks.json`：六个默认查询覆盖 STM32/车规 MCU、评估板、CAN FD、硬禾/得捷、电子工程世界、EEPW、与非网等。添加主题时注意同步调整 max_queries（默认只运行前六条）；按需修改关键词与预算。首版为硬件垂直监控，非硬件主题需要修改规则和 AI 提示词。搜索引擎覆盖并不等于逐站爬取。

修改 `.github/workflows/radar.yml` 中的 cron 频率。GitHub 调度可能延迟，公开仓库连续 60 天无活动会自动禁用计划任务。每天 09:17 是本项目默认选择，而非实时闹钟。

## 如何理解结果

- **可能开放**：AI 从搜索摘要提取到免费活动证据及尚未过期的明确申请截止日期，且日期通过规则检查。此状态并非确认当前实际有名额，也不等于已核实主办方原文。
- **待核实**：关键词候选、AI 失败、证据不足或无法确定截止日期。请点击来源核实。
- 结果仅用于发现活动，不自动提交申请、不下单、不购买、不保存账户或联系方式。
- 只搜索公开可索引的数据；登录墙、微信公众号、微信群、反爬站点、未被索引的页面不保证覆盖。
- AI 提取偶尔会误判；本项目强制检查证据摘录和完整年份的申请截止日期，但不能完全判断上下文或名额。
- 当前 URL 级去重无法完全识别跨站转载。同源活动若没有明确截止日期仍保留为待核实候选，历史最长保留约 120 天。
- 可选 Telegram 推送不发待核实候选，不保证 exactly-once（如果通知后 Git push 失败，后续可能重复）。

## 目录

```
OpenRadar/
├── config/                   # tasks.json 搜索设置；prices.json 价格设置
├── start-windows.cmd         # Windows 本地面板
├── start-local.sh            # macOS/Linux 启动
├── radar/
│   ├── local_ui.py           # 回环本地 HTTP 控制中心
│   ├── emailer.py            # SMTP 邮件摘要
│   ├── main.py               # 调度、状态合并、推送
│   ├── core.py               # URL 去重、证据和日期检查
│   ├── providers.py          # 搜索、模型及 Telegram 客户端
│   └── prices.py             # 公开报价解析、价格锚点和日历史
├── docs/                     # 独立静态活动面板与公开目录
├── tests/                    # 搜索和比价的离线模拟测试
├── .github/workflows/       # 定时运行、测试、可选 Pages 部署
└── README.md
```

## 测试

`python -m unittest discover -s tests -v` 使用模拟的 API 结果验证去重、日期证据、过期、预算及失败保护。离线测试不消耗实际 API 配额，真实联网运行必须在配置密钥后验收。

本项目不包含用户的密钥、真实活动假数据或私人资料。
