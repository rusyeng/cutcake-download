// CutCake 전용 창 — 리뷰 화면을 브라우저 대신 자기 창으로 연다 (독·앱 전환기에 CutCake 로 보인다).
// 화면은 이 컴퓨터의 리뷰 서버(127.0.0.1:8765)가 그린다. 이 앱은 창과 메뉴, 파일 고르기·내려받기만 맡는다.
import AppKit
import WebKit

let PORT = 8765
let BASE = "http://127.0.0.1:\(PORT)"
let KO = (Locale.preferredLanguages.first ?? "en").hasPrefix("ko")
func T(_ ko: String, _ en: String) -> String { return KO ? ko : en }

func serverUp() -> Bool {
    var hints = addrinfo()
    hints.ai_family = AF_INET
    hints.ai_socktype = SOCK_STREAM
    var res: UnsafeMutablePointer<addrinfo>?
    guard getaddrinfo("127.0.0.1", String(PORT), &hints, &res) == 0, let ai = res else { return false }
    defer { freeaddrinfo(res) }
    let s = socket(ai.pointee.ai_family, ai.pointee.ai_socktype, ai.pointee.ai_protocol)
    if s < 0 { return false }
    defer { close(s) }
    var tv = timeval(tv_sec: 0, tv_usec: 400_000)
    setsockopt(s, SOL_SOCKET, SO_SNDTIMEO, &tv, socklen_t(MemoryLayout<timeval>.size))
    return connect(s, ai.pointee.ai_addr, ai.pointee.ai_addrlen) == 0
}

func workRoot() -> String {
    if let p = Bundle.main.path(forResource: "root", ofType: "txt"),
       let t = try? String(contentsOfFile: p, encoding: .utf8) {
        let r = t.trimmingCharacters(in: .whitespacesAndNewlines)
        if !r.isEmpty && FileManager.default.fileExists(atPath: r + "/Review/server.py") { return r }
    }
    let home = NSHomeDirectory()
    for c in [home + "/CutCake", home + "/WORKS/EDIT"] where FileManager.default.fileExists(atPath: c + "/Review/server.py") { return c }
    return home + "/CutCake"
}

func startServer() {
    let root = workRoot().replacingOccurrences(of: "'", with: "'\\''")
    let sh = "launchctl kickstart \"gui/$(id -u)/com.edit.review\" 2>/dev/null || " +
             "( cd '\(root)' && mkdir -p Review/logs && " +
             "PY=_build/reels_venv/bin/python; [ -x \"$PY\" ] || PY=python3; " +
             "nohup \"$PY\" Review/server.py > Review/logs/server.log 2>&1 & )"
    let p = Process()
    p.executableURL = URL(fileURLWithPath: "/bin/zsh")
    p.arguments = ["-c", sh]
    p.standardOutput = FileHandle.nullDevice
    p.standardError = FileHandle.nullDevice
    try? p.run()
}

func page(_ title: String, _ body: String, retry: Bool) -> String {
    let btn = retry ? "<p><a href='cutcake-retry://go'>\(T("다시 시도", "Try again"))</a></p>" : ""
    return """
    <!doctype html><meta charset="utf-8"><style>
    html,body{height:100%;margin:0;background:#141416;color:#f2f2f3;font:16px -apple-system,BlinkMacSystemFont,sans-serif}
    body{display:flex;align-items:center;justify-content:center;text-align:center}
    h1{font-size:22px;margin:0 0 10px} p{color:#a9a9b2;margin:6px 0;line-height:1.6;word-break:keep-all}
    a{display:inline-block;margin-top:14px;padding:10px 22px;border-radius:999px;background:#ff5c7a;color:#fff;text-decoration:none;font-weight:600}
    </style><div><h1>\(title)</h1><p>\(body)</p>\(btn)</div>
    """
}

