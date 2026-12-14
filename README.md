<p align="center">
  <img src="./assets/readme/hero-portfolio.webp" width="100%" alt="桌宠小聚落 — 在桌面看见 AI 的工作状态">
</p>
<p align="center"><sub>封面为 AI 绘制的功能示意，实际界面请看下方真实截图。</sub></p>

# 桌宠小聚落 · Open Bot Avatar Desktop

写文档时，WorkBuddy 可能已经停下来等你确认命令。把它连到桌面上的绿猫，收到权限请求时就能看到「等你确认」。双击宠物可切回对应应用。一组桌宠可以同时显示四个 AI 工具的活动，空闲的伙伴还会转头看向有消息的那一只。

<p align="center">
  <a href="#安装与首次连接">安装与首次连接</a> ·
  <a href="#桌面操作">桌面操作</a> ·
  <a href="#连接隐私与卸载">连接与隐私</a> ·
  <a href="#测试与兼容性">测试与兼容性</a>
</p>

## 真实界面

下面是 1.0.5 版本的界面展示（实际运行在桌面时，背景为透明并透出当前壁纸与窗口）。

![1.0.5 默认四只毛绒角色：WorkBuddy 绿猫、Claude Code 橙幽灵、Codex 紫狗、Antigravity 蓝星](docs/screenshots/desktop-colony.png)

![1.0.5 换装面板，展示四个 Agent、24 款造型、三种材质、调色板与底部悬浮控制条](docs/screenshots/02_costume_drawer.png)

## 安装与首次连接

