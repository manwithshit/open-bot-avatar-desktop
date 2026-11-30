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
    private var dragStartOrigin = NSPoint.zero
    private var preDrawerOriginY: CGFloat?
    private var pointerTimer: Timer?
    private var lastPointer = NSPoint(x: -9999, y: -9999)
    private var bridgeProcess: Process?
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
        }

        page.navigationDelegate = self
        page.configuration.userContentController.add(self, name: "hitRects")
        page.configuration.userContentController.add(self, name: "windowAction")

        // URL resolution: explicit arg (dev/self-check) → own bundled bridge.
        var address: URLComponents?
        if CommandLine.arguments.count > 1, let arg = URLComponents(string: CommandLine.arguments[1]), arg.scheme != nil {
            address = arg
        } else if let base = startBridge(), let parsed = URLComponents(string: base) {
            address = parsed
        }
        guard let url = address?.url else {
            stopBridge()
            NSApp.terminate(nil)
            return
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

    private func syncMouseAndPointer() {
        guard window != nil, window.isVisible else { return }
        let pt = NSEvent.mouseLocation
        let frame = window.frame
        let localX = pt.x - frame.minX
        let localY = frame.maxY - pt.y

        if windowDragging || jsDragging {
            if window.ignoresMouseEvents {
                window.ignoresMouseEvents = false
            }
        } else if NSEvent.pressedMouseButtons != 0 {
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

        if !windowDragging && !jsDragging && hypot(localX - lastPointer.x, localY - lastPointer.y) >= 4 {
            lastPointer = NSPoint(x: localX, y: localY)
            let xStr = String(format: "%.1f", localX)
            let yStr = String(format: "%.1f", localY)
            page.evaluateJavaScript("window.__setGlobalPointer?.(\(xStr),\(yStr))", completionHandler: nil)
        }
    }

    func userContentController(_ controller: WKUserContentController, didReceive message: WKScriptMessage) {
        guard message.frameInfo.isMainFrame, message.frameInfo.request.url?.host == "127.0.0.1" else { return }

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
                dragStartOrigin = window.frame.origin
                windowDragging = true
                window.ignoresMouseEvents = false
            case "moveWindow":
                guard windowDragging,
                      let dx = (dict["dx"] as? NSNumber)?.doubleValue,
                      let dy = (dict["dy"] as? NSNumber)?.doubleValue else { return }
                window.setFrameOrigin(NSPoint(x: dragStartOrigin.x + dx, y: dragStartOrigin.y - dy))
            case "endWindowDrag":
                windowDragging = false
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
            case "close":
                window.close()
            default:
                break
            }
        }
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
