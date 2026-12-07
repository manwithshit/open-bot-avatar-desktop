import AppKit
import WebKit

final class TransparentWindow: NSWindow {
    override var canBecomeKey: Bool { true }
    override var canBecomeMain: Bool { true }
}

final class TransparentWebView: WKWebView {
    override func acceptsFirstMouse(for event: NSEvent?) -> Bool { true }
}

final class Companion: NSObject, NSApplicationDelegate, NSWindowDelegate, WKNavigationDelegate, WKScriptMessageHandler {
    private let prefsKey = "open_bot_avatar_colony_prefs_v1"
    private let originKey = "open_bot_avatar_window_origin_v1"
    private let defaultScale: CGFloat = 0.72
    private let minScale: CGFloat = 0.45
    private let maxScale: CGFloat = 1.25

    var window: TransparentWindow!
    var page: TransparentWebView!
    private var currentScale: CGFloat = 0.72
    private var panelHeight: CGFloat = 212
    private var isDrawerOpen = false
    private var hitRects: [NSRect] = []
    private var jsDragging = false
    private var windowDragging = false
    private var dragIdleSince: TimeInterval?
    private var dragStartOrigin = NSPoint.zero
    private var dragStartMouse = NSPoint.zero
    private var preDrawerOriginY: CGFloat?
    private var pointerTimer: Timer?
    private var lastPointer = NSPoint(x: -9999, y: -9999)
    private var bridgeProcess: Process?
    private var bridgeBaseURL: URL?
    private var activateSeq: UInt64 = 0
    private var signalSources: [DispatchSourceSignal] = []

    // MARK: - Bundled bridge lifecycle (no system Python / CLT required)

    private func startBridge() -> String? {
        guard let resources = Bundle.main.resourceURL else { return nil }
        let python = resources.appendingPathComponent("runtime/bin/python3")
        let script = resources.appendingPathComponent("bridge/bridge.py")
        guard FileManager.default.isExecutableFile(atPath: python.path),
              FileManager.default.fileExists(atPath: script.path) else { return nil }
        let proc = Process()
        proc.executableURL = python
        proc.arguments = ["-I", "-B", script.path]
        var env = ProcessInfo.processInfo.environment
        env["PYTHONDONTWRITEBYTECODE"] = "1"
        proc.environment = env
        let pipe = Pipe()
        proc.standardOutput = pipe
        proc.standardError = FileHandle.nullDevice
        do {
            try proc.run()
        } catch {
            return nil
        }
        bridgeProcess = proc
        // The bridge prints its actual bound port on the first line.
        var buffer = Data()
        let deadline = Date().addingTimeInterval(5)
        while Date() < deadline {
            let chunk = pipe.fileHandleForReading.availableData
            if chunk.isEmpty {
                if !proc.isRunning { return nil }
                usleep(20_000)
                continue
            }
            buffer.append(chunk)
            if let newline = buffer.firstIndex(of: 0x0A) {
                let line = String(data: buffer[buffer.startIndex..<newline], encoding: .utf8) ?? ""
                if let port = Int(line.trimmingCharacters(in: .whitespaces)), port > 0 {
                    return "http://127.0.0.1:\(port)/"
                }
                return nil
            }
        }
        return nil
    }

    private func stopBridge() {
        guard let proc = bridgeProcess, proc.isRunning else { return }
        proc.terminate() // SIGTERM: bridge removes its port file, then exits.
        let deadline = Date().addingTimeInterval(2)
        while proc.isRunning && Date() < deadline { usleep(50_000) }
        if proc.isRunning { kill(proc.processIdentifier, SIGKILL) }
        bridgeProcess = nil
    }

    private func installSignalHandlers() {
        for sig in [SIGTERM, SIGINT, SIGHUP] {
            signal(sig, SIG_IGN)
            let source = DispatchSource.makeSignalSource(signal: sig, queue: .main)
            source.setEventHandler { [weak self] in
                self?.stopBridge()
                exit(0)
            }
            source.resume()
            signalSources.append(source)
        }
    }

    private func clampedScale(_ value: CGFloat) -> CGFloat {
        min(maxScale, max(minScale, value))
    }

    private func stageSize(for scale: CGFloat) -> NSSize {
        let s = clampedScale(scale)
        return NSSize(width: round(max(460, 760 * s)), height: round(max(216, 320 * s)))
    }