// 브라우저에는 있고 이 창(WebKit)에는 없거나 막힌 것을 채운다: 복사, 알림
let SHIM = """
(function(){
  try {
    var post = function(n, v){ try { window.webkit.messageHandlers[n].postMessage(v); } catch(e){} };
    var clip = navigator.clipboard || {};
    clip.writeText = function(t){ post('copy', String(t == null ? '' : t)); return Promise.resolve(); };
    try { Object.defineProperty(navigator, 'clipboard', { value: clip, configurable: true }); } catch(e){}
    if (!('Notification' in window)) {
      var N = function(){}; N.permission = 'denied';
      N.requestPermission = function(cb){ if (cb) cb('denied'); return Promise.resolve('denied'); };
      window.Notification = N;
    }
    window.cutcakeApp = true;
  } catch(e){}
})();
"""

final class AppDelegate: NSObject, NSApplicationDelegate, WKNavigationDelegate, WKUIDelegate, WKScriptMessageHandler, WKDownloadDelegate {
    var window: NSWindow!
    var web: WKWebView!
    var startPath = "/"
    var tries = 0
    var kicked = false
    var loaded = false
    var downloads: [ObjectIdentifier: URL] = [:]

    func applicationDidFinishLaunching(_ n: Notification) {
        for a in CommandLine.arguments.dropFirst() {        // 열 화면: "/", "/setup", "/easy", "/setup#new" …
            if a == "/" || a.hasPrefix("/setup") || a.hasPrefix("/easy") || a.hasPrefix("/?") || a.hasPrefix("/#") { startPath = a; break }
        }
        buildMenu()
        let cfg = WKWebViewConfiguration()
        cfg.websiteDataStore = .default()
        cfg.mediaTypesRequiringUserActionForPlayback = []
        cfg.allowsAirPlayForMediaPlayback = true
        cfg.applicationNameForUserAgent = "Version/17.0 Safari/605.1.15 CutCakeApp/1.0"
        if #available(macOS 12.3, *) { cfg.preferences.isElementFullscreenEnabled = true }
        cfg.preferences.javaScriptCanOpenWindowsAutomatically = true
        let uc = WKUserContentController()
        uc.addUserScript(WKUserScript(source: SHIM, injectionTime: .atDocumentStart, forMainFrameOnly: false))
        uc.add(self, name: "copy")
        cfg.userContentController = uc

        let scr = NSScreen.main?.visibleFrame ?? NSRect(x: 0, y: 0, width: 1440, height: 900)
        let w = min(1500, scr.width * 0.92), h = min(980, scr.height * 0.92)
        window = NSWindow(contentRect: NSRect(x: scr.midX - w / 2, y: scr.midY - h / 2, width: w, height: h),
                          styleMask: [.titled, .closable, .miniaturizable, .resizable], backing: .buffered, defer: false)
        window.title = "CutCake"
        window.minSize = NSSize(width: 380, height: 520)
        window.isReleasedWhenClosed = false
        window.tabbingMode = .disallowed
        window.backgroundColor = NSColor(calibratedRed: 0.078, green: 0.078, blue: 0.086, alpha: 1)
        window.setFrameAutosaveName("CutCakeMain")

        web = WKWebView(frame: window.contentView!.bounds, configuration: cfg)
        web.autoresizingMask = [.width, .height]
        web.navigationDelegate = self
        web.uiDelegate = self
        web.allowsBackForwardNavigationGestures = false
        web.allowsMagnification = true
        web.setValue(false, forKey: "drawsBackground")
        window.contentView!.addSubview(web)
        window.makeKeyAndOrderFront(nil)
        NSApp.activate(ignoringOtherApps: true)
        connect()
    }

    func applicationShouldTerminateAfterLastWindowClosed(_ s: NSApplication) -> Bool { return true }
    func applicationShouldHandleReopen(_ s: NSApplication, hasVisibleWindows f: Bool) -> Bool {
        window.makeKeyAndOrderFront(nil); return true
    }

