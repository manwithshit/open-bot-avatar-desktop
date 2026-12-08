<p align="center">
  <img src="./assets/readme/hero-portfolio.webp" width="100%" alt="桌宠小聚落 — 在桌面看见 AI 的工作状态">
</p>
<p align="center"><sub>封面为 AI 绘制的功能示意，实际界面请看下方真实截图。</sub></p>

# 桌宠小聚落 · Open Bot Avatar Desktop

写文档时，WorkBuddy 可能已经停下来等你确认命令。把它连到桌面上的绿猫，等头顶冒出「等你确认」再双击切回原窗口。一组桌宠可以同时显示四个 AI 工具的活动，空闲的伙伴还会转头看向有消息的那一只。

<p align="center">
  <a href="#安装与首次连接">安装与首次连接</a> ·
  <a href="#桌面操作">桌面操作</a> ·
  <a href="#连接隐私与卸载">连接与隐私</a> ·
  <a href="#测试与兼容性">测试与兼容性</a>
</p>

## 真实界面

下面是 M5 上的实际窗口。透明区会透出使用者当前的桌面。

![从已推出磁盘映像的安装副本启动，四只角色在一个透明窗口中](docs/screenshots/desktop-colony.png)

![安装包内的换装面板，展示四个 Agent、造型列表、三种材质和调色板](docs/screenshots/02_costume_drawer.png)

## 安装与首次连接

