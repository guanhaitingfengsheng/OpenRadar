# OpenRadar v0.7.1 | 私密自动监控

在 Windows 本机管理免费开发板活动、元器件与商品价格。通过 GitHub 官方账号授权，一键将全部配置同步到 GitHub Actions；电脑关闭后每天仍可执行监控。公开仓库仅保留源码、示例配置和经过认证加密的云端结果。

## Windows 使用（推荐）

1. 打开 [Windows 构建](https://github.com/guanhaitingfengsheng/OpenRadar/actions/workflows/build-windows.yml)，选择最新成功的构建，下载 Artifacts 中的 `OpenRadar-Windows-x64` 压缩包。
2. 解压，双击 **OpenRadar.exe**。程序会打开本机浏览器面板（127.0.0.1:8765）。不需要另外安装 Python 或 GitHub CLI。初次登录可能弹出 GitHub 官方终端窗口，人机验证与授权必须由你本人完成。发行包未进行 Windows 商业代码签名。
3. 点击 **登录 GitHub**，在官方网页完成授权；本程序验证登录账号对 `guanhaitingfengsheng/OpenRadar` 的管理员权限。
4. 在 **监控配置** 设置活动搜索词、商品名称、商家商品链接、准确匹配字段、价格锚点和提醒降幅。启用需要监控的商品。
5. 在 **参数设置** 选择 **DeepSeek 一站式方案**，填写一个 DeepSeek API Key，即可使用 DeepSeek 搜索和 AI 分析；也支持原 Tavily + OpenRouter 方案或混合选择。高级设置可选 DeepSeek Flash/Pro、独立网页抓取上限（默认关闭）。如需邮件提醒，配置 SMTP 并启用邮件开关，可主动测试发送。保存本机。
6. 回到 **监控中心**，点击 **同步全部配置**，或者 **同步并立即运行**。所有配置作为一个私密 Actions Secret 更新，不修改公开仓库中的配置文件。
7. 云端任务完成后按 **同步并解密云端结果**，打开领板活动、价格追踪查看数据和趋势。也可以主动打开本地程序运行采集（本地采集不发邮件）。
8. 后续配置变化，保存后再次同步即可。暂停按钮停止后续云端搜索与邮件（不取消已运行的任务）。

## 搜索或 GitHub 连接故障

- 云端刷新优先使用已登录的 GitHub CLI Contents API 下载加密结果，失败时再走 Raw 地址；两者均失败时保留本地旧历史，绝不重置解密密钥。
- HTTP 401 表示搜索服务未接受 API Key；请使用官方 API 平台生成的密钥，并在本机保存后重新同步。Harness 账号登录凭据并非通用 API Key。
- 本机采集与云端结果分开显示；失败搜索记录会在概览和活动页面显示，成功后清除，不会把失败误判为没有活动。

## DeepSeek 月度费用预算

在参数设置里填写云端和本机的人民币月预算（分别默认 5 元与 1 元，0 代表禁止这一侧的 DeepSeek 调用）。保存搜索设置，再同步配置。费用按北京时间自然月统计；云端与本机各自记账，预算相加是该软件的估算总额度。旧版未记录的历史费用、其他应用和其他服务商不计入。

以 [DeepSeek 官方人民币价格](https://api-docs.deepseek.com/zh-cn/quick_start/pricing/) 2026-12-21 的高峰费率保守估算；直连搜索和抓取按每次 0.005 元预留，模型先按 UTF-8 字节估计输入和最大输出上限预留，再依据返回的 token 使用量结算。明确被服务端拒绝的独立搜索请求（HTTP 400/401/402/403）不计入预估支出；未知异常、超时或缺失用量保留预留成本；云端在 API 请求前将本次额度预留加密提交，失败不进行请求。预算不足时跳过 DeepSeek 请求，不影响公开商品价格采集。由于计费规则、tokenizer、账号其他使用及网络等因素，不能替代供应商账单或账户级硬限额。工作流中途被中止时保留预留额度，避免重试导致重复超支。

邮件设置提供 QQ/163/Gmail 一键填充服务器、四项完整度提示及保存反馈。SMTP 授权码保存后清空输入框属于安全设计；应查看状态是否已配置。测试失败按连接、TLS、身份认证、投递等阶段报告安全错误（不显示邮箱凭据或原始服务端回复）。

## 自动搜索与提醒

- 每日北京时间 **09:17** 定时启动；GitHub 调度可能延迟。
- 探测免费领板、试用、测评、电子元件活动；新活动需查看原网页，不保证报名仍开放、名额充足或免费。
- 价格来源必须是同型号、同币种的公开商品页，支持可读的 JSON-LD Product/Offer 数据；动态渲染、登录、地区定价、反爬或缺少可验证报价的网页可能无法采集。不会伪造价格，不绕过限制，不自动购买。价格不包含未展示的税费、运费等额外成本。
- 锚点可手工填写，或留空锁定首次有效观测；按日保留历史、计算当前最低价与锚点降幅。修改商品条件或锚点需要新 ID，避免混合历史。
- 达到设定降幅且满足可验证报价条件、新发现可能开放的活动可邮件提醒；对重复活动及持续低价去重。
- 使用 GitHub Actions 与所选服务商自身配额；搜索最多 6 条/次、8 结果/条、16 AI 候选，DeepSeek 抓取最多 6 次/任务、默认 0；DeepSeek 使用计费 API，OpenRouter 仅允许免费模型；价格最多 12 来源/次。概览显示最近一次更新的搜索请求数、抓取数、AI 请求数和 DeepSeek 返回的 Token 用量，实际费用以服务商账单为准。DeepSeek 采用官方 Search/Fetch/Chat API，未引入完整 Harness，也不切换失败的服务商。价格继续采用严格结构化公开报价验证，不把 AI 摘要当作真实报价。

## 隐私与安全

- GitHub 登录走官方 GitHub CLI 的浏览器设备授权流程；不收集 GitHub 密码或验证码。
- Windows 用当前用户 DPAPI 加密本机 API/SMTP 凭据与结果解密密钥。默认数据目录为 `%LOCALAPPDATA%\OpenRadar`。本机搜索、商品配置与解密结果是本机数据，不应共享该目录。
- **GitHub 仅接收一个 Actions Secret**：`OPENRADAR_PRIVATE_CONFIG`（包含全部监控/邮件配置和随机 Fernet 密钥）。通过官方 CLI 加密提交 Secret，密钥不作为命令行参数、不写入 Git。
- GitHub 云端运行时需要解密配置，在内存中搜索与调用邮件服务；仅将 `state/cloud.enc` 写回公开仓库，包含加密认证的活动、报价历史和邮件去重状态。不存在公开明文监控结果。公开仓库仍公开运行时间、工作流状态和密文长度；控制对仓库和工作流的写权限，恶意工作流可能读取 Secret。
- 本机加密密钥与 Windows 用户绑定；请安全备份原电脑和用户数据。新电脑无法直接读取旧 Secret 或解密历史，软件会拒绝覆盖已有云端配置以避免损坏历史。
- v0.5 私密配置、解密密钥、历史与本地目录兼容，旧配置默认继续使用 Tavily/OpenRouter。下载新版替换 EXE 即可；切换服务商后需要重新同步全部配置。v0.4 旧的多个 Secret/Variables 不再使用。
- 本机回环服务不要暴露到公网。无需部署公开网页。Linux/macOS 源码模式的本机凭据为 0600 权限文件，而非 DPAPI 加密。

## 源码运行与开发

Python 3.12，联网功能需要官方 `gh` 安装在 PATH（Windows EXE 已打包）。运行：

```shell
python -m pip install -r requirements.txt
python -m radar.local_ui
```

或双击 `start-windows.cmd`（先安装依赖）。源码版数据位于项目下的 `local_data/`，升级到 EXE 可在同一 Windows 用户下迁移到默认目录。不要提交本机数据。旧版 `local.env` 若含明文凭据，保存并确认已迁移后应删除旧明文文件。

离线测试：

```shell
python -m unittest discover -s tests -v
```

代码架构：`radar/local_ui.py` 本地控制服务；`radar/settings.py` 凭据存储；`radar/github_login.py` 官方授权与 Secret 同步；`radar/private_cloud.py` 云端加密采集；`radar/prices.py` 比价与价格历史；`radar/emailer.py` 邮件提醒；`docs/` 本机浏览器 UI；`.github/workflows/` 云端任务、测试与 Windows 打包。