    // ---- 서버 기다렸다가 열기 ----
    func connect() {
        if serverUp() {
            loaded = true
            web.load(URLRequest(url: URL(string: BASE + startPath)!))
            return
        }
        if tries == 0 {
            web.loadHTMLString(page(T("CutCake를 여는 중입니다", "Opening CutCake"), T("잠시만 기다려 주십시오.", "One moment."), retry: false), baseURL: nil)
        }
        if !kicked && tries >= 2 { kicked = true; startServer() }
        tries += 1
        if tries > 60 {
            web.loadHTMLString(page(T("리뷰 화면을 열지 못했습니다", "Could not open the review page"),
                                    T("작업 폴더의 Review 안에 있는 ‘리뷰 다시 시작’을 실행한 뒤 다시 시도해 주십시오.",
                                      "Run “리뷰 다시 시작” in the Review folder of your work folder, then try again."), retry: true), baseURL: nil)
            return
        }
        DispatchQueue.main.asyncAfter(deadline: .now() + 0.5) { [weak self] in self?.connect() }
    }

    func isLocal(_ u: URL) -> Bool {
        guard let h = u.host?.lowercased() else { return false }
        return h == "127.0.0.1" || h == "localhost" || h.hasSuffix(".localhost")
    }

    // ---- 이동: 이 컴퓨터의 화면만 창 안에서, 바깥 주소는 기본 브라우저로 ----
    func webView(_ v: WKWebView, decidePolicyFor a: WKNavigationAction, decisionHandler: @escaping (WKNavigationActionPolicy) -> Void) {
        guard let u = a.request.url else { decisionHandler(.cancel); return }
        let sch = (u.scheme ?? "").lowercased()
        if sch == "cutcake-retry" { tries = 0; kicked = false; connect(); decisionHandler(.cancel); return }
        if sch == "about" || sch == "blob" || sch == "data" {
            if #available(macOS 11.3, *), a.shouldPerformDownload { decisionHandler(.download); return }
            decisionHandler(.allow); return
        }
        if (sch == "http" || sch == "https") && isLocal(u) {
            if #available(macOS 11.3, *), a.shouldPerformDownload { decisionHandler(.download); return }
            decisionHandler(.allow); return
        }
        if a.targetFrame == nil || a.targetFrame!.isMainFrame { NSWorkspace.shared.open(u); decisionHandler(.cancel); return }
        decisionHandler(.allow)
    }

    func webView(_ v: WKWebView, decidePolicyFor r: WKNavigationResponse, decisionHandler: @escaping (WKNavigationResponsePolicy) -> Void) {
        var attach = false
        if let h = r.response as? HTTPURLResponse, let cd = h.allHeaderFields["Content-Disposition"] as? String {
            attach = cd.lowercased().contains("attachment")
        }
        if #available(macOS 11.3, *), r.isForMainFrame, attach || !r.canShowMIMEType { decisionHandler(.download); return }
        decisionHandler(.allow)
    }

    func webView(_ v: WKWebView, didFailProvisionalNavigation nav: WKNavigation!, withError e: Error) {
        let ns = e as NSError
        if ns.code == NSURLErrorCancelled || ns.code == 102 { return }      // 102 = 내려받기로 넘어감
        if loaded { loaded = false; tries = 0; kicked = false; connect() }  // 서버가 다시 켜지는 중일 수 있다
    }

    func webViewWebContentProcessDidTerminate(_ v: WKWebView) { v.reload() }

    // ---- 새 창 요청(target=_blank, window.open) ----
    func webView(_ v: WKWebView, createWebViewWith c: WKWebViewConfiguration, for a: WKNavigationAction, windowFeatures f: WKWindowFeatures) -> WKWebView? {
        if let u = a.request.url {
            if isLocal(u) { v.load(a.request) } else { NSWorkspace.shared.open(u) }
        }
        return nil
    }