> **系统要求与未公证说明（1.0.4 开源 / 私测版）**
> - **仅支持 Apple Silicon（M1 / M2 / M3 / M4 / M5）与 macOS 13.0+**，不支持 Intel Mac。
> - 本安装包采用 **ad-hoc 签名，尚未通过 Apple 公证（Notarization）**。首次从「应用程序」打开时，若 macOS 提示“无法验证开发者”或被拦截，请前往 **系统设置 → 隐私与安全性**，向下滚动找到 OpenBotAvatar 并点击 **仍要打开**（[Apple 官方说明](https://support.apple.com/zh-cn/102445)）。
> - **请务必先拖入「应用程序」再打开**：不要在双击打开的 DMG 磁盘映像里直接运行接入。应用内置了路径保护，从 DMG 或 macOS 临时隔离路径（App Translocation）运行时只允许预览，会阻止写入持久化 Hook，以免推出映像后失效。

1. 获取 `OpenBotAvatar-1.0.4-arm64-private.dmg`。双击 DMG，在安装窗口中把左侧的橘猫图标 **OpenBotAvatar** 拖入右侧的**应用程序**文件夹。等复制完成，推出磁盘映像，再从「应用程序」打开 OpenBotAvatar。终端、Xcode、Node 和 Python 都无需另装。

   ![Finder 安装窗口实拍，左侧橘猫 App 通过箭头指向右侧应用程序文件夹](docs/screenshots/05_installer.png)

2. 点击顶部菜单栏的**小爪子图标**，选择 **接入 AI 工具…**（或把鼠标移到宠物上，点悬浮控制条里的 **⚡ 接入**）。找到你本机已安装并登录的 AI 工具，点 **连接**。应用自带单实例锁，重复打开不会双开或覆盖运行状态，而是自动唤回现有桌宠。
3. 开一个新会话，让 Agent 读取一个无敏感信息的测试文件。Codex 如提示需要信任新增 Hook，请在其官方界面用 `/hooks` 核对命令后批准。
4. 回到「接入」面板。**已配置**表示挂钩已写入；**已收到 N 次**才表示本次启动收到了事件；若配置中存在 `disableAllHooks: true`、`enabled: false` 或 Codex `[features] hooks = false` / `codex_hooks = false`，面板会直接标出**已禁用**。如果一直是零，先核对面板显示的目标路径与当前会话是否一致，再重开该会话。

![接入面板分别显示四个工具的配置状态和事件计数](docs/screenshots/03_connection_panel.png)

## 桌面操作

| 想做什么 | 操作 |
| --- | --- |
| 看是谁在等你 | 看宠物脚下的 Agent 名字和头顶的气泡；双击宠物可直接把当前对应的客户端或终端应用拉到桌面最前（唤起精确到应用级，不会切换终端内部的具体标签页）。 |
| 给文档让出空间 | 把鼠标移到一只宠物上，拖「大小」滑块，整组同步缩放。右下角的缩放手柄也能横向拖动。 |
| 隐藏名字防重叠 | 点悬停控制条上的「藏名」隐藏底座名牌，鼠标悬停到单只宠物时仍会临时浮现；点「显名」恢复常驻。 |
| 移动位置 | 直接按住任意一只宠物即可跨主副屏自由拖动整组到任意边角（按宠物本体轮廓贴边，自动记住坐标并保持控制条可见）；按住 `Option` 拖动，或展开「✦ 换装」面板期间拖动宠物，可微调单只站位。 |
| 换造型 | 点控制条上的「✦ 换装」或右键任意宠物打开换装面板，从 24 款造型中任选，并切换毛绒、玻璃或扁平材质与颜色。名字对应的 Agent 保持原绑定。 |
| 切换队形 | 在悬停控制条点「聚拢」或「散开」。 |
| 找回桌宠 / 快捷入口 | 点击顶部系统菜单栏的**小爪子图标**，可一键「显示并居中桌宠」、打开「接入 AI 工具」/「换装与摆位」、刷新状态连接或退出；拔掉外接显示器时也会自动拉回当前可见屏幕。 |
| 暂时退出 | 点悬停控制条上的 ×，或在菜单栏小爪子图标里点「退出桌宠小聚落」。下次从「应用程序」启动。 |

默认绿色毛绒猫对应 WorkBuddy，橙色毛绒幽灵对应 Claude Code，紫色毛绒小狗对应 Codex，蓝色毛绒星星对应 Antigravity。「本轮结束」表示收到了回合结束事件，工作结果仍需回到对应工具确认。

## 连接、隐私与卸载

接入采用各工具的本机事件 Hook。接收器把输入投影为六个字段，再经本机回环连接送到桌宠：Agent、事件名、工具类别、会话标识哈希、错误标记和时间。此外，在 macOS 上接收器会通过受控白名单识别当前活跃会话的本机宿主应用 Bundle ID，经 `X-Hook-Host-Bundle` 回环请求头仅缓存在本机内存中，专用于双击宠物时唤起对应窗口——不落盘、不进入 `/state` 或 SSE 事件流、不包含聊天正文或路径。授权和检查工作结果仍在原工具中进行。

| 工具 | 默认配置文件 |
| --- | --- |
| WorkBuddy / CodeBuddy CLI | `~/.workbuddy/settings.json`（若本机检测到 `~/.codebuddy` 目录，会自动同步接入 `~/.codebuddy/settings.json`；仅装 CLI 时直接写入 `~/.codebuddy/settings.json`） |
| Claude Code | `~/.claude/settings.json`（自动识别 `$CLAUDE_CONFIG_DIR`） |
| Codex | `~/.codex/hooks.json`（自动识别 `$CODEX_HOME`） |
| Antigravity | `~/.gemini/config/hooks.json`，以及自动发现的 T3 Antigravity 配置目录 |

首次变更前，接入器会为已有的普通配置文件保留一份同目录备份。只想暂停一个工具，点它旁边的「断开」。要移除全部接入，点「全部卸载」并再次确认，再退出 App、将 App 移至废纸篓。旧配置备份由用户自行保留。

## 从源码构建

在 Apple Silicon Mac 上准备 macOS SDK、Swift 编译器、Node、npm 和 uv（含 uvx，用于生成 Finder 磁盘映像）。仓库包含前端源码与固定版本的上游渲染器；构建时下载带 SHA-256 校验的 ARM64 Python 运行时。

```sh
npm ci
npm run fetch:runtime
bash scripts/package-dmg.sh
```

输出位于 `build/out/`。本仓库桌面版代码遵循 [MIT 协议](LICENSE)；渲染器与角色定义源自 [Dominik Scholz 的 open-bot-avatar](https://github.com/DominikScholz/open-bot-avatar/tree/e10afe49d46da8ffcc6545f5d6e8ba1de4ea8c5d)，遵循 [上游 MIT 许可](licenses/UPSTREAM-MIT-LICENSE)；随包独立 Python 运行时及相关静态库（CPython、OpenSSL 3.5.4、SQLite、zlib、Expat、libffi、bzip2、XZ）的完整许可正文见 [CPYTHON-PSF-LICENSE.txt](licenses/CPYTHON-PSF-LICENSE.txt) 与 [THIRD-PARTY-NOTICES.txt](licenses/THIRD-PARTY-NOTICES.txt)。

## 测试与兼容性

1.0.4 Apple Silicon 版本在 Apple M5 上实测并经过独立复核：从只读 DMG 复制到含空格的目录、推出映像后通过随包运行时启动。通过 **67 项**桌面版回归测试，覆盖 24 款造型、跨主副屏贴边拖动、整组缩放、隐藏名牌、双击唤起、刷新重连恢复最新外观、顶部菜单栏入口、单实例锁、DMG/App Translocation 路径拦截、WorkBuddy/CodeBuddy CLI 与 `$CLAUDE_CONFIG_DIR`/`$CODEX_HOME` 路径适配、禁用态检测、多目标原子写入与回滚保备份、以及四角色 Apple GPU 绘制。四路合成事件均通过安装包自己的 Hook（含空 `PATH`、错位 `HOME` 与 100ms 延迟管道）、桥接服务和状态读回；卸载后第三方 Hook 完整保留。详见[安装与回归记录](docs/evidence/independent-install.json)。

### 发布件实测的四个 CLI 入口

1.0.2 增加了橘猫图标和 Finder 拖放安装窗口。在 macOS 26.5 上实际打开 DMG，确认中文引导可见，右侧文件夹指向 `/Applications`。从映像复制并推出后复测，四角色渲染、拖动、换装、缩放和四路模拟 Hook 通过。桌面测试与渲染测试并行时有 6 项 Hook 耗时或超时断言失败，单独复跑 45 项全过。

以下真实 CLI 结果来自从 GitHub 下载的 1.0.1 安装副本。每个 CLI 都读取了一份内容不同的随机测试文件，输出与文件逐字匹配，桌宠同时收到了对应事件。

| 工具 | 实际入口 | 本次收到的事件数 |
| --- | --- | ---: |
| WorkBuddy | 内置 codebuddy，临时 settings | 5 |
| Claude Code | CLI，临时 settings | 6 |
| Codex | CLI，独立测试配置，按 Hook 定义审核后运行 | 6 |
| Antigravity | agy CLI，临时项目的 `.agents/hooks.json` | 6 |

事件数取决于任务和客户端。上表验证的是命令行入口。原生桌面客户端的日常聊天、Intel Mac 和全新 macOS 系统本轮未验收。Hook 验收中有一次启动耗时超过原测试门槛，保留门槛后复跑通过。安装包采用 ad-hoc 签名，首次启动可能受到 Gatekeeper 限制。[发布件测试记录](docs/evidence/released-cli-tests.json) · [Antigravity 官方 Hook 配置](https://antigravity.google/docs/cli-settings)
