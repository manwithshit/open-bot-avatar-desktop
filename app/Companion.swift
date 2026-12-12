import AppKit
import Darwin
import WebKit

final class TransparentWindow: NSWindow {
    override var canBecomeKey: Bool { true }
    override var canBecomeMain: Bool { true }
    override func constrainFrameRect(_ frameRect: NSRect, to screen: NSScreen?) -> NSRect {
        frameRect
    }
}

final class TransparentWebView: WKWebView {
    override func acceptsFirstMouse(for event: NSEvent?) -> Bool { true }
}

final class Companion: NSObject, NSApplicationDelegate, NSWindowDelegate, WKNavigationDelegate, WKScriptMessageHandler {
    private let prefsKey = "open_bot_avatar_colony_prefs_v1"
    private let originKey = "open_bot_avatar_window_origin_v1"
    private let reopenNotificationName = Notification.Name("dev.openbotavatar.desktop.reopen")
    private let defaultScale: CGFloat = 0.72
    private let minScale: CGFloat = 0.45
    private let maxScale: CGFloat = 1.25

    var window: TransparentWindow!
    var page: TransparentWebView!
    private var statusItem: NSStatusItem?
    private var bridgeStatusMenuItem: NSMenuItem?
    private var instanceLockFd: Int32 = -1
    private var currentScale: CGFloat = 0.72
    private var panelHeight: CGFloat = 212
    private var isDrawerOpen = false
    private var hitRects: [NSRect] = []
    private var contentBounds: NSRect?
    private var preDrawerContentBounds: NSRect?
    private var lastScreenOverhang: (Int, Int, Int) = (0, 0, 0)
    private var jsDragging = false
    private var windowDragging = false
    private var dragIdleSince: TimeInterval?
    private var dragStartOrigin = NSPoint.zero
    private var dragStartMouse = NSPoint.zero
    private var preDrawerOrigin: NSPoint?
    private var liveScaleAnchor: (midX: CGFloat, minY: CGFloat, screen: NSScreen?)?
    private var pointerTimer: Timer?
    private var lastPointer = NSPoint(x: -9999, y: -9999)

    private let bridgeQueue = DispatchQueue(label: "dev.openbotavatar.bridge")
    private var bridgeProcess: Process?
    private var bridgeStderrHandle: FileHandle?
    private var bridgeBaseURL: URL?
    private var bridgeGeneration: UInt64 = 0
    private var bridgeLaunching = false
    private var handledTerminatedGeneration: UInt64 = 0
    private var bridgeStartedAt: TimeInterval = 0
    private var bridgeRestartCount = 0
    private var navRetryCount = 0
    private var activeNavigation: WKNavigation?
    private var webCrashTimes: [TimeInterval] = []
    private var isExternalBridge = false
    private var isShuttingDown = false
    private var isAlertShowing = false
    private var activateSeq: UInt64 = 0
    private var signalSources: [DispatchSourceSignal] = []

    private var isSelfCheck: Bool {
        CommandLine.arguments.contains("--self-check")
    }
    private var selfCheckHome: URL?
    private var selfCheckPassed = false

    // HOME alone does not isolate a macOS app's bundle-scoped defaults.
    private var preferences: UserDefaults? { isSelfCheck ? nil : .standard }

    private func failSelfCheck(_ reason: String) -> Never {
        isShuttingDown = true
        fputs("self_check_failed: \(reason)\n", stderr)
        fflush(stderr)
        stopBridge()
        releaseInstanceLock()
        exit(1)
    }

    // MARK: - Single-instance lock & support directory

    private func supportDirectoryURL() -> URL {
        if let home = selfCheckHome {
            return home.appendingPathComponent("support", isDirectory: true)
        }
        if let env = ProcessInfo.processInfo.environment["OPEN_BOT_AVATAR_HOME"], !env.isEmpty {
            return URL(fileURLWithPath: env, isDirectory: true)
        }
        return FileManager.default.homeDirectoryForCurrentUser
            .appendingPathComponent("Library/Application Support/OpenBotAvatar", isDirectory: true)
    }

    private func explicitLoopbackArg() -> URLComponents? {
        guard CommandLine.arguments.count > 1,
              let arg = URLComponents(string: CommandLine.arguments[1]),
              arg.scheme == "http",
              arg.host == "127.0.0.1" || arg.host == "localhost" else {
            return nil
        }
        return arg
    }

    private func acquireInstanceLock() throws -> Bool {
        if explicitLoopbackArg() != nil || CommandLine.arguments.contains("--allow-multiple") {
            return true
        }
        let dir = supportDirectoryURL()
        try FileManager.default.createDirectory(at: dir, withIntermediateDirectories: true)
        let lockPath = dir.appendingPathComponent("app.lock").path
        let fd = Darwin.open(lockPath, O_CREAT | O_RDWR | O_EXLOCK | O_NONBLOCK | O_CLOEXEC | O_NOFOLLOW, 0o600)
        if fd < 0 {
            if errno == EWOULDBLOCK || errno == EAGAIN {
                DistributedNotificationCenter.default().postNotificationName(
                    reopenNotificationName,
                    object: dir.path,
                    userInfo: nil,
                    deliverImmediately: true
                )
                return false
            }
            throw NSError(domain: NSPOSIXErrorDomain, code: Int(errno))
        }
        var info = stat()
        guard fstat(fd, &info) == 0, (info.st_mode & S_IFMT) == S_IFREG, info.st_nlink == 1 else {
            Darwin.close(fd)
            throw NSError(domain: NSPOSIXErrorDomain, code: Int(EINVAL))
        }
        _ = Darwin.ftruncate(fd, 0)
        let pidText = "\(ProcessInfo.processInfo.processIdentifier)\n"
        pidText.withCString { ptr in
            _ = Darwin.write(fd, ptr, strlen(ptr))
        }
        instanceLockFd = fd
        return true
    }

    private func releaseInstanceLock() {
        if instanceLockFd >= 0 {
            Darwin.close(instanceLockFd)
            instanceLockFd = -1
        }
        if let home = selfCheckHome {
            try? FileManager.default.removeItem(at: home)
            selfCheckHome = nil
        }
    }

    // MARK: - Menu bar status item (discoverability for LSUIElement app)