    // ---- 알림창 ----
    func webView(_ v: WKWebView, runJavaScriptAlertPanelWithMessage m: String, initiatedByFrame f: WKFrameInfo, completionHandler done: @escaping () -> Void) {
        let a = NSAlert(); a.messageText = m; a.addButton(withTitle: T("확인", "OK"))
        a.beginSheetModal(for: window) { _ in done() }
    }
    func webView(_ v: WKWebView, runJavaScriptConfirmPanelWithMessage m: String, initiatedByFrame f: WKFrameInfo, completionHandler done: @escaping (Bool) -> Void) {
        let a = NSAlert(); a.messageText = m
        a.addButton(withTitle: T("확인", "OK")); a.addButton(withTitle: T("취소", "Cancel"))
        a.beginSheetModal(for: window) { r in done(r == .alertFirstButtonReturn) }
    }
    func webView(_ v: WKWebView, runJavaScriptTextInputPanelWithPrompt m: String, defaultText d: String?, initiatedByFrame f: WKFrameInfo, completionHandler done: @escaping (String?) -> Void) {
        let a = NSAlert(); a.messageText = m
        let tf = NSTextField(frame: NSRect(x: 0, y: 0, width: 320, height: 24)); tf.stringValue = d ?? ""
        a.accessoryView = tf
        a.addButton(withTitle: T("확인", "OK")); a.addButton(withTitle: T("취소", "Cancel"))
        a.beginSheetModal(for: window) { r in done(r == .alertFirstButtonReturn ? tf.stringValue : nil) }
    }

    // ---- 파일 고르기 (<input type=file>) ----
    func webView(_ v: WKWebView, runOpenPanelWith p: WKOpenPanelParameters, initiatedByFrame f: WKFrameInfo, completionHandler done: @escaping ([URL]?) -> Void) {
        let o = NSOpenPanel()
        o.canChooseFiles = true
        o.canChooseDirectories = p.allowsDirectories
        o.allowsMultipleSelection = p.allowsMultipleSelection
        o.beginSheetModal(for: window) { r in done(r == .OK ? o.urls : nil) }
    }

    // ---- 복사 ----
    func userContentController(_ c: WKUserContentController, didReceive m: WKScriptMessage) {
        if m.name == "copy", let s = m.body as? String {
            NSPasteboard.general.clearContents()
            NSPasteboard.general.setString(s, forType: .string)
        }
    }

    // ---- 내려받기: 다운로드 폴더에 저장하고 Finder 에서 보여 준다 ----
    @available(macOS 11.3, *)
    func webView(_ v: WKWebView, navigationAction a: WKNavigationAction, didBecome d: WKDownload) { d.delegate = self }
    @available(macOS 11.3, *)
    func webView(_ v: WKWebView, navigationResponse r: WKNavigationResponse, didBecome d: WKDownload) { d.delegate = self }
    @available(macOS 11.3, *)
    func download(_ d: WKDownload, decideDestinationUsing r: URLResponse, suggestedFilename name: String, completionHandler done: @escaping (URL?) -> Void) {
        let dir = FileManager.default.urls(for: .downloadsDirectory, in: .userDomainMask).first ?? URL(fileURLWithPath: NSHomeDirectory() + "/Downloads")
        let ext = (name as NSString).pathExtension, stem = (name as NSString).deletingPathExtension
        var u = dir.appendingPathComponent(name), i = 2
        while FileManager.default.fileExists(atPath: u.path) {
            u = dir.appendingPathComponent(ext.isEmpty ? "\(stem) \(i)" : "\(stem) \(i).\(ext)"); i += 1
        }
        downloads[ObjectIdentifier(d)] = u
        done(u)
    }
    @available(macOS 11.3, *)
    func downloadDidFinish(_ d: WKDownload) {
        if let u = downloads.removeValue(forKey: ObjectIdentifier(d)) { NSWorkspace.shared.activateFileViewerSelecting([u]) }
    }
    @available(macOS 11.3, *)
    func download(_ d: WKDownload, didFailWithError e: Error, resumeData: Data?) {
        downloads.removeValue(forKey: ObjectIdentifier(d))
    }

    // ---- 메뉴 ----
    @objc func reloadPage(_ s: Any?) { if loaded { web.reload() } else { tries = 0; kicked = false; connect() } }
    @objc func goHome(_ s: Any?) { if serverUp() { loaded = true; web.load(URLRequest(url: URL(string: BASE + "/")!)) } }
    @objc func zoomIn(_ s: Any?) { web.pageZoom = min(3.0, web.pageZoom + 0.1) }
    @objc func zoomOut(_ s: Any?) { web.pageZoom = max(0.5, web.pageZoom - 0.1) }
    @objc func zoomReset(_ s: Any?) { web.pageZoom = 1.0 }
    @objc func openInBrowser(_ s: Any?) { if let u = web.url, isLocal(u) { NSWorkspace.shared.open(u) } else if let u = URL(string: BASE) { NSWorkspace.shared.open(u) } }
    @objc func openFolder(_ s: Any?) { NSWorkspace.shared.open(URL(fileURLWithPath: workRoot())) }