    private func windowSize(for scale: CGFloat, drawerOpen: Bool) -> NSSize {
        let stage = stageSize(for: scale)
        if drawerOpen {
            return NSSize(width: max(760, stage.width), height: stage.height + panelHeight + 12)
        }
        return stage
    }

    private func applyWindowSize(animate: Bool) {
        let targetSize = windowSize(for: currentScale, drawerOpen: isDrawerOpen)
        let frame = window.frame
        if abs(frame.width - targetSize.width) < 0.5 && abs(frame.height - targetSize.height) < 0.5 {
            return
        }
        let visible = window.screen?.visibleFrame ?? NSScreen.main?.visibleFrame ?? frame
        var newX = round(frame.midX - targetSize.width / 2)
        var newY = frame.minY
        if isDrawerOpen {
            if preDrawerOriginY == nil {
                preDrawerOriginY = frame.minY
            }
            if newY + targetSize.height > visible.maxY {
                newY = max(visible.minY, visible.maxY - targetSize.height)
            }
        } else if let savedY = preDrawerOriginY {
            newY = savedY
            preDrawerOriginY = nil
        }
        newX = min(visible.maxX - targetSize.width, max(visible.minX, newX))
        newY = min(visible.maxY - targetSize.height, max(visible.minY, newY))
        window.setFrame(NSRect(x: newX, y: newY, width: targetSize.width, height: targetSize.height), display: true, animate: animate)
    }