    private func setupStatusBar() {
        let item = NSStatusBar.system.statusItem(withLength: NSStatusItem.squareLength)
        if let button = item.button {
            if let img = NSImage(systemSymbolName: "pawprint.fill", accessibilityDescription: "桌宠小聚落") {
                img.isTemplate = true
                button.image = img
            } else {
                button.title = "宠"
            }
            button.toolTip = "桌宠小聚落"
        }

        let menu = NSMenu()
        let statusEntry = NSMenuItem(title: "桌宠小聚落 · 启动中…", action: nil, keyEquivalent: "")
        statusEntry.isEnabled = false
        bridgeStatusMenuItem = statusEntry
        menu.addItem(statusEntry)
        menu.addItem(.separator())

        let showItem = NSMenuItem(title: "显示并居中桌宠", action: #selector(menuRecenterPets), keyEquivalent: "")
        showItem.target = self
        menu.addItem(showItem)

        let connItem = NSMenuItem(title: "接入 AI 工具…", action: #selector(menuOpenConn), keyEquivalent: "")
        connItem.target = self
        menu.addItem(connItem)

        let drawerItem = NSMenuItem(title: "换装与摆位…", action: #selector(menuOpenDrawer), keyEquivalent: "")
        drawerItem.target = self
        menu.addItem(drawerItem)

        menu.addItem(.separator())

        let restartItem = NSMenuItem(title: "刷新状态连接", action: #selector(menuRestartBridge), keyEquivalent: "")
        restartItem.target = self
        menu.addItem(restartItem)

        let quitItem = NSMenuItem(title: "退出桌宠小聚落", action: #selector(menuQuitApp), keyEquivalent: "q")
        quitItem.target = self
        menu.addItem(quitItem)

        item.menu = menu
        statusItem = item
    }

    private func setBridgeStatusLabel(_ label: String) {
        bridgeStatusMenuItem?.title = "桌宠小聚落 · \(label)"
    }

    private func defaultBottomCenterOrigin(for size: NSSize) -> NSPoint {
        let visible = NSScreen.main?.visibleFrame ?? NSRect(x: 0, y: 0, width: 1200, height: 800)
        return clampedWindowOrigin(
            NSPoint(x: round(visible.midX - size.width / 2), y: visible.minY + 12),
            for: size
        )
    }

    private func revealPets(forceCenter: Bool) {
        guard window != nil else { return }
        let targetOrigin = forceCenter
            ? defaultBottomCenterOrigin(for: window.frame.size)
            : clampedWindowOrigin(window.frame.origin, for: window.frame.size)
        window.setFrameOrigin(targetOrigin)
        if forceCenter {
            preDrawerOrigin = nil
            preDrawerContentBounds = nil
            saveWindowOrigin(targetOrigin)
        }
        syncHudOffset()
        window.orderFrontRegardless()
        page?.evaluateJavaScript("window.__showHudBriefly?.()", completionHandler: nil)
    }

    @objc private func handleExternalReopen(_ notification: Notification) {
        DispatchQueue.main.async { [weak self] in
            self?.revealPets(forceCenter: false)
        }
    }

    @objc private func handleScreenParametersChanged(_ notification: Notification) {
        guard window != nil else { return }
        let clamped = clampedWindowOrigin(window.frame.origin, for: window.frame.size, useFullFrame: isDrawerOpen)
        if abs(clamped.x - window.frame.origin.x) >= 1 || abs(clamped.y - window.frame.origin.y) >= 1 {
            window.setFrameOrigin(clamped)
            saveWindowOrigin(clamped)
        }
        syncHudOffset()
    }

    @objc private func menuRecenterPets() {
        revealPets(forceCenter: true)
    }

    @objc private func menuOpenConn() {
        revealPets(forceCenter: false)
        page?.evaluateJavaScript("window.__openPanel?.('conn')", completionHandler: nil)
    }

    @objc private func menuOpenDrawer() {
        revealPets(forceCenter: false)
        page?.evaluateJavaScript("window.__openPanel?.('drawer')", completionHandler: nil)
    }

    @objc private func menuRestartBridge() {
        guard !isExternalBridge else {
            if let url = bridgeBaseURL {
                loadPageWithFreshState(url)
            }
            return
        }
        bridgeRestartCount = 0
        launchOwnBridge()
    }

    @objc private func menuQuitApp() {
        isShuttingDown = true
        window?.close()
    }

    func applicationShouldHandleReopen(_ sender: NSApplication, hasVisibleWindows flag: Bool) -> Bool {
        revealPets(forceCenter: false)
        return true
    }

    // MARK: - Bundled bridge lifecycle (non-blocking async startup + crash recovery)

    private func readPortLine(fd: Int32, proc: Process, timeout: TimeInterval) -> Int? {
        let deadline = Date().addingTimeInterval(timeout)
        var buffer = Data()
        var chunk = [UInt8](repeating: 0, count: 256)
        while Date() < deadline {
            let remainingMs = max(1, Int32(min(200.0, deadline.timeIntervalSinceNow * 1000.0)))
            var pfd = pollfd(fd: fd, events: Int16(POLLIN), revents: 0)
            let rc = Darwin.poll(&pfd, 1, remainingMs)
            if rc > 0 {
                let n = Darwin.read(fd, &chunk, chunk.count)
                if n > 0 {
                    buffer.append(contentsOf: chunk[0..<n])
                    if let newline = buffer.firstIndex(of: 0x0A) {
                        let line = String(data: buffer[buffer.startIndex..<newline], encoding: .utf8) ?? ""
                        if let port = Int(line.trimmingCharacters(in: .whitespacesAndNewlines)), port > 0, port < 65536 {
                            return port
                        }
                        return nil
                    }
                    if buffer.count > 256 {
                        return nil
                    }
                } else if n == 0 {
                    break
                } else if errno != EINTR {
                    break
                }
            } else if rc == 0 {
                if !proc.isRunning { break }
            } else if errno != EINTR {
                break
            }
        }
        return nil
    }

    private func readBoundedStderr(fd: Int32) -> String {
        var data = Data()
        var chunk = [UInt8](repeating: 0, count: 512)
        let deadline = Date().addingTimeInterval(0.08)
        while Date() < deadline && data.count < 2048 {
            var pfd = pollfd(fd: fd, events: Int16(POLLIN), revents: 0)
            let rc = Darwin.poll(&pfd, 1, 20)
            if rc <= 0 { break }
            let n = Darwin.read(fd, &chunk, chunk.count)
            if n <= 0 { break }
            data.append(contentsOf: chunk[0..<n])
        }
        return (String(data: data, encoding: .utf8) ?? "").trimmingCharacters(in: .whitespacesAndNewlines)
    }

    private func terminateProcessSync(_ proc: Process?) {
        guard let proc = proc, proc.isRunning else { return }
        proc.terminate() // SIGTERM: bridge removes its port file, then exits.
        let deadline = Date().addingTimeInterval(2)
        while proc.isRunning && Date() < deadline { usleep(50_000) }
        if proc.isRunning { kill(proc.processIdentifier, SIGKILL) }
    }

    private func loadPageWithFreshState(_ url: URL) {
        guard let webView = page else { return }
        installUserScripts(on: webView.configuration.userContentController)
        isDrawerOpen = false
        applyWindowSize(animate: false)
        windowDragging = false
        jsDragging = false
        dragIdleSince = nil
        hitRects.removeAll()
        contentBounds = nil
        window.ignoresMouseEvents = true
        lastScreenOverhang = (-1, -1, -1)
        activeNavigation = webView.load(URLRequest(url: url, timeoutInterval: 8))
        window?.orderFrontRegardless()
    }

    private func launchOwnBridge() {
        // A second refresh must not race the first child's exclusive bridge lock.
        guard !isShuttingDown, !bridgeLaunching else { return }
        bridgeLaunching = true
        activeNavigation = nil
        bridgeBaseURL = nil
        activateSeq &+= 1
        bridgeGeneration &+= 1
        let gen = bridgeGeneration
        let previousProc = bridgeProcess
        let previousErr = bridgeStderrHandle
        bridgeProcess = nil
        bridgeStderrHandle = nil
        setBridgeStatusLabel("启动中…")

        guard let resources = Bundle.main.resourceURL else {
            bridgeQueue.async {
                previousErr?.readabilityHandler = nil
                try? previousErr?.close()
                self.terminateProcessSync(previousProc)
            }
            handleBridgeStartFailure(reason: "应用资源目录缺失，请重新安装 OpenBotAvatar.app。", generation: gen)
            return
        }
        let python = resources.appendingPathComponent("runtime/bin/python3")
        let script = resources.appendingPathComponent("bridge/bridge.py")
        guard FileManager.default.isExecutableFile(atPath: python.path),
              FileManager.default.fileExists(atPath: script.path) else {
            bridgeQueue.async {
                previousErr?.readabilityHandler = nil
                try? previousErr?.close()
                self.terminateProcessSync(previousProc)
            }
            handleBridgeStartFailure(reason: "随包 Python 运行时或桥接脚本不完整，请重新从安装包拖入「应用程序」。", generation: gen)
            return
        }

        let sandboxHome = selfCheckHome
        bridgeQueue.async { [weak self] in
            guard let self = self else { return }
            previousErr?.readabilityHandler = nil
            try? previousErr?.close()
            self.terminateProcessSync(previousProc)

            let proc = Process()
            proc.executableURL = python
            proc.arguments = ["-I", "-B", script.path]
            var env = ProcessInfo.processInfo.environment
            env["PYTHONDONTWRITEBYTECODE"] = "1"
            // The user may quit before the child has reached Python's main().
            env["OPEN_BOT_AVATAR_PARENT_PID"] = String(ProcessInfo.processInfo.processIdentifier)
            if let home = sandboxHome {
                env["HOME"] = home.path
                env["OPEN_BOT_AVATAR_HOME"] = home.appendingPathComponent("support").path
                for key in ["CODEX_HOME", "CLAUDE_CONFIG_DIR", "OPEN_BOT_AVATAR_PORT"] {
                    env.removeValue(forKey: key)
                }
                proc.arguments?.append(contentsOf: ["--port", "0"])
            }
            proc.environment = env

            let outPipe = Pipe()
            let errPipe = Pipe()
            proc.standardOutput = outPipe
            proc.standardError = errPipe
            proc.terminationHandler = { [weak self] terminated in
                DispatchQueue.main.async {
                    self?.handleBridgeTerminated(terminated, generation: gen, force: false)
                }
            }

            do {
                try proc.run()
            } catch {
                DispatchQueue.main.async {
                    self.handleBridgeStartFailure(reason: "无法启动本地桥接进程：\(error.localizedDescription)", generation: gen)
                }
                return
            }

            let port = self.readPortLine(fd: outPipe.fileHandleForReading.fileDescriptor, proc: proc, timeout: 6.0)
            try? outPipe.fileHandleForReading.close()

            guard let boundPort = port else {
                let errText = self.readBoundedStderr(fd: errPipe.fileHandleForReading.fileDescriptor)
                try? errPipe.fileHandleForReading.close()
                self.terminateProcessSync(proc)
                let detail = errText.isEmpty
                    ? "本地桥接服务启动超时或异常退出，无法分配回环端口。"
                    : "本地桥接服务启动失败：\(errText)"
                DispatchQueue.main.async {
                    self.handleBridgeStartFailure(reason: detail, generation: gen)
                }
                return
            }

            // Drain stderr asynchronously so pipe buffer can never block child process.
            let errHandle = errPipe.fileHandleForReading
            errHandle.readabilityHandler = { handle in
                let chunk = handle.availableData
                if chunk.isEmpty {
                    handle.readabilityHandler = nil
                    try? handle.close()
                }
            }

            DispatchQueue.main.async {
                guard !self.isShuttingDown, self.bridgeGeneration == gen else {
                    self.bridgeQueue.async {
                        errHandle.readabilityHandler = nil
                        try? errHandle.close()
                        self.terminateProcessSync(proc)
                    }
                    return
                }
                // Guard against race where bridge printed its port and exited before main thread registered it.
                guard proc.isRunning else {
                    errHandle.readabilityHandler = nil
                    try? errHandle.close()
                    self.handleBridgeTerminated(proc, generation: gen, force: true)
                    return
                }
                self.bridgeLaunching = false
                self.bridgeProcess = proc
                self.bridgeStderrHandle = errHandle
                self.bridgeStartedAt = ProcessInfo.processInfo.systemUptime
                self.navRetryCount = 0
                if let url = URL(string: "http://127.0.0.1:\(boundPort)/") {
                    self.bridgeBaseURL = url
                    self.setBridgeStatusLabel("界面加载中…")
                    self.loadPageWithFreshState(url)
                }
            }
        }
    }

    private func handleBridgeStartFailure(reason: String, generation: UInt64) {
        guard !isShuttingDown, bridgeGeneration == generation, handledTerminatedGeneration != generation else { return }
        bridgeLaunching = false
        handledTerminatedGeneration = generation
        setBridgeStatusLabel("启动失败")
        if isSelfCheck {
            failSelfCheck("bridge_start_failed: \(reason)")
        }
        showRecoveryAlert(title: "桌宠小聚落启动失败", detail: reason) { [weak self] in
            self?.bridgeRestartCount = 0
            self?.launchOwnBridge()
        }
    }

    private func handleBridgeTerminated(_ proc: Process, generation: UInt64, force: Bool) {
        guard !isShuttingDown, bridgeGeneration == generation, handledTerminatedGeneration != generation else { return }
        guard force || bridgeProcess === proc else { return }
        bridgeLaunching = false
        activeNavigation = nil
        bridgeBaseURL = nil
        activateSeq &+= 1
        handledTerminatedGeneration = generation
        if bridgeProcess === proc {
            bridgeProcess = nil
        }
        bridgeStderrHandle?.readabilityHandler = nil
        try? bridgeStderrHandle?.close()
        bridgeStderrHandle = nil

        if isSelfCheck {
            failSelfCheck("bridge_exited: \(proc.terminationStatus)")
        }

        if bridgeStartedAt > 0 && ProcessInfo.processInfo.systemUptime - bridgeStartedAt > 30 {
            bridgeRestartCount = 0
        }
        bridgeRestartCount += 1

        if bridgeRestartCount <= 3 {
            setBridgeStatusLabel("重连中…")
            DispatchQueue.main.asyncAfter(deadline: .now() + 0.5) { [weak self] in
                guard let self = self, !self.isShuttingDown, self.bridgeGeneration == generation else { return }
                self.launchOwnBridge()
            }
        } else {
            setBridgeStatusLabel("连接异常")
            showRecoveryAlert(
                title: "本地桥接异常退出",
                detail: "本地桥接服务连续退出（退出码 \(proc.terminationStatus)）。是否尝试重新启动？"
            ) { [weak self] in
                self?.bridgeRestartCount = 0
                self?.launchOwnBridge()
            }
        }
    }

    private func showRecoveryAlert(title: String, detail: String, onRetry: @escaping () -> Void) {
        guard !isAlertShowing else { return }
        isAlertShowing = true
        if #available(macOS 14.0, *) {
            NSApp.activate()
        } else {
            NSApp.activate(ignoringOtherApps: true)
        }
        let alert = NSAlert()
        alert.alertStyle = .warning
        alert.messageText = title
        alert.informativeText = detail
        alert.addButton(withTitle: "重试")
        alert.addButton(withTitle: "退出")
        let response = alert.runModal()
        isAlertShowing = false
        if response == .alertFirstButtonReturn {
            onRetry()
        } else {
            isShuttingDown = true
            stopBridge()
            NSApp.terminate(nil)
        }
    }

    private func stopBridge() {
        bridgeStderrHandle?.readabilityHandler = nil
        try? bridgeStderrHandle?.close()
        bridgeStderrHandle = nil
        let proc = bridgeProcess
        bridgeProcess = nil
        terminateProcessSync(proc)
    }

    private func installSignalHandlers() {
        for sig in [SIGTERM, SIGINT, SIGHUP] {
            signal(sig, SIG_IGN)
            let source = DispatchSource.makeSignalSource(signal: sig, queue: .main)
            source.setEventHandler { [weak self] in
                if let self = self, self.isSelfCheck, !self.selfCheckPassed {
                    self.failSelfCheck("interrupted")
                }
                self?.isShuttingDown = true
                self?.stopBridge()
                self?.releaseInstanceLock()
                exit(0)
            }
            source.resume()
            signalSources.append(source)
        }
    }

    // MARK: - Window sizing & preferences

    private func clampedScale(_ value: CGFloat) -> CGFloat {
        min(maxScale, max(minScale, value))
    }

    private func stageSize(for scale: CGFloat) -> NSSize {
        let s = clampedScale(scale)
        return NSSize(width: round(max(500, 760 * s)), height: round(max(224, 320 * s)))
    }

    private func windowSize(for scale: CGFloat, drawerOpen: Bool) -> NSSize {
        let stage = stageSize(for: scale)
        if drawerOpen {
            var width = max(760, stage.width)
            var height = stage.height + panelHeight + 12
            if window != nil,
               let visible = targetVisibleFrame(for: window.frame.origin, size: window.frame.size) {
                width = min(width, max(stage.width, floor(visible.width)))
                height = min(height, max(stage.height, floor(visible.height)))
            }
            return NSSize(width: width, height: height)
        }
        return stage
    }

    private func applyWindowSize(animate: Bool, liveScale: Bool = false) {
        let targetSize = windowSize(for: currentScale, drawerOpen: isDrawerOpen)
        let frame = window.frame
        if liveScale && !isDrawerOpen {
            if liveScaleAnchor == nil {
                liveScaleAnchor = (
                    midX: frame.midX,
                    minY: frame.minY,
                    screen: screenFor(point: petCenter(for: frame.origin, size: frame.size))
                )
            }
            if abs(frame.width - targetSize.width) < 0.5 && abs(frame.height - targetSize.height) < 0.5 {
                syncHudOffset()
                return
            }
            // Derive every live-scale frame from the fixed gesture-start anchor to avoid cumulative rounding drift.
            let anchor = liveScaleAnchor!
            let liveOrigin = NSPoint(x: round(anchor.midX - targetSize.width / 2), y: anchor.minY)
            window.setFrame(NSRect(origin: liveOrigin, size: targetSize), display: true, animate: false)
            syncHudOffset()
            return
        }
        liveScaleAnchor = nil
        if abs(frame.width - targetSize.width) < 0.5 && abs(frame.height - targetSize.height) < 0.5 {
            syncHudOffset()
            return
        }
        var candidate = NSPoint(x: round(frame.midX - targetSize.width / 2), y: frame.minY)
        var preferredScreen = screenFor(point: petCenter(for: frame.origin, size: frame.size))
        if isDrawerOpen {
            if preDrawerOrigin == nil {
                preDrawerOrigin = frame.origin
                preDrawerContentBounds = contentBounds
            }
        } else if let savedOrigin = preDrawerOrigin {
            if let savedBounds = preDrawerContentBounds {
                contentBounds = savedBounds
                preDrawerContentBounds = nil
            }
            candidate = savedOrigin
            preDrawerOrigin = nil
            preferredScreen = screenFor(point: petCenter(for: savedOrigin, size: targetSize))
        }
        let clamped = clampedWindowOrigin(candidate, for: targetSize, preferredScreen: preferredScreen, useFullFrame: isDrawerOpen)
        window.setFrame(NSRect(origin: clamped, size: targetSize), display: true, animate: animate)
        syncHudOffset()
    }

    private func installUserScripts(on controller: WKUserContentController) {
        controller.removeAllUserScripts()
        currentScale = defaultScale
        var savedLiteral = "null"
        if let raw = preferences?.string(forKey: prefsKey),
           raw.utf8.count <= 16384,
           let data = raw.data(using: .utf8),
           let dict = try? JSONSerialization.jsonObject(with: data) as? [String: Any],
           let encoded = try? JSONSerialization.data(withJSONObject: raw, options: .fragmentsAllowed),
           let quoted = String(data: encoded, encoding: .utf8) {
            savedLiteral = "JSON.parse(\(quoted))"
            if let s = dict["scale"] as? NSNumber, CFGetTypeID(s) != CFBooleanGetTypeID(), s.doubleValue.isFinite {
                currentScale = round(100 * clampedScale(CGFloat(s.doubleValue))) / 100
            }
        }

        let bootstrap = """
        window.__NATIVE_TRANSPARENT__ = true;
        window.__SAVED_PREFS__ = \(savedLiteral);
        """
        controller.addUserScript(
            WKUserScript(source: bootstrap, injectionTime: .atDocumentStart, forMainFrameOnly: true)
        )

        if isSelfCheck {
            let probe = """
            window.graphicsCheck = {calls: 0, pets: {}, backend: ''};
            const ticks = [];
            let previousTick;
            requestAnimationFrame(function tick(t) {
                if (previousTick) ticks.push(t - previousTick);
                previousTick = t;
                if (ticks.length < 180) requestAnimationFrame(tick);
            });
            window.frameStats = () => {
                const ordered = ticks.slice().sort((a, b) => a - b);
                return {
                    samples: ordered.length,
                    median_ms: ordered[Math.floor(ordered.length * 0.5)] ?? 0,
                    p95_ms: ordered[Math.floor(ordered.length * 0.95)] ?? 0
                };
            };
            const blit = CanvasRenderingContext2D.prototype.drawImage;
            CanvasRenderingContext2D.prototype.drawImage = function(src, ...args) {
                if (src && src.__gpuImage) {
                    this.canvas.__gpuImage = true;
                    const pet = this.canvas.closest('[data-agent]')?.dataset.agent;
                    if (pet) window.graphicsCheck.pets[pet] = (window.graphicsCheck.pets[pet] || 0) + 1;
                }
                return blit.call(this, src, ...args);
            };
            const get = HTMLCanvasElement.prototype.getContext;
            HTMLCanvasElement.prototype.getContext = function(type, ...args) {
                const ctx = get.call(this, type, ...args);
                if (type === 'webgl2' && ctx && !ctx.__probe) {
                    ctx.__probe = true;
                    this.__gpuImage = true;
                    const ext = ctx.getExtension('WEBGL_debug_renderer_info');
                    window.graphicsCheck.backend = ext
                        ? ctx.getParameter(ext.UNMASKED_RENDERER_WEBGL)
                        : ctx.getParameter(ctx.RENDERER);
                    for (const method of ['drawArrays', 'drawElements', 'drawArraysInstanced', 'drawElementsInstanced']) {
                        const original = ctx[method].bind(ctx);
                        ctx[method] = (...a) => {
                            window.graphicsCheck.calls++;
                            return original(...a);
                        };
                    }
                }
                return ctx;
            };
            """
            controller.addUserScript(
                WKUserScript(source: probe, injectionTime: .atDocumentStart, forMainFrameOnly: true)
            )
        }
    }

    private func buildPage() -> TransparentWebView {
        let config = WKWebViewConfiguration()
        config.websiteDataStore = .nonPersistent()
        installUserScripts(on: config.userContentController)
        let webView = TransparentWebView(frame: .zero, configuration: config)
        webView.setValue(false, forKey: "drawsBackground")
        if #available(macOS 12.0, *) {
            webView.underPageBackgroundColor = .clear
        }
        return webView
    }

    func applicationDidFinishLaunching(_ notification: Notification) {
        do {
            if isSelfCheck {
                let home = FileManager.default.temporaryDirectory.appendingPathComponent("oba-check-\(UUID().uuidString)", isDirectory: true)
                try FileManager.default.createDirectory(at: home, withIntermediateDirectories: false, attributes: [.posixPermissions: 0o700])
                selfCheckHome = home
            }
            guard try acquireInstanceLock() else { exit(0) }
        } catch {
            if isSelfCheck { failSelfCheck("support_directory: \(error.localizedDescription)") }
            showRecoveryAlert(
                title: "无法打开桌宠设置目录",
                detail: "请检查 \(supportDirectoryURL().path) 的写入权限，再点重试。\n\(error.localizedDescription)"
            ) { [weak self] in
                DispatchQueue.main.async { self?.applicationDidFinishLaunching(notification) }
            }
            return
        }

        currentScale = defaultScale
        page = buildPage()
        let size = stageSize(for: currentScale)
        let origin = defaultBottomCenterOrigin(for: size)
        let content = NSRect(origin: origin, size: size)
        window = TransparentWindow(contentRect: content, styleMask: [.borderless], backing: .buffered, defer: false)
        window.title = "桌宠小聚落"
        window.isOpaque = false
        window.backgroundColor = .clear
        window.hasShadow = false
        window.level = .floating
        window.collectionBehavior = [.canJoinAllSpaces, .fullScreenAuxiliary]
        window.isReleasedWhenClosed = false
        window.ignoresMouseEvents = true
        window.delegate = self
        window.contentView = page

        // Test aid: --move-to X,Y pins the window origin (bottom-left coords).
        if let idx = CommandLine.arguments.firstIndex(of: "--move-to"), idx + 2 < CommandLine.arguments.count,
           let mx = Double(CommandLine.arguments[idx + 1]), let my = Double(CommandLine.arguments[idx + 2]),
           abs(mx) < 1_000_000, abs(my) < 1_000_000 {
            window.setFrameOrigin(NSPoint(x: mx, y: my))
        } else if !isSelfCheck, let saved = loadSavedWindowOrigin(for: size) {
            window.setFrameOrigin(saved)
        }

        page.navigationDelegate = self
        page.configuration.userContentController.add(self, name: "hitRects")
        page.configuration.userContentController.add(self, name: "windowAction")

        installSignalHandlers()
        setupStatusBar()
        DistributedNotificationCenter.default().addObserver(
            self,
            selector: #selector(handleExternalReopen(_:)),
            name: reopenNotificationName,
            object: supportDirectoryURL().path
        )
        NotificationCenter.default.addObserver(
            self,
            selector: #selector(handleScreenParametersChanged(_:)),
            name: NSApplication.didChangeScreenParametersNotification,
            object: nil
        )

        if isSelfCheck {
            print("window_id=\(window.windowNumber)")
            fflush(stdout)
            DispatchQueue.main.asyncAfter(deadline: .now() + 20) { [weak self] in
                guard let self = self, !self.selfCheckPassed else { return }
                self.failSelfCheck("timed_out")
            }
        }

        // URL resolution: explicit loopback arg (dev/self-check) → own bundled bridge (async).
        if let arg = explicitLoopbackArg(), let url = arg.url {
            isExternalBridge = true
            var baseComps = arg
            baseComps.path = ""
            baseComps.query = nil
            baseComps.fragment = nil
            bridgeBaseURL = baseComps.url
            setBridgeStatusLabel("外部连接")
            loadPageWithFreshState(url)
        } else {
            launchOwnBridge()
        }

        pointerTimer = Timer.scheduledTimer(withTimeInterval: 0.016, repeats: true) { [weak self] _ in
            self?.syncMouseAndPointer()
        }
        RunLoop.main.add(pointerTimer!, forMode: .common)
    }

    private func petInsets(for size: NSSize) -> (left: CGFloat, right: CGFloat, top: CGFloat, bottom: CGFloat) {
        guard !isDrawerOpen, let cb = contentBounds, cb.width > 0, cb.height > 0 else {
            return (0, 0, 0, 0)
        }
        let left = max(0, min(size.width * 0.45, cb.minX))
        let right = max(0, min(size.width * 0.45, size.width - cb.maxX))
        let top = max(0, min(size.height * 0.65, cb.minY))
        let bottom = max(0, min(size.height * 0.65, size.height - cb.maxY))
        return (left, right, top, bottom)
    }

    private func petCenter(for origin: NSPoint, size: NSSize) -> NSPoint {
        let ins = petInsets(for: size)
        let petW = max(20, size.width - ins.left - ins.right)
        let petH = max(20, size.height - ins.top - ins.bottom)
        return NSPoint(x: origin.x + ins.left + petW / 2, y: origin.y + ins.bottom + petH / 2)
    }

    private func screenFor(point: NSPoint) -> NSScreen? {
        let screens = NSScreen.screens
        guard !screens.isEmpty else { return nil }
        if let containing = screens.first(where: { $0.frame.contains(point) }) {
            return containing
        }
        return screens.min { a, b in
            let fa = a.visibleFrame
            let fb = b.visibleFrame
            let da = hypot(point.x - min(max(point.x, fa.minX), fa.maxX), point.y - min(max(point.y, fa.minY), fa.maxY))
            let db = hypot(point.x - min(max(point.x, fb.minX), fb.maxX), point.y - min(max(point.y, fb.minY), fb.maxY))
            return da < db
        }
    }

    private func targetVisibleFrame(for origin: NSPoint, size: NSSize, preferredScreen: NSScreen? = nil) -> NSRect? {
        if let preferred = preferredScreen {
            return preferred.visibleFrame
        }
        return screenFor(point: petCenter(for: origin, size: size))?.visibleFrame
    }

    private func clampedWindowOrigin(
        _ origin: NSPoint,
        for size: NSSize,
        preferredScreen: NSScreen? = nil,
        useFullFrame: Bool = false
    ) -> NSPoint {
        guard let visible = targetVisibleFrame(for: origin, size: size, preferredScreen: preferredScreen) else {
            return NSPoint(x: round(origin.x), y: round(origin.y))
        }
        if useFullFrame || isDrawerOpen {
            let maxX = max(visible.minX, visible.maxX - size.width)
            let maxY = max(visible.minY, visible.maxY - size.height)
            return NSPoint(
                x: round(min(maxX, max(visible.minX, origin.x))),
                y: round(min(maxY, max(visible.minY, origin.y)))
            )
        }
        let ins = petInsets(for: size)
        let margin: CGFloat = 4
        // Keep enough horizontal slice on-screen so the hover HUD + resize handle never clip on left/right edges.
        let maxOverhangX = max(0, size.width - 372)
        let allowLeft = min(ins.left, maxOverhangX)
        let allowRight = min(ins.right, maxOverhangX)
        let minX = visible.minX - allowLeft + margin
        let maxX = max(minX, visible.maxX - (size.width - allowRight) - margin)
        let minY = visible.minY - ins.bottom + margin
        let maxY = max(minY, visible.maxY - (size.height - ins.top) - margin)
        return NSPoint(
            x: round(min(maxX, max(minX, origin.x))),
            y: round(min(maxY, max(minY, origin.y)))
        )
    }

    private func syncHudOffset() {
        guard window != nil, page != nil else { return }
        let next: (Int, Int, Int)
        if isDrawerOpen {
            next = (0, 0, 0)
        } else if let visible = targetVisibleFrame(for: window.frame.origin, size: window.frame.size) {
            let frame = window.frame
            let overLeft = Int(ceil(max(0, visible.minX - frame.minX)))
            let overRight = Int(ceil(max(0, frame.maxX - visible.maxX)))
            let overBottom = Int(ceil(max(0, visible.minY - frame.minY)))
            next = (overLeft, overRight, overBottom)
        } else {
            next = (0, 0, 0)
        }
        if next != lastScreenOverhang {
            lastScreenOverhang = next
            page.evaluateJavaScript("window.__setScreenOverhang?.(\(next.0),\(next.1),\(next.2))", completionHandler: nil)
        }
    }

    private func saveWindowOrigin(_ origin: NSPoint) {
        let clamped = clampedWindowOrigin(origin, for: window.frame.size)
        preferences?.set([Double(clamped.x), Double(clamped.y)], forKey: originKey)
    }

    private func loadSavedWindowOrigin(for size: NSSize) -> NSPoint? {
        guard let coords = preferences?.array(forKey: originKey) as? [Double], coords.count == 2,
              coords.allSatisfy({ $0.isFinite }) else {
            return nil
        }
        let origin = NSPoint(x: round(coords[0]), y: round(coords[1]))
        let rect = NSRect(origin: origin, size: size)
        // Before JS reports contentBounds, preserve corner-parked coords if they intersect any connected display.
        if NSScreen.screens.contains(where: { $0.frame.intersects(rect) }) {
            return origin
        }
        return clampedWindowOrigin(origin, for: size)
    }

    private func finishWindowDrag(notifyJS: Bool) {
        windowDragging = false
        jsDragging = false
        dragIdleSince = nil
        preDrawerOrigin = nil
        preDrawerContentBounds = nil
        liveScaleAnchor = nil
        let dropScreen = screenFor(point: NSEvent.mouseLocation)
        let clamped = clampedWindowOrigin(window.frame.origin, for: window.frame.size, preferredScreen: dropScreen)
        window.setFrameOrigin(clamped)
        saveWindowOrigin(clamped)
        syncHudOffset()
        if notifyJS {
            window.ignoresMouseEvents = true
            page?.evaluateJavaScript("window.__cancelAllDrags?.()", completionHandler: nil)
        }
    }

    private func syncMouseAndPointer() {
        guard window != nil, window.isVisible else { return }
        let pt = NSEvent.mouseLocation
        let frame = window.frame
        let localX = pt.x - frame.minX
        let localY = frame.maxY - pt.y

        if windowDragging || jsDragging {
            if (NSEvent.pressedMouseButtons & 1) == 0 {
                let now = ProcessInfo.processInfo.systemUptime
                let grace: TimeInterval = windowDragging ? 0.08 : 0.3
                if let since = dragIdleSince {
                    if now - since >= grace {
                        if windowDragging {
                            finishWindowDrag(notifyJS: true)
                        } else {
                            jsDragging = false
                            dragIdleSince = nil
                            window.ignoresMouseEvents = true
                            page?.evaluateJavaScript("window.__cancelAllDrags?.()", completionHandler: nil)
                        }
                    }
                } else {
                    dragIdleSince = now
                }
            } else {
                dragIdleSince = nil
                if windowDragging {
                    // Track NSEvent.mouseLocation natively at 60fps across all monitors and edges.
                    let rawOrigin = NSPoint(
                        x: round(dragStartOrigin.x + (pt.x - dragStartMouse.x)),
                        y: round(dragStartOrigin.y + (pt.y - dragStartMouse.y))
                    )
                    if rawOrigin != frame.origin {
                        window.setFrameOrigin(rawOrigin)
                    }
                }
            }
            if (windowDragging || jsDragging) && window.ignoresMouseEvents {
                window.ignoresMouseEvents = false
            }
        } else {
            dragIdleSince = nil
            if NSEvent.pressedMouseButtons != 0 {
                // Preserve hit state when drag started on our window, never hijack external drags.
            } else {
                let insideWindow = localX >= 0 && localX <= frame.width && localY >= 0 && localY <= frame.height
                let hit = insideWindow && hitRects.contains { rect in
                    rect.insetBy(dx: -8, dy: -8).contains(NSPoint(x: localX, y: localY))
                }
                if window.ignoresMouseEvents == hit {
                    window.ignoresMouseEvents = !hit
                }
            }
        }

        if !windowDragging && !jsDragging && hypot(localX - lastPointer.x, localY - lastPointer.y) >= 4 {
            lastPointer = NSPoint(x: localX, y: localY)
            let xStr = String(format: "%.1f", localX)
            let yStr = String(format: "%.1f", localY)
            page.evaluateJavaScript("window.__setGlobalPointer?.(\(xStr),\(yStr))", completionHandler: nil)
        }
    }

    func userContentController(_ controller: WKUserContentController, didReceive message: WKScriptMessage) {
        guard message.frameInfo.isMainFrame,
              let reqURL = message.frameInfo.request.url,
              let base = bridgeBaseURL,
              reqURL.scheme == base.scheme,
              reqURL.host == base.host,
              reqURL.port == base.port else { return }

        if message.name == "hitRects" {
            var rawRects: [[Any]]?
            if let list = message.body as? [[Any]] {
                rawRects = list
            } else if let dict = message.body as? [String: Any] {
                if let dragging = dict["dragging"] as? Bool {
                    jsDragging = dragging
                }
                if !isDrawerOpen,
                   let cb = dict["contentBounds"] as? [Any], cb.count >= 4,
                   let cx = (cb[0] as? NSNumber)?.doubleValue,
                   let cy = (cb[1] as? NSNumber)?.doubleValue,
                   let cw = (cb[2] as? NSNumber)?.doubleValue,
                   let ch = (cb[3] as? NSNumber)?.doubleValue,
                   cw > 0, ch > 0 {
                    let hadBounds = contentBounds != nil
                    contentBounds = NSRect(x: cx, y: cy, width: cw, height: ch)
                    if !hadBounds && !windowDragging && !isSelfCheck {
                        let clamped = clampedWindowOrigin(window.frame.origin, for: window.frame.size, useFullFrame: false)
                        if abs(clamped.x - window.frame.origin.x) >= 1 || abs(clamped.y - window.frame.origin.y) >= 1 {
                            window.setFrameOrigin(clamped)
                        }
                        syncHudOffset()
                    }
                }
                rawRects = dict["rects"] as? [[Any]]
            }
            if let rawRects = rawRects {
                var parsed: [NSRect] = []
                parsed.reserveCapacity(rawRects.count)
                for item in rawRects where item.count >= 4 {
                    if let x = (item[0] as? NSNumber)?.doubleValue,
                       let y = (item[1] as? NSNumber)?.doubleValue,
                       let w = (item[2] as? NSNumber)?.doubleValue,
                       let h = (item[3] as? NSNumber)?.doubleValue,
                       w > 0, h > 0 {
                        parsed.append(NSRect(x: x, y: y, width: w, height: h))
                    }
                }
                hitRects = parsed
                syncMouseAndPointer()
            }
            return
        }

        if message.name == "windowAction", let dict = message.body as? [String: Any], let type = dict["type"] as? String {
            switch type {
            case "beginWindowDrag":
                liveScaleAnchor = nil
                let initDx = (dict["dx"] as? NSNumber)?.doubleValue ?? 0
                let initDy = (dict["dy"] as? NSNumber)?.doubleValue ?? 0
                let nowMouse = NSEvent.mouseLocation
                dragStartOrigin = window.frame.origin
                dragStartMouse = NSPoint(x: nowMouse.x - initDx, y: nowMouse.y + initDy)
                windowDragging = true
                window.ignoresMouseEvents = false
                if initDx != 0 || initDy != 0 {
                    let initial = NSPoint(x: round(dragStartOrigin.x + initDx), y: round(dragStartOrigin.y - initDy))
                    window.setFrameOrigin(initial)
                }
            case "moveWindow":
                guard windowDragging else { return }
                let nowMouse = NSEvent.mouseLocation
                let rawOrigin = NSPoint(
                    x: round(dragStartOrigin.x + (nowMouse.x - dragStartMouse.x)),
                    y: round(dragStartOrigin.y + (nowMouse.y - dragStartMouse.y))
                )
                if rawOrigin != window.frame.origin {
                    window.setFrameOrigin(rawOrigin)
                }
            case "endWindowDrag":
                finishWindowDrag(notifyJS: false)
            case "setScale":
                let nextScale = (dict["scale"] as? NSNumber)?.doubleValue ?? Double(defaultScale)
                let animate = (dict["animate"] as? Bool) ?? false
                let live = (dict["live"] as? Bool) ?? false
                currentScale = clampedScale(CGFloat(nextScale))
                applyWindowSize(animate: animate, liveScale: live)
                if !live && !isDrawerOpen {
                    saveWindowOrigin(window.frame.origin)
                }
            case "endScale":
                let anchor = liveScaleAnchor
                liveScaleAnchor = nil
                guard !isDrawerOpen else { return }
                let clamped = clampedWindowOrigin(
                    window.frame.origin,
                    for: window.frame.size,
                    preferredScreen: anchor?.screen
                )
                if abs(clamped.x - window.frame.origin.x) >= 1 || abs(clamped.y - window.frame.origin.y) >= 1 {
                    window.setFrameOrigin(clamped)
                }
                saveWindowOrigin(clamped)
                syncHudOffset()
            case "drawer":
                liveScaleAnchor = nil
                panelHeight = CGFloat((dict["panelHeight"] as? NSNumber)?.doubleValue ?? 212)
                isDrawerOpen = (dict["open"] as? Bool) ?? false
                applyWindowSize(animate: true)
            case "savePrefs":
                if let prefs = dict["prefs"] as? String,
                   prefs.utf8.count <= 16384,
                   let data = prefs.data(using: .utf8),
                   (try? JSONSerialization.jsonObject(with: data) as? [String: Any]) != nil {
                    preferences?.set(prefs, forKey: prefsKey)
                }
            case "activateAgent":
                if let agent = dict["agent"] as? String {
                    requestActivateAgent(agent)
                }
            case "close":
                isShuttingDown = true
                window.close()
            default:
                break
            }
        }
    }

    // MARK: - Double-click activation of the corresponding agent client

    private static let allowedAgents: Set<String> = ["workbuddy", "claude", "codex", "antigravity"]
    private static let allowedHostBundles: Set<String> = [
        "com.tencent.workbuddy.mac",
        "com.workbuddy.workbuddy",
        "com.anthropic.claudefordesktop",
        "com.openai.codex",
        "com.t3tools.t3code",
        "com.google.antigravity-ide",
        "com.todesktop.230313mzl4w4u92",
        "com.microsoft.VSCode",
        "com.microsoft.VSCodeInsiders",
        "dev.zed.Zed",
        "com.jetbrains.intellij",
        "com.jetbrains.pycharm",
        "com.jetbrains.WebStorm",
        "com.jetbrains.goland",
        "com.apple.Terminal",
        "com.googlecode.iterm2",
        "com.mitchellh.ghostty",
        "dev.warp.Warp-Stable",
        "net.kovidgoyal.kitty",
        "org.alacritty",
        "com.github.wez.wezterm",
        "org.tabby",
        "co.zeit.hyper",
    ]
    private static let reopenSafeBundles: Set<String> = [
        "com.tencent.workbuddy.mac",
        "com.workbuddy.workbuddy",
        "com.anthropic.claudefordesktop",
        "com.openai.codex",
        "com.t3tools.t3code",
        "com.google.antigravity-ide",
        "com.todesktop.230313mzl4w4u92",
        "com.microsoft.VSCode",
        "com.microsoft.VSCodeInsiders",
        "dev.zed.Zed",
        "com.jetbrains.intellij",
        "com.jetbrains.pycharm",
        "com.jetbrains.WebStorm",
        "com.jetbrains.goland",
    ]
    private static let dedicatedBundles: [String: [String]] = [
        "workbuddy": ["com.tencent.workbuddy.mac", "com.workbuddy.workbuddy"],
        "claude": ["com.anthropic.claudefordesktop", "com.t3tools.t3code"],
        "codex": ["com.openai.codex", "com.t3tools.t3code"],
        "antigravity": ["com.google.antigravity-ide", "com.t3tools.t3code"],
    ]

    private enum HostLookupResult {
        case resolved(isActive: Bool, bundleId: String?)
        case failed
    }

    private func requestActivateAgent(_ agent: String) {
        guard Self.allowedAgents.contains(agent) else { return }
        activateSeq &+= 1
        let seq = activateSeq
        guard let base = bridgeBaseURL,
              var comps = URLComponents(url: base, resolvingAgainstBaseURL: false),
              comps.scheme == "http",
              comps.host == "127.0.0.1" else {
            activateClient(for: agent, lookup: .failed, seq: seq)
            return
        }
        comps.path = "/admin/host"
        comps.queryItems = [URLQueryItem(name: "agent", value: agent)]
        guard let reqURL = comps.url else {
            activateClient(for: agent, lookup: .failed, seq: seq)
            return
        }
        let cfg = URLSessionConfiguration.ephemeral
        cfg.timeoutIntervalForRequest = 0.4
        cfg.timeoutIntervalForResource = 0.5
        let session = URLSession(configuration: cfg)
        let task = session.dataTask(with: reqURL) { [weak self] data, response, error in
            defer { session.finishTasksAndInvalidate() }
            let result: HostLookupResult
            if error == nil,
               let http = response as? HTTPURLResponse,
               http.statusCode == 200,
               let data = data,
               let obj = try? JSONSerialization.jsonObject(with: data) as? [String: Any],
               let isActive = obj["active"] as? Bool {
                var observed: String? = nil
                if let bid = obj["bundle_id"] as? String, Self.allowedHostBundles.contains(bid) {
                    observed = bid
                }
                result = .resolved(isActive: isActive, bundleId: observed)
            } else {
                result = .failed
            }
            DispatchQueue.main.async {
                guard let self = self, self.activateSeq == seq else { return }
                self.activateClient(for: agent, lookup: result, seq: seq)
            }
        }
        task.resume()
    }

    private func runningRegularApp(bundleId: String) -> NSRunningApplication? {
        let selfId = Bundle.main.bundleIdentifier ?? "dev.openbotavatar.desktop"
        guard bundleId != selfId,
              bundleId != "dev.openbotavatar.desktop",
              Self.allowedHostBundles.contains(bundleId) else {
            return nil
        }
        return NSRunningApplication
            .runningApplications(withBundleIdentifier: bundleId)
            .first { !$0.isTerminated && $0.activationPolicy == .regular }
    }

    @discardableResult
    private func activateAppInstance(_ app: NSRunningApplication) -> Bool {
        _ = app.unhide()
        if #available(macOS 14.0, *) {
            return app.activate()
        } else {
            return app.activate(options: [.activateIgnoringOtherApps])
        }
    }

    private enum OnScreenWindowState {
        case visible
        case none
        case unknown
    }

    private func onScreenWindowState(pid: pid_t) -> OnScreenWindowState {
        guard let list = CGWindowListCopyWindowInfo([.optionOnScreenOnly, .excludeDesktopElements], kCGNullWindowID) as? [[String: Any]] else {
            return .unknown
        }
        let hasWindow = list.contains { info in
            guard let owner = info[kCGWindowOwnerPID as String] as? Int32, owner == pid,
                  let layer = info[kCGWindowLayer as String] as? Int, layer == 0,
                  let bounds = info[kCGWindowBounds as String] as? [String: Any],
                  let w = bounds["Width"] as? Double, let h = bounds["Height"] as? Double else {
                return false
            }
            return w > 40 && h > 40
        }
        return hasWindow ? .visible : .none
    }

    private func bringRunningAppToFront(_ app: NSRunningApplication, agent: String, seq: UInt64) {
        let wasHidden = app.isHidden
        let initialState = onScreenWindowState(pid: app.processIdentifier)
        let activated = activateAppInstance(app)
        if !wasHidden && initialState == .visible && activated {
            return
        }
        if initialState == .unknown {
            if !activated {
                flashPetNotice(agent: agent, message: "无法唤起客户端")
            }
            return
        }
        // Wait briefly for macOS to finish unhide / Space transition before deciding whether a Dock reopen is needed.
        let bundleId = app.bundleIdentifier ?? ""
        DispatchQueue.main.asyncAfter(deadline: .now() + 0.18) { [weak self] in
            guard let self = self, self.activateSeq == seq else { return }
            if app.isTerminated {
                self.flashPetNotice(agent: agent, message: "客户端已退出")
                return
            }
            let afterState = self.onScreenWindowState(pid: app.processIdentifier)
            let isFront = NSWorkspace.shared.frontmostApplication?.processIdentifier == app.processIdentifier
            if afterState == .visible && isFront {
                return
            }
            if afterState == .visible {
                _ = self.activateAppInstance(app)
                return
            }
            if afterState == .unknown {
                if !activated && !isFront {
                    self.flashPetNotice(agent: agent, message: "无法唤起客户端")
                }
                return
            }
            // Still no on-screen window: only send a Dock-style reopen to GUI apps where reopen unminimizes
            // rather than spawning an unwanted blank terminal window.
            if Self.reopenSafeBundles.contains(bundleId), let appURL = app.bundleURL {
                let cfg = NSWorkspace.OpenConfiguration()
                cfg.activates = true
                cfg.createsNewApplicationInstance = false
                NSWorkspace.shared.openApplication(at: appURL, configuration: cfg) { [weak self] opened, err in
                    DispatchQueue.main.async {
                        guard let self = self, self.activateSeq == seq else { return }
                        let target = opened ?? app
                        let ok = self.activateAppInstance(target)
                        if err != nil && !ok {
                            self.flashPetNotice(agent: agent, message: "无法唤起客户端")
                        }
                    }
                }
            } else {
                self.flashPetNotice(agent: agent, message: "请在程序坞点开窗口")
            }
        }
    }

    private func activateClient(for agent: String, lookup: HostLookupResult, seq: UInt64) {
        guard self.activateSeq == seq else { return }

        let isActiveSession: Bool
        let observedBundleId: String?
        switch lookup {
        case .failed:
            flashPetNotice(agent: agent, message: "桥接未响应")
            return
        case .resolved(let active, let bid):
            isActiveSession = active
            observedBundleId = bid
        }

        // 1. If the session's recorded host app is running, always bring that exact host to front.
        if let observed = observedBundleId, let running = runningRegularApp(bundleId: observed) {
            bringRunningAppToFront(running, agent: agent, seq: seq)
            return
        }

        // 2. If there is an active session whose host could not be identified (e.g. tmux/SSH/headless),
        //    never jump to a potentially unrelated desktop app; show a clear notice instead.
        if isActiveSession {
            flashPetNotice(agent: agent, message: "来源不明，请手动切窗")
            return
        }

        // 3. When idle, fall back to a running dedicated desktop client for this agent.
        let dedicated = Self.dedicatedBundles[agent] ?? []
        for bid in dedicated {
            if let running = runningRegularApp(bundleId: bid) {
                bringRunningAppToFront(running, agent: agent, seq: seq)
                return
            }
        }

        // 4. Cold-launch an installed dedicated desktop client (never cold-launch a generic terminal).
        for bid in dedicated {
            if let appURL = NSWorkspace.shared.urlForApplication(withBundleIdentifier: bid) {
                let cfg = NSWorkspace.OpenConfiguration()
                cfg.activates = true
                cfg.createsNewApplicationInstance = false
                NSWorkspace.shared.openApplication(at: appURL, configuration: cfg) { [weak self] opened, err in
                    DispatchQueue.main.async {
                        guard let self = self, self.activateSeq == seq else { return }
                        if let opened = opened {
                            _ = self.activateAppInstance(opened)
                        } else if err != nil {
                            self.flashPetNotice(agent: agent, message: "无法打开客户端")
                        }
                    }
                }
                return
            }
        }

        // 5. No matching GUI client found: show a brief non-intrusive notice bubble above the pet.
        flashPetNotice(agent: agent, message: "未找到对应客户端")
    }

    private func flashPetNotice(agent: String, message: String) {
        guard let payloadData = try? JSONSerialization.data(withJSONObject: [agent, message]),
              let payload = String(data: payloadData, encoding: .utf8) else { return }
        page?.evaluateJavaScript("(() => { const [a, m] = \(payload); window.__flashPetNotice?.(a, m); })()", completionHandler: nil)
    }

    func windowWillClose(_ notification: Notification) {
        if isSelfCheck && !selfCheckPassed { failSelfCheck("closed_before_check") }
        isShuttingDown = true
        pointerTimer?.invalidate()
        pointerTimer = nil
        stopBridge()
        releaseInstanceLock()
        NSApp.terminate(nil)
    }

    func applicationWillTerminate(_ notification: Notification) {
        if isSelfCheck && !selfCheckPassed { failSelfCheck("terminated_before_check") }
        isShuttingDown = true
        stopBridge()
        releaseInstanceLock()
    }

    // MARK: - WebKit navigation & crash recovery

    func webView(_ webView: WKWebView, decidePolicyFor navigationAction: WKNavigationAction, decisionHandler: @escaping (WKNavigationActionPolicy) -> Void) {
        guard let reqURL = navigationAction.request.url,
              let base = bridgeBaseURL,
              reqURL.scheme == base.scheme,
              reqURL.host == base.host,
              reqURL.port == base.port else {
            decisionHandler(.cancel)
            return
        }
        decisionHandler(.allow)
    }

    private func handleNavigationFailure(_ error: Error, navigation: WKNavigation?) {
        guard !isShuttingDown, let navigation = navigation, activeNavigation === navigation else { return }
        let nsErr = error as NSError
        if nsErr.domain == NSURLErrorDomain && nsErr.code == NSURLErrorCancelled {
            return
        }
        setBridgeStatusLabel("界面加载失败")
        navRetryCount += 1
        if navRetryCount <= 2, let url = bridgeBaseURL {
            DispatchQueue.main.asyncAfter(deadline: .now() + 0.4) { [weak self] in
                guard let self = self, !self.isShuttingDown, self.activeNavigation === navigation else { return }
                self.loadPageWithFreshState(url)
            }
            return
        }
        if isSelfCheck {
            failSelfCheck("navigation_failed: \(error.localizedDescription)")
        }
        showRecoveryAlert(title: "桌宠界面加载失败", detail: error.localizedDescription) { [weak self] in
            self?.navRetryCount = 0
            if let self = self, !self.isExternalBridge {
                self.launchOwnBridge()
            } else if let url = self?.bridgeBaseURL {
                self?.loadPageWithFreshState(url)
            }
        }
    }

    func webView(_ webView: WKWebView, didFailProvisionalNavigation navigation: WKNavigation!, withError error: Error) {
        handleNavigationFailure(error, navigation: navigation)
    }

    func webView(_ webView: WKWebView, didFail navigation: WKNavigation!, withError error: Error) {
        handleNavigationFailure(error, navigation: navigation)
    }

    func webViewWebContentProcessDidTerminate(_ webView: WKWebView) {
        guard !isShuttingDown else { return }
        if isSelfCheck { failSelfCheck("web_process_exited") }
        windowDragging = false
        jsDragging = false
        dragIdleSince = nil
        preDrawerOrigin = nil
        preDrawerContentBounds = nil
        window.ignoresMouseEvents = true

        let now = ProcessInfo.processInfo.systemUptime
        webCrashTimes = webCrashTimes.filter { now - $0 < 30 }
        webCrashTimes.append(now)
        if webCrashTimes.count <= 3 {
            if let url = bridgeBaseURL {
                loadPageWithFreshState(url)
            }
        } else {
            showRecoveryAlert(
                title: "桌宠渲染进程多次异常",
                detail: "WebKit 渲染进程在 30 秒内多次终止，是否重新加载？"
            ) { [weak self] in
                self?.webCrashTimes.removeAll()
                if let url = self?.bridgeBaseURL {
                    self?.loadPageWithFreshState(url)
                }
            }
        }
    }

    func webView(_ webView: WKWebView, didFinish navigation: WKNavigation!) {
        guard let navigation = navigation, activeNavigation === navigation, !isShuttingDown else { return }
        syncHudOffset()
        if isSelfCheck {
            DispatchQueue.main.asyncAfter(deadline: .now() + 3) {
                guard self.activeNavigation === navigation, !self.isShuttingDown else { return }
                let js = "JSON.stringify({bridge:document.querySelector('#link')?.dataset.up,state:document.querySelector('#eyebrow')?.textContent||'COLONY',canvas:!!document.querySelector('.pet canvas'),agents:Object.fromEntries([...document.querySelectorAll('.pet')].map(p=>[p.dataset.agent,p.dataset.state])),width:innerWidth,height:innerHeight,frames:window.frameStats(),graphics:window.graphicsCheck})"
                webView.evaluateJavaScript(js) { answer, _ in
                    guard self.activeNavigation === navigation, !self.isShuttingDown else { return }
                    let transparent = !self.window.isOpaque && self.window.backgroundColor == .clear
                    let spaces = self.window.collectionBehavior.contains(.canJoinAllSpaces)
                    let floating = self.window.level == .floating
                    let visible = self.window.isVisible
                    let unobscured = self.window.occlusionState.contains(.visible)
                    let anotherAppActive = NSWorkspace.shared.frontmostApplication?.processIdentifier != ProcessInfo.processInfo.processIdentifier
                    print("transparent=\(transparent) spaces=\(spaces) floating=\(floating) visible=\(visible) unobscured=\(unobscured) anotherAppActive=\(anotherAppActive) hitRects=\(self.hitRects.count) page=\(answer ?? "")")
                    fflush(stdout)
                    guard transparent, spaces, floating, visible, self.hitRects.count >= Self.allowedAgents.count,
                          let json = answer as? String, let data = json.data(using: .utf8),
                          let result = try? JSONSerialization.jsonObject(with: data) as? [String: Any],
                          result["bridge"] as? String == "true", result["canvas"] as? Bool == true,
                          let agents = result["agents"] as? [String: String], Set(agents.keys) == Self.allowedAgents,
                          let frames = result["frames"] as? [String: Any], (frames["samples"] as? Int ?? 0) > 0,
                          let graphics = result["graphics"] as? [String: Any], (graphics["calls"] as? Int ?? 0) > 0,
                          let pets = graphics["pets"] as? [String: Int],
                          Self.allowedAgents.allSatisfy({ (pets[$0] ?? 0) > 0 }) else {
                        self.failSelfCheck("missing_window_bridge_or_render")
                    }
                    self.selfCheckPassed = true
                    if !CommandLine.arguments.contains("--capture") {
                        self.window.close()
                    }
                }
            }
            return
        }
        // WKWebView can finish an empty page after a missing script or JS error.
        // The colony sends its hit regions only after it has mounted its pets.
        DispatchQueue.main.asyncAfter(deadline: .now() + 2) { [weak self] in
            guard let self = self, self.activeNavigation === navigation, !self.isShuttingDown else { return }
            guard self.hitRects.count >= Self.allowedAgents.count else {
                let error = NSError(domain: "OpenBotAvatar", code: 1, userInfo: [
                    NSLocalizedDescriptionKey: "未能加载四只桌宠。请重试，若仍未显示，请从安装包重新安装。"
                ])
                self.handleNavigationFailure(error, navigation: navigation)
                return
            }
            self.navRetryCount = 0
            self.setBridgeStatusLabel(self.isExternalBridge ? "外部连接" : "界面已就绪")
        }
    }
}

let delegate = Companion()
let app = NSApplication.shared
app.setActivationPolicy(.accessory)
app.delegate = delegate
app.run()