> **系统要求与未公证说明（1.0.5 开源版）**
> - **仅支持 Apple Silicon（M1 / M2 / M3 / M4 / M5）与 macOS 13.0+**，不支持 Intel Mac。
> - 本安装包采用 **ad-hoc 签名，尚未通过 Apple 公证（Notarization）**。首次从「应用程序」打开时，若 macOS 提示“无法验证开发者”或被拦截，请前往 **系统设置 → 隐私与安全性**，向下滚动找到 OpenBotAvatar 并点击 **仍要打开**（[Apple 官方说明](https://support.apple.com/zh-cn/102445)）。
> - **请务必先拖入「应用程序」再打开**：不要在双击打开的 DMG 磁盘映像里直接运行接入。应用内置了路径保护，从 DMG、外接卷或 macOS 临时隔离路径（App Translocation）运行时只允许预览，会阻止连接、断开或卸载，以免推出映像后失效。

1. 前往 [GitHub Releases](https://github.com/manwithshit/open-bot-avatar-desktop/releases) 下载 `OpenBotAvatar-1.0.5-arm64.dmg`。双击 DMG，在安装窗口中把左侧的橘猫图标 **OpenBotAvatar** 拖入右侧的**应用程序**文件夹。等复制完成，推出磁盘映像，再从「应用程序」打开 OpenBotAvatar。终端、Xcode、Node 和 Python 都无需另装。

   ![Finder 安装窗口实拍，左侧橘猫 App 通过箭头指向右侧应用程序文件夹](docs/screenshots/05_installer.png)

2. 点击顶部菜单栏的**小爪子图标**，选择 **接入 AI 工具…**（或把鼠标移到宠物上，点悬浮控制条里的 **⚡ 接入**）。找到你本机已安装并登录的 AI 工具，点 **连接**（若检测到多个目录仅接入了一部分，可点 **补全接入**）。应用自带单实例锁，重复打开不会双开或覆盖运行状态，而是自动唤回现有桌宠。
3. 开一个新会话，让 Agent 读取一个无敏感信息的测试文件。Codex 如提示需要信任新增 Hook，请在其官方界面用 `/hooks` 核对命令后批准。
4. 回到「接入」面板。**已配置**表示挂钩已写入；**已收到 N 次**才表示本次启动收到了事件（断开前的历史计数不会伪装成当前连通）；若配置中存在 `disableAllHooks: true`、`enabled: false` 或 Codex `[features] hooks = false` / `codex_hooks = false`，面板会直接标出**已禁用**。如果一直是零，先核对面板显示的目标路径与当前会话是否一致，再重开该会话。

![接入面板分别显示四个工具的配置状态和事件计数](docs/screenshots/03_connection_panel.png)

## 桌面操作

| 想做什么 | 操作 |
| --- | --- |
| 看是谁在等你 | 看宠物脚下的 Agent 名字和头顶的气泡；双击宠物可直接把当前对应的客户端或终端应用拉到桌面最前（对最小化在程序坞的桌面 GUI 客户端支持自动还原；对通用终端保守处理以避免误开空白窗口，若已最小化会提示从程序坞点开；唤起精确到应用级，不会切换终端内部的具体标签页）。 |
| 给文档让出空间 | 把鼠标移到一只宠物上，拖「大小」滑块，整组同步缩放。右下角的缩放手柄也能横向拖动。 |
| 隐藏名字防重叠 | 点悬停控制条上的「藏名」隐藏底座名牌，鼠标悬停到单只宠物时仍会临时浮现；点「显名」恢复常驻。 |
| 移动位置 | 直接按住任意一只宠物即可跨主副屏自由拖动整组到任意边角（按宠物本体轮廓贴边，自动记住坐标并保持控制条可见）；按住 `Option` 拖动，或展开「✦ 换装」面板期间拖动宠物，可微调单只站位。 |
| 换造型 | 点控制条上的「✦ 换装」或右键任意宠物打开换装面板，从 24 款造型中任选，并切换毛绒、玻璃或扁平材质与颜色。名字对应的 Agent 保持原绑定。 |
| 切换队形 | 在悬停控制条点「聚拢」或「散开」。 |
| 找回桌宠 / 快捷入口 | 点击顶部系统菜单栏的**小爪子图标**，可一键「显示并居中桌宠」、打开「接入 AI 工具」/「换装与摆位」、刷新状态连接或退出；拔掉外接显示器时也会自动拉回当前可见屏幕。 |
| 暂时退出 | 点悬停控制条上的 ×，或在菜单栏小爪子图标里点「退出桌宠小聚落」。下次从「应用程序」启动。 |

默认绿色毛绒猫对应 WorkBuddy，橙色毛绒幽灵对应 Claude Code，紫色毛绒小狗对应 Codex，蓝色毛绒星星对应 Antigravity。支持明确提问事件的客户端会显示「等你回答」，权限请求显示「等你确认」，「本轮结束」表示收到了回合结束事件；实际审批与结果核对仍在原工具中进行。

## 连接、隐私与卸载

接入采用各工具的本机事件 Hook。接收器把输入投影为六个字段，再经本机回环连接送到桌宠：Agent、事件名、工具类别、会话标识哈希、错误标记和时间。此外，在 macOS 上接收器会通过受控白名单识别当前活跃会话的本机宿主应用 Bundle ID，经 `X-Hook-Host-Bundle` 回环请求头仅缓存在本机内存中，专用于双击宠物时唤起对应窗口——不落盘、不进入 `/state` 或 SSE 事件流、不包含聊天正文或路径。授权和检查工作结果仍在原工具中进行。

| 工具 | 默认配置文件 |
| --- | --- |
| WorkBuddy / CodeBuddy CLI | `~/.workbuddy/settings.json`（若本机检测到 `~/.codebuddy` 目录，会自动同步接入 `~/.codebuddy/settings.json`；仅装 CLI 时直接写入 `~/.codebuddy/settings.json`） |
| Claude Code | `~/.claude/settings.json`（自动识别 `$CLAUDE_CONFIG_DIR`） |
| Codex | `~/.codex/hooks.json`（自动识别 `$CODEX_HOME`） |
| Antigravity | `~/.gemini/config/hooks.json`，以及自动发现的 T3 Antigravity 配置目录 |

首次变更前，接入器会为已有的普通配置文件保留一份同目录备份，并在本机 `~/Library/Application Support/OpenBotAvatar/managed-targets.json` 记录已接入路径（仅含本机路径，不含聊天内容），防止切换自定义配置目录后遗留失效 Hook。断开单个工具、首次创建缺失配置目录或点「全部卸载」时均会触发独立二次确认（支持取消、按 `Esc`、切走焦点或超时自动撤回，写入前复核目标路径及软链接指向，失败时自动回滚）。要移除全部接入，点「全部卸载」并确认，再退出 App、将 App 移至废纸篓。旧配置备份由用户自行保留。更多边界与恢复说明见[发布检查与操作说明](docs/release-check.md)。

## 从源码构建

在 Apple Silicon Mac 上准备 macOS SDK、Swift 编译器、Node（本次验证用 22.22.2）、npm 和 uv（含 uvx，用于生成 Finder 磁盘映像）。仓库包含前端源码与固定版本的上游渲染器；构建时下载带 SHA-256 校验的 ARM64 Python 运行时。

```sh
npm ci
npm run fetch:runtime
bash scripts/package-dmg.sh
```

普通构建输出位于 `build/out/`。如需在本机跑完整回归并生成独立候选包，完成前两步后运行 `npm run check:release`，结果位于 `build/candidates/<本次运行目录>/`。本仓库桌面版代码遵循 [MIT 协议](LICENSE)；渲染器与角色定义源自 [Dominik Scholz 的 open-bot-avatar](https://github.com/DominikScholz/open-bot-avatar/tree/e10afe49d46da8ffcc6545f5d6e8ba1de4ea8c5d)，遵循 [上游 MIT 许可](licenses/UPSTREAM-MIT-LICENSE)；随包独立 Python 运行时及相关静态/内置组件（CPython 3.12.12、OpenSSL 3.5.4、SQLite 3.50.4、Expat 2.6.3、libffi、bzip2、XZ/liblzma、mpdecimal 4.0.0、libuuid、HACL*、Lucent `dtoa` 及 CPython 纳入组件声明；zlib 动态链接至 macOS 系统库）的完整许可正文见 [CPYTHON-PSF-LICENSE.txt](licenses/CPYTHON-PSF-LICENSE.txt) 与 [THIRD-PARTY-NOTICES.txt](licenses/THIRD-PARTY-NOTICES.txt)。

## 测试与兼容性

### 1.0.5 正式版打包与验证

1.0.5 Apple Silicon 正式版（`OpenBotAvatar-1.0.5-arm64.dmg`，SHA-256 `9404db620f5bec130aab62214fc8a2d17bcc3577a6e0f65de155da6f2ebe7e0c`）在 Apple M5（macOS 26.5）上完成完整自动化流水线、打包件核验与本机实测（详见 [1.0.5 验证记录](docs/evidence/release-1.0.5-verification.json)、[1.0.5 流水线明细](docs/evidence/release-1.0.5-rc.1-verification.json) 与 [发布检查说明](docs/release-check.md)）：

- **自动化回归流水线（341/341 通过）**：
  - Python 业务与异常安全回归 **100/100**（使用随包 Python 3.12.12 解释器实跑，覆盖全量预检与失败回滚、跨环境自定义路径追踪、符号链接目标切换防护、`AskUserQuestion` 提问态识别、断开后忽略迟到事件、DMG/外接卷读写拦截、宿主白名单与许可原文校验）；
  - 前端交互与防误操作回归 **17/17**（独立二次确认、超时/失焦取消、轮询不覆盖新状态）；
  - 上游渲染引擎测试 **220/220**；
  - macOS 原生故障注入测试 **4/4**（白屏、桥接提前退出、重复启动与自检失败拦截）。
- **打包件独立验证**：从只读 DMG 复制到含空格路径、推出映像后通过 `hdiutil verify`、`codesign --verify --deep --strict`、包内 5 份许可逐字节一致、9 步离屏 WebKit 面板与确认流验证、四路模拟 Hook 端到端与跨三次启动自定义路径验证，以及隔离 `--self-check`（四角色 Apple GPU WebGL2 绘制共 640 次调用、中位帧耗时 17ms / p95 18ms）。
- **本机真实客户端实测（2026-12-14，M5）**：覆盖安装 1.0.5 至 `/Applications/OpenBotAvatar.app`，验证 WorkBuddy 与 Antigravity 多目录「补全接入」仅补写缺失路径并完整保留既有配置与第三方 Hook；实测 WorkBuddy（真实对话与本轮结束）、Codex 与 Antigravity 均实时收到事件。
- **未验收与已知限制**：安装包为 ad-hoc 签名，尚未通过 Apple 公证；Intel Mac 不支持；全新无开发环境的 macOS 系统与全量多屏/全屏组合尚未逐项人工覆验。

### 历史版本实测记录（1.0.1 – 1.0.4）

- **1.0.4 打包件与回归验收**（SHA-256 `e18b1977db686cc80b312b93ad06615bc1d2ed030085f5c235e3d323baa8c6a5`）：69/69 Python 回归、隔离 `--self-check` 与离屏 WKWebView 缩放/贴边/抽屉回归，见 [1.0.4 验证记录](docs/evidence/release-1.0.4-verification.json)。

- **1.0.3 Antigravity Hook 中立性验收**：验证 `PreToolUse` / `PostToolUse` / `Stop` 空标准输出退出码 0 不会破坏或绕过宿主权限审批，见 [Antigravity Hook 中立性记录](docs/evidence/antigravity-hook-neutrality.json)。
- **1.0.1 安装件与四个真实 CLI 入口实测**（SHA-256 `f6f83dc5144dff4d9a6f9e278b6d425c6f9ad70339cb37704293c1ea5e978aa2`）：在 M5 上实测推出映像后独立运行、换装面板点击与四路真实 CLI 读取随机测试文件并收到对应事件，见 [1.0.1 安装记录](docs/evidence/independent-install.json) 与 [1.0.1 CLI 实测记录](docs/evidence/released-cli-tests.json)。

| 工具 | 1.0.1 实际入口 | 本次收到的事件数 |
| --- | --- | ---: |
| WorkBuddy | 内置 codebuddy，临时 settings | 5 |
| Claude Code | CLI，临时 settings | 6 |
| Codex | CLI，独立测试配置，按 Hook 定义审核后运行 | 6 |
| Antigravity | agy CLI，临时项目的 `.agents/hooks.json` | 6 |

事件数取决于任务和客户端。安装包采用 ad-hoc 签名，首次启动可能受到 Gatekeeper 限制。[Antigravity 官方 Hook 配置](https://antigravity.google/docs/cli-settings)