    func item(_ t: String, _ a: Selector?, _ k: String, _ mods: NSEvent.ModifierFlags = [.command], target: AnyObject? = nil) -> NSMenuItem {
        let i = NSMenuItem(title: t, action: a, keyEquivalent: k)
        i.keyEquivalentModifierMask = mods
        if let tg = target { i.target = tg }
        return i
    }

    func buildMenu() {
        let main = NSMenu()
        let app = NSMenu()
        app.addItem(item(T("CutCake 가리기", "Hide CutCake"), #selector(NSApplication.hide(_:)), "h"))
        app.addItem(item(T("다른 창 가리기", "Hide Others"), #selector(NSApplication.hideOtherApplications(_:)), "h", [.command, .option]))
        app.addItem(NSMenuItem.separator())
        app.addItem(item(T("CutCake 끝내기", "Quit CutCake"), #selector(NSApplication.terminate(_:)), "q"))
        let appItem = NSMenuItem(); appItem.submenu = app; main.addItem(appItem)

        let edit = NSMenu(title: T("편집", "Edit"))
        edit.addItem(item(T("실행 취소", "Undo"), Selector(("undo:")), "z"))
        edit.addItem(item(T("실행 복귀", "Redo"), Selector(("redo:")), "z", [.command, .shift]))
        edit.addItem(NSMenuItem.separator())
        edit.addItem(item(T("오려두기", "Cut"), #selector(NSText.cut(_:)), "x"))
        edit.addItem(item(T("복사하기", "Copy"), #selector(NSText.copy(_:)), "c"))
        edit.addItem(item(T("붙여넣기", "Paste"), #selector(NSText.paste(_:)), "v"))
        edit.addItem(item(T("모두 선택", "Select All"), #selector(NSText.selectAll(_:)), "a"))
        let editItem = NSMenuItem(); editItem.submenu = edit; main.addItem(editItem)

        let view = NSMenu(title: T("보기", "View"))
        view.addItem(item(T("새로 고침", "Reload"), #selector(reloadPage(_:)), "r", target: self))
        view.addItem(item(T("리뷰 화면으로", "Go to Review"), #selector(goHome(_:)), "1", target: self))
        view.addItem(NSMenuItem.separator())
        view.addItem(item(T("크게", "Zoom In"), #selector(zoomIn(_:)), "+", target: self))
        view.addItem(item(T("작게", "Zoom Out"), #selector(zoomOut(_:)), "-", target: self))
        view.addItem(item(T("원래 크기", "Actual Size"), #selector(zoomReset(_:)), "0", target: self))
        view.addItem(NSMenuItem.separator())
        view.addItem(item(T("전체 화면", "Full Screen"), #selector(NSWindow.toggleFullScreen(_:)), "f", [.command, .control]))
        view.addItem(NSMenuItem.separator())
        view.addItem(item(T("브라우저에서 열기", "Open in Browser"), #selector(openInBrowser(_:)), "b", [.command, .shift], target: self))
        view.addItem(item(T("작업 폴더 열기", "Open Work Folder"), #selector(openFolder(_:)), "o", [.command, .shift], target: self))
        let viewItem = NSMenuItem(); viewItem.submenu = view; main.addItem(viewItem)

        let win = NSMenu(title: T("윈도우", "Window"))
        win.addItem(item(T("최소화", "Minimize"), #selector(NSWindow.performMiniaturize(_:)), "m"))
        win.addItem(item(T("닫기", "Close"), #selector(NSWindow.performClose(_:)), "w"))
        let winItem = NSMenuItem(); winItem.submenu = win; main.addItem(winItem)
        NSApp.mainMenu = main
        NSApp.windowsMenu = win
    }
}

let app = NSApplication.shared
let delegate = AppDelegate()
app.delegate = delegate
app.setActivationPolicy(.regular)
app.run()