    private func buildPage() -> TransparentWebView {
        let config = WKWebViewConfiguration()
        config.websiteDataStore = .nonPersistent()

        var savedLiteral = "null"
        if let raw = UserDefaults.standard.string(forKey: prefsKey),
           let data = raw.data(using: .utf8),
           let parsed = try? JSONSerialization.jsonObject(with: data) {
            savedLiteral = raw.replacingOccurrences(of: "</", with: "<\\/")
            if let dict = parsed as? [String: Any], let s = dict["scale"] as? NSNumber {
                currentScale = clampedScale(CGFloat(s.doubleValue))
            }
        }

        let bootstrap = """
        window.__NATIVE_TRANSPARENT__ = true;
        window.__SAVED_PREFS__ = \(savedLiteral);
        """
        config.userContentController.addUserScript(
            WKUserScript(source: bootstrap, injectionTime: .atDocumentStart, forMainFrameOnly: true)
        )

        if CommandLine.arguments.contains("--self-check") {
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
            config.userContentController.addUserScript(
                WKUserScript(source: probe, injectionTime: .atDocumentStart, forMainFrameOnly: true)
            )
        }

        let webView = TransparentWebView(frame: .zero, configuration: config)
        webView.setValue(false, forKey: "drawsBackground")
        if #available(macOS 12.0, *) {
            webView.underPageBackgroundColor = .clear
        }
        return webView
    }

    func applicationDidFinishLaunching(_ notification: Notification) {
        currentScale = defaultScale
        page = buildPage()
        let size = stageSize(for: currentScale)
        let visible = NSScreen.main?.visibleFrame ?? NSRect(x: 0, y: 0, width: 1200, height: 800)
        let content = NSRect(
            x: round(visible.midX - size.width / 2),
            y: visible.minY + 12,
            width: size.width,
            height: size.height
        )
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
           let mx = Double(CommandLine.arguments[idx + 1]), let my = Double(CommandLine.arguments[idx + 2]) {
            window.setFrameOrigin(NSPoint(x: mx, y: my))
        } else if !CommandLine.arguments.contains("--self-check"),
                  let saved = loadSavedWindowOrigin(for: size) {
            window.setFrameOrigin(saved)
        }

        page.navigationDelegate = self
        page.configuration.userContentController.add(self, name: "hitRects")
        page.configuration.userContentController.add(self, name: "windowAction")

        // URL resolution: explicit loopback arg (dev/self-check) → own bundled bridge.
        var address: URLComponents?
        if CommandLine.arguments.count > 1,
           let arg = URLComponents(string: CommandLine.arguments[1]),
           arg.scheme == "http",
           arg.host == "127.0.0.1" || arg.host == "localhost" {
            address = arg
        } else if let base = startBridge(), let parsed = URLComponents(string: base) {
            address = parsed
        }
        guard let url = address?.url else {
            stopBridge()
            NSApp.terminate(nil)
            return
        }
        if var baseComps = address {
            baseComps.path = ""
            baseComps.query = nil
            baseComps.fragment = nil
            bridgeBaseURL = baseComps.url
        }
        installSignalHandlers()
        page.load(URLRequest(url: url))
        window.orderFrontRegardless()

        if CommandLine.arguments.contains("--self-check") {
            print("window_id=\(window.windowNumber)")
            fflush(stdout)
        }

        pointerTimer = Timer.scheduledTimer(withTimeInterval: 0.03, repeats: true) { [weak self] _ in
            self?.syncMouseAndPointer()
        }
        RunLoop.main.add(pointerTimer!, forMode: .common)
    }

    private func targetVisibleFrame(for origin: NSPoint, size: NSSize) -> NSRect? {
        let screens = NSScreen.screens
        guard !screens.isEmpty else { return nil }
        let center = NSPoint(x: origin.x + size.width / 2, y: origin.y + size.height / 2)
        if let containing = screens.first(where: { $0.frame.contains(center) }) {
            return containing.visibleFrame
        }
        // Pick the screen whose visibleFrame is closest to the candidate center.
        let nearest = screens.min { a, b in
            let fa = a.visibleFrame
            let fb = b.visibleFrame
            let da = hypot(center.x - min(max(center.x, fa.minX), fa.maxX), center.y - min(max(center.y, fa.minY), fa.maxY))
            let db = hypot(center.x - min(max(center.x, fb.minX), fb.maxX), center.y - min(max(center.y, fb.minY), fb.maxY))
            return da < db
        }
        return nearest?.visibleFrame
    }

    private func clampedWindowOrigin(_ origin: NSPoint, for size: NSSize) -> NSPoint {
        guard let visible = targetVisibleFrame(for: origin, size: size) else {
            return NSPoint(x: round(origin.x), y: round(origin.y))
        }
        let maxX = max(visible.minX, visible.maxX - size.width)
        let maxY = max(visible.minY, visible.maxY - size.height)
        return NSPoint(
            x: round(min(maxX, max(visible.minX, origin.x))),
            y: round(min(maxY, max(visible.minY, origin.y)))
        )
    }

    private func saveWindowOrigin(_ origin: NSPoint) {
        let clamped = clampedWindowOrigin(origin, for: window.frame.size)
        UserDefaults.standard.set([Double(clamped.x), Double(clamped.y)], forKey: originKey)
    }

    private func loadSavedWindowOrigin(for size: NSSize) -> NSPoint? {
        guard let coords = UserDefaults.standard.array(forKey: originKey) as? [Double], coords.count == 2 else {
            return nil
        }
        let origin = NSPoint(x: coords[0], y: coords[1])
        return clampedWindowOrigin(origin, for: size)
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
                if let since = dragIdleSince {
                    if now - since >= 0.3 {
                        windowDragging = false
                        jsDragging = false
                        dragIdleSince = nil
                        preDrawerOriginY = nil
                        window.ignoresMouseEvents = true
                    }
                } else {
                    dragIdleSince = now
                }
            } else {
                dragIdleSince = nil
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
                let initDx = (dict["dx"] as? NSNumber)?.doubleValue ?? 0
                let initDy = (dict["dy"] as? NSNumber)?.doubleValue ?? 0
                let nowMouse = NSEvent.mouseLocation
                dragStartOrigin = window.frame.origin
                dragStartMouse = NSPoint(x: nowMouse.x - initDx, y: nowMouse.y + initDy)
                windowDragging = true
                window.ignoresMouseEvents = false
                if initDx != 0 || initDy != 0 {
                    let initial = clampedWindowOrigin(
                        NSPoint(x: dragStartOrigin.x + initDx, y: dragStartOrigin.y - initDy),
                        for: window.frame.size
                    )
                    window.setFrameOrigin(initial)
                }
            case "moveWindow":
                guard windowDragging else { return }
                let nowMouse = NSEvent.mouseLocation
                let rawOrigin = NSPoint(
                    x: dragStartOrigin.x + (nowMouse.x - dragStartMouse.x),
                    y: dragStartOrigin.y + (nowMouse.y - dragStartMouse.y)
                )
                window.setFrameOrigin(clampedWindowOrigin(rawOrigin, for: window.frame.size))
            case "endWindowDrag":
                windowDragging = false
                preDrawerOriginY = nil
                let clamped = clampedWindowOrigin(window.frame.origin, for: window.frame.size)
                window.setFrameOrigin(clamped)
                saveWindowOrigin(clamped)
            case "setScale":
                let nextScale = (dict["scale"] as? NSNumber)?.doubleValue ?? Double(defaultScale)
                let animate = (dict["animate"] as? Bool) ?? false
                currentScale = clampedScale(CGFloat(nextScale))
                applyWindowSize(animate: animate)
            case "drawer":
                panelHeight = CGFloat((dict["panelHeight"] as? NSNumber)?.doubleValue ?? 212)
                isDrawerOpen = (dict["open"] as? Bool) ?? false
                applyWindowSize(animate: true)
            case "savePrefs":
                if let prefs = dict["prefs"] as? String,
                   prefs.utf8.count <= 16384,
                   let data = prefs.data(using: .utf8),
                   (try? JSONSerialization.jsonObject(with: data)) != nil {
                    UserDefaults.standard.set(prefs, forKey: prefsKey)
                }
            case "activateAgent":
                if let agent = dict["agent"] as? String {
                    requestActivateAgent(agent)
                }
            case "close":
                window.close()
            default:
                break
            }
        }
    }

    // MARK: - Double-click activation of the corresponding agent client

    private static let allowedAgents: Set<String> = ["workbuddy", "claude", "codex", "antigravity"]
    private static let allowedHostBundles: Set<String> = [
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
    private static let dedicatedBundles: [String: [String]] = [
        "workbuddy": ["com.workbuddy.workbuddy"],
        "claude": ["com.anthropic.claudefordesktop", "com.t3tools.t3code"],
        "codex": ["com.openai.codex", "com.t3tools.t3code"],
        "antigravity": ["com.t3tools.t3code", "com.google.antigravity-ide"],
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

    private func bringRunningAppToFront(_ app: NSRunningApplication, agent: String, seq: UInt64) {
        // Activate first to avoid sending a reopen event that could spawn a blank terminal window.
        if activateAppInstance(app) {
            return
        }
        if let appURL = app.bundleURL {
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
            flashPetNotice(agent: agent, message: "无法唤起客户端")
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
        pointerTimer?.invalidate()
        pointerTimer = nil
        stopBridge()
        NSApp.terminate(nil)
    }

    func applicationWillTerminate(_ notification: Notification) {
        stopBridge()
    }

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

    func webViewWebContentProcessDidTerminate(_ webView: WKWebView) {
        windowDragging = false
        jsDragging = false
        dragIdleSince = nil
        preDrawerOriginY = nil
        window.ignoresMouseEvents = true
        webView.reload()
    }

    func webView(_ webView: WKWebView, didFinish navigation: WKNavigation!) {
        if CommandLine.arguments.contains("--self-check") {
            DispatchQueue.main.asyncAfter(deadline: .now() + 3) {
                let js = "JSON.stringify({bridge:document.querySelector('#link')?.dataset.up,state:document.querySelector('#eyebrow')?.textContent||'COLONY',canvas:!!document.querySelector('.pet canvas'),agents:Object.fromEntries([...document.querySelectorAll('.pet')].map(p=>[p.dataset.agent,p.dataset.state])),width:innerWidth,height:innerHeight,frames:window.frameStats(),graphics:window.graphicsCheck})"
                webView.evaluateJavaScript(js) { answer, _ in
                    let transparent = !self.window.isOpaque && self.window.backgroundColor == .clear
                    let spaces = self.window.collectionBehavior.contains(.canJoinAllSpaces)
                    let floating = self.window.level == .floating
                    let visible = self.window.isVisible
                    let unobscured = self.window.occlusionState.contains(.visible)
                    let anotherAppActive = NSWorkspace.shared.frontmostApplication?.processIdentifier != ProcessInfo.processInfo.processIdentifier
                    print("transparent=\(transparent) spaces=\(spaces) floating=\(floating) visible=\(visible) unobscured=\(unobscured) anotherAppActive=\(anotherAppActive) hitRects=\(self.hitRects.count) page=\(answer ?? "")")
                    fflush(stdout)
                    if !CommandLine.arguments.contains("--capture") {
                        self.window.close()
                    }
                }
            }
        }
    }
}

let delegate = Companion()
let app = NSApplication.shared
app.setActivationPolicy(.accessory)
app.delegate = delegate
app.run()
