import AppKit
import WebKit

// Run against a disposable bridge with no agent directories. Only operate on
// the loopback session after verifying its temporary HOME from /admin/status.
final class PanelProbe: NSObject, WKNavigationDelegate, WKScriptMessageHandler {
    var page: WKWebView!
    let host = NSWindow(contentRect: NSRect(x: 0, y: 0, width: 547, height: 230),
                        styleMask: .borderless, backing: .buffered, defer: false)
    var checks = [String]()
    var index = 0
    var retries = 0
    var heights = [Int]()

    func start(url: URL) {
        let config = WKWebViewConfiguration()
        config.websiteDataStore = .nonPersistent()
        config.userContentController.add(self, name: "windowAction")
        page = WKWebView(frame: host.contentView!.bounds, configuration: config)
        host.contentView = page
        page.navigationDelegate = self
        page.load(URLRequest(url: url))
        DispatchQueue.main.asyncAfter(deadline: .now() + 24) { self.fail("timeout") }
    }

    func fail(_ reason: String) -> Never {
        fputs("WKWebView step \(index): \(reason)\n", stderr)
        exit(1)
    }

    func userContentController(_ controller: WKUserContentController, didReceive message: WKScriptMessage) {
        guard let msg = message.body as? [String: Any], msg["type"] as? String == "drawer",
              let open = msg["open"] as? Bool, let h = msg["panelHeight"] as? CGFloat else { return }
        if open {
            guard h >= 212 && h < 520 else { fail("invalid panel height \(h)") }
            heights.append(Int(h))
        }
        host.setContentSize(open ? NSSize(width: 760, height: 230 + h + 12) : NSSize(width: 547, height: 230))
    }

    func webView(_ webView: WKWebView, didFinish navigation: WKNavigation!) {
        checks = [
            "if(innerWidth!==547||innerHeight!==230||all('.pet').length!==4) return false; click('#toggle-drawer')",
            "if(!fits('#drawer')||all('#avatar-grid > *').length!==24) return false; click('#close-drawer')",
            "if(innerHeight!==230) return false; click('#toggle-conn')",
            "if(!fits('#conn-panel')||all('.conn-row').length!==4||btn.disabled||btn.textContent!=='连接') return false; btn.click()",
            "if(!visible('#conn-confirm')||!visible('#conn-cancel')) return false; click('#conn-cancel'); click('.conn-row .conn-btn'); click('#conn-confirm')",
            "if(!fits('#conn-panel')||btn.disabled||btn.textContent!=='断开') return false; click('#conn-uninstall'); click('#conn-uninstall')",
            "if(!visible('#conn-confirm')||!visible('#conn-cancel')||!btn.disabled) return false; click('#conn-cancel')",
            "if(btn.disabled||btn.textContent!=='断开') return false; click('#conn-uninstall'); click('#conn-confirm')",
            "if(btn.disabled||btn.textContent!=='连接'||!q('#conn-note').textContent.includes('已卸载')) return false",
        ]
        advance()
    }

    func advance() {
        if index == checks.count {
            print("WKWebView steps=\(index) heights=\(heights) pets=4 costumes=24 rows=4")
            exit(0)
        }
        let js = """
        (() => {
            const q = s => document.querySelector(s), all = s => document.querySelectorAll(s);
            const click = s => q(s).click();
            const visible = s => { const r = q(s).getBoundingClientRect();
                return r.width>0 && r.height>0 && r.top>=0 && r.bottom<=innerHeight &&
                    r.left>=0 && r.right<=innerWidth && !q(s).disabled &&
                    q(s).contains(document.elementFromPoint(r.left+r.width/2,r.top+r.height/2)); };
            const fits = s => visible(s) && q(s).clientHeight>=200 &&
                q(s).scrollHeight<=q(s).clientHeight+1 && q(s).scrollWidth<=q(s).clientWidth+1;
            const btn = q('.conn-row[data-agent="workbuddy"] .conn-btn:not(.conn-btn-ghost)');
            \(checks[index]);
            return true;
        })()
        """
        page.evaluateJavaScript(js) { value, error in
            if let error = error { self.fail(error.localizedDescription) }
            if value as? Bool == true {
                self.index += 1
                self.retries = 0
            } else {
                self.retries += 1
                if self.retries > 30 {
                    self.page.evaluateJavaScript("""
                      [innerWidth,innerHeight,...['#drawer','#conn-panel'].map(s=>{
                          const p=document.querySelector(s);return [p.clientHeight,p.scrollHeight,p.clientWidth,p.scrollWidth]}),
                          document.querySelector('#conn-note')?.textContent].join('|')
                    """) { diagnostic, _ in self.fail(String(describing: diagnostic)) }
                    return
                }
            }
            DispatchQueue.main.asyncAfter(deadline: .now()+0.12) { self.advance() }
        }
    }
}

let app = NSApplication.shared
app.setActivationPolicy(.accessory)
let probe = PanelProbe()
guard CommandLine.arguments.count == 2, let url = URL(string: CommandLine.arguments[1]),
      url.scheme == "http", url.host == "127.0.0.1", url.port != nil,
      let fixture = ProcessInfo.processInfo.environment["OBA_TEST_HOME"],
      fixture == ProcessInfo.processInfo.environment["HOME"],
      FileManager.default.fileExists(atPath: fixture+"/.oba-fixture"),
      let data = try? Data(contentsOf: url.appendingPathComponent("admin/status")),
      let status = try? JSONSerialization.jsonObject(with: data) as? [String: Any],
      let meta = status["_meta"] as? [String: Any], meta["home"] as? String == fixture
else { probe.fail("expected an isolated test bridge") }
probe.start(url: url)
app.run()
