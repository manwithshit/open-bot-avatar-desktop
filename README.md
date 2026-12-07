<p align="center">
  <img src="./assets/readme/hero-portfolio.webp" width="100%" alt="桌宠小聚落 — 在桌面看见 AI 的工作状态">
</p>
<p align="center"><sub>封面为 AI 绘制的功能示意，实际界面请看下方真实截图。</sub></p>

# 桌宠小聚落 · Open Bot Avatar Desktop

写文档时，WorkBuddy 可能已经停下来等你确认命令。把它连到桌面上的绿猫，等头顶冒出「等你确认」再双击切回原窗口。一组桌宠可以同时显示四个 AI 工具的活动，空闲的伙伴还会转头看向有消息的那一只。

<p align="center">
  <a href="https://github.com/manwithshit/open-bot-avatar-desktop/releases/tag/v1.0.2-private.1">下载安装包</a> ·
  <a href="#安装与首次连接">首次连接</a> ·
  <a href="#桌面操作">桌面操作</a> ·
  <a href="#测试与兼容性">测试与兼容性</a>
</p>

## 真实界面

下面是 M5 上的实际窗口。透明区会透出使用者当前的桌面。

![从已推出磁盘映像的安装副本启动，四只角色在一个透明窗口中](docs/screenshots/desktop-colony.png)

![安装包内的换装面板，展示四个 Agent、造型列表、三种材质和调色板](docs/screenshots/02_costume_drawer.png)

## 安装与首次连接

1. 从本仓库的 Releases 下载 Apple Silicon 私测 DMG。双击 DMG，在安装窗口中把左侧的橘猫图标 **OpenBotAvatar** 拖入右侧的**应用程序**文件夹。等复制完成，推出磁盘映像，再从「应用程序」打开 OpenBotAvatar。终端、Xcode、Node 和 Python 都无需另装。此版本采用 ad-hoc 签名，尚未通过 Apple 公证；macOS 可能会阻止首次打开。

   ![Finder 安装窗口实拍，左侧橘猫 App 通过箭头指向右侧应用程序文件夹](docs/screenshots/05_installer.png)

2. 将鼠标移到宠物上，点 **⚡ 接入**。找到你使用的 AI 工具，点 **连接**。请先在该工具中完成它自己的安装和登录。
3. 开一个新会话，让 Agent 读取一个无敏感信息的测试文件。Codex 如提示需要信任新增 Hook，请在其官方界面核对命令后批准。
4. 回到「接入」面板。**已配置**表示挂钩已写入；**已收到 N 次**才表示本次启动收到了事件。如果一直是零，先核对当前会话究竟运行在哪台 Mac、使用哪套配置，再重开该会话。

![接入面板分别显示四个工具的配置状态和事件计数](docs/screenshots/03_connection_panel.png)

## 桌面操作

| 想做什么 | 操作 |
| --- | --- |
| 看是谁在等你 | 看宠物脚下的 Agent 名字和头顶的气泡；双击宠物可直接把当前对应的客户端或终端应用拉到桌面最前（唤起精确到应用级，不会切换终端内部的具体标签页）。 |
| 给文档让出空间 | 把鼠标移到一只宠物上，拖「大小」滑块，整组同步缩放。右下角的缩放手柄也能横向拖动。 |
| 隐藏名字防重叠 | 点悬停控制条上的「藏名」隐藏底座名牌，鼠标悬停到单只宠物时仍会临时浮现；点「显名」恢复常驻。 |
| 移动位置 | 直接按住任意一只宠物即可拖动整组位置并自动记住坐标；按住 `Option` 拖动，或展开「✦ 换装」面板期间拖动宠物，可微调单只站位。 |
| 换造型 | 点控制条上的「✦ 换装」或右键任意宠物打开换装面板，从 24 款造型中任选，并切换毛绒、玻璃或扁平材质与颜色。名字对应的 Agent 保持原绑定。 |
| 切换队形 | 在悬停控制条点「聚拢」或「散开」。 |
| 暂时退出 | 点悬停控制条上的 ×。下次从「应用程序」启动。 |

默认绿色毛绒猫对应 WorkBuddy，橙色毛绒幽灵对应 Claude Code，紫色毛绒小狗对应 Codex，蓝色毛绒星星对应 Antigravity。「本轮结束」表示收到了回合结束事件，工作结果仍需回到对应工具确认。

## 连接、隐私与卸载

接入采用各工具的本机事件 Hook。接收器把输入投影为六个字段，再经本机回环连接送到桌宠：Agent、事件名、工具类别、会话标识哈希、错误标记和时间。此外，在 macOS 上接收器会通过受控白名单识别当前活跃会话的本机宿主应用 Bundle ID，经 `X-Hook-Host-Bundle` 回环请求头仅缓存在本机内存中，专用于双击宠物时唤起对应窗口——不落盘、不进入 `/state` 或 SSE 事件流、不包含聊天正文或路径。授权和检查工作结果仍在原工具中进行。

| 工具 | 默认配置文件 |
| --- | --- |
| WorkBuddy | `~/.workbuddy/settings.json` |
| Claude Code | `~/.claude/settings.json` |
| Codex | `~/.codex/hooks.json` |
| Antigravity | `~/.gemini/config/hooks.json`，以及检测到的 T3 Antigravity 配置目录 |

首次变更前，接入器会为已有的普通配置文件保留一份同目录备份。只想暂停一个工具，点它旁边的「断开」。要移除全部接入，点「全部卸载」并再次确认，再退出 App、将 App 移至废纸篓。旧配置备份由用户自行保留。

## 从源码构建

在 Apple Silicon Mac 上准备 macOS SDK、Swift 编译器、Node、npm 和 uv（含 uvx，用于生成 Finder 磁盘映像）。仓库包含前端源码与固定版本的上游渲染器；构建时下载带 SHA-256 校验的 ARM64 Python 运行时。

```sh
npm ci
npm run fetch:runtime
bash scripts/package-dmg.sh
```

输出位于 `build/out/`。渲染器与角色定义源自 [Dominik Scholz 的 open-bot-avatar](https://github.com/DominikScholz/open-bot-avatar/tree/e10afe49d46da8ffcc6545f5d6e8ba1de4ea8c5d)，遵循 [上游 MIT 许可](licenses/UPSTREAM-MIT-LICENSE)。桌面版新增透明窗口、四个 Agent 的事件接入、共同视线、布局与换装偏好，以及私测安装包。

## 测试与兼容性

Apple Silicon 版本在 Apple M5 上实测。独立复核从只读 DMG 复制到含空格的目录，推出映像后通过随包运行时启动。通过 53 项桌面版回归测试，实测 24 个造型、拖动、整组缩放、隐藏名牌、双击唤起、重新加载后恢复外观和四角色 GPU 绘制。四路合成事件均通过安装包自己的 Hook、桥接服务和状态读回。卸载后，同名第三方 Hook 保留。详见[安装与回归记录](docs/evidence/independent-install.json)。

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
