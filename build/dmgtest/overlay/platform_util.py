"""맥·윈도우 차이를 한곳에 모은 도우미 (CutCake).

- 하드웨어 인코더 고르기 (맥 VideoToolbox / 윈도우 NVIDIA·Intel·AMD, 없으면 소프트웨어)
- 작업 중 잠자기 막기 (맥 caffeinate / 윈도우 SetThreadExecutionState)
- 프로세스가 살아 있는지, 프로세스 묶음 끝내기
  (주의: 윈도우에서 os.kill(pid, 0) 은 '확인'이 아니라 프로세스를 강제 종료한다 → 쓰지 않는다)
"""
import json
import os
import subprocess
import sys
import threading
import time
from pathlib import Path

IS_WIN = sys.platform == "win32"
IS_MAC = sys.platform == "darwin"
HERE = Path(__file__).resolve().parent
_CACHE = HERE / "logs" / "encoders.json"
NO_WINDOW = 0x08000000 if IS_WIN else 0            # CREATE_NO_WINDOW: 윈도우에서 검은 창이 뜨지 않게

if IS_WIN:
    # 리뷰 서버는 창 없이(pythonw) 돈다 → ffmpeg·tailscale 등을 부를 때마다 까만 콘솔 창이 번쩍이지 않게 기본값으로 숨김
    _orig_init = subprocess.Popen.__init__

    def _quiet_init(self, *a, **kw):
        if not kw.get("creationflags"):
            kw["creationflags"] = NO_WINDOW
        _orig_init(self, *a, **kw)
    subprocess.Popen.__init__ = _quiet_init
    os.environ.setdefault("PYTHONUTF8", "1")         # 자식 파이썬도 UTF-8 (한글 경로·JSON)

    def _refresh_path():
        """설치 직후엔 이 프로그램의 PATH 에 새 프로그램(ffmpeg 등)이 아직 없다 → 레지스트리와 CutCake 도구 폴더에서 다시 채움"""
        parts = []
        try:
            import winreg
            for hive, key in ((winreg.HKEY_CURRENT_USER, "Environment"),
                              (winreg.HKEY_LOCAL_MACHINE, r"SYSTEM\CurrentControlSet\Control\Session Manager\Environment")):
                try:
                    parts += os.path.expandvars(winreg.QueryValueEx(winreg.OpenKey(hive, key), "Path")[0]).split(";")
                except OSError:
                    pass
        except Exception:
            pass
        la = Path(os.environ.get("LOCALAPPDATA", str(Path.home() / "AppData" / "Local"))) / "CutCake"
        for sub in ("runtime/ffmpeg/bin", "runtime/python", "git/cmd"):       # 설치 파일(CutCake-Setup.exe)이 넣은 도구
            if (la / sub).is_dir():
                parts.insert(0, str(la / sub))
        tools = la / "ffmpeg"                                                 # 예전 설치 방식(bat)
        if tools.is_dir():
            parts = [str(p.parent) for p in tools.rglob("ffmpeg.exe")][:1] + parts
        bash = la / "git" / "bin" / "bash.exe"
        if bash.exists() and not os.environ.get("CLAUDE_CODE_GIT_BASH_PATH"):
            os.environ["CLAUDE_CODE_GIT_BASH_PATH"] = str(bash)
        cur = os.environ.get("PATH", "").split(";")
        os.environ["PATH"] = ";".join(dict.fromkeys([p for p in parts + cur if p]))
    _refresh_path()


if not IS_WIN:
    # 맥: 설치 프로그램이나 fftool 이 CutCake 폴더 안에 받아 둔 ffmpeg·ffprobe (Homebrew 가 없을 때)
    _tb = HERE.parent / "_build" / "tools" / "bin"
    if _tb.is_dir() and str(_tb) not in os.environ.get("PATH", "").split(os.pathsep):
        os.environ["PATH"] = os.environ.get("PATH", "") + os.pathsep + str(_tb)


def popen_kwargs(new_group=True):
    """백그라운드 작업용 Popen 인자 (맥: 새 세션, 윈도우: 새 프로세스 그룹 + 창 없음)"""
    if IS_WIN:
        return {"creationflags": NO_WINDOW | (0x00000200 if new_group else 0)}   # CREATE_NEW_PROCESS_GROUP
    return {"start_new_session": new_group}


def run_quiet(cmd, **kw):
    if IS_WIN:
        kw.setdefault("creationflags", NO_WINDOW)
    return subprocess.run(cmd, **kw)


# ---------- 프로세스 ----------
def pid_alive(pid) -> bool:
    if not pid:
        return False
    if IS_WIN:
        import ctypes
        k = ctypes.windll.kernel32
        h = k.OpenProcess(0x1000, False, int(pid))         # PROCESS_QUERY_LIMITED_INFORMATION
        if not h:
            return False
        code = ctypes.c_ulong()
        ok = k.GetExitCodeProcess(h, ctypes.byref(code))
        k.CloseHandle(h)
        return bool(ok) and code.value == 259              # STILL_ACTIVE
    try:                       # 서버가 다시 켜져도 자식 프로세스면 여기서 정리(좀비 방지)
        done, _ = os.waitpid(pid, os.WNOHANG)
        if done == pid:
            return False
    except ChildProcessError:
        pass
    except Exception:
        pass
    try:
        os.kill(pid, 0)
        return True
    except OSError:
        return False


def kill_tree(pid):
    """작업과 그 자식들(ffmpeg 등)까지 끝낸다."""
    if not pid:
        return
    if IS_WIN:
        run_quiet(["taskkill", "/PID", str(pid), "/T", "/F"], capture_output=True)
        return
    try:
        os.killpg(pid, 15)
    except Exception:
        try:
            os.kill(pid, 15)
        except Exception:
            pass


# ---------- 잠자기 막기 ----------
def keep_awake(pid=None):
    """pid 가 살아 있는 동안(없으면 이 프로세스가 끝날 때까지) 컴퓨터가 잠들지 않게."""
    pid = pid or os.getpid()
    if IS_MAC:
        c = "/usr/bin/caffeinate"
        if os.path.exists(c):
            try:
                subprocess.Popen([c, "-i", "-m", "-s", "-w", str(pid)], stdout=subprocess.DEVNULL,
                                 stderr=subprocess.DEVNULL, start_new_session=True)
            except Exception:
                pass
    elif IS_WIN:
        def loop():
            import ctypes
            ES = 0x80000000 | 0x00000001              # ES_CONTINUOUS | ES_SYSTEM_REQUIRED
            k = ctypes.windll.kernel32
            while pid == os.getpid() or pid_alive(pid):
                k.SetThreadExecutionState(ES)
                time.sleep(30)
            k.SetThreadExecutionState(0x80000000)
        threading.Thread(target=loop, daemon=True).start()


# ---------- 인코더 ----------
def _encoders():
    try:
        return run_quiet(["ffmpeg", "-hide_banner", "-encoders"], capture_output=True, text=True).stdout
    except Exception:
        return ""


def _works(codec, pix):
    """하드웨어 인코더가 이 컴퓨터에서 실제로 되는지 1초짜리로 시험"""
    r = run_quiet(["ffmpeg", "-v", "error", "-f", "lavfi", "-i", "color=black:s=1280x720:d=0.2", "-c:v", codec,
                   "-pix_fmt", pix, "-f", "null", "-"], capture_output=True, text=True)
    return r.returncode == 0


_MAC_HW = {}                                          # (코덱, 픽셀 형식) → 이번 실행에서 되는지


def _pick(kind):
    """kind = 'hevc10' | 'hevc8' | 'h264' → (코덱 이름, 픽셀 형식) — 결과는 logs/encoders.json 에 기억"""
    ten = kind == "hevc10"
    if IS_MAC:
        # 맥의 하드웨어 인코더는 실행 환경마다 다르다: GPT(Codex)처럼 샌드박스 안에서 도는 편집 엔진은 VideoToolbox 를 못 쓴다.
        # 그래서 파일에 기억하지 않고 실행할 때마다 한 번 시험해서, 안 되면 소프트웨어 인코더로 렌더한다 (느리지만 원본에서 제대로 만든다).
        res = ("hevc_videotoolbox", "p010le") if kind.startswith("hevc") else ("h264_videotoolbox", "yuv420p")
        if not ten and kind == "hevc8":
            res = ("hevc_videotoolbox", "yuv420p")
        if res not in _MAC_HW:
            _MAC_HW[res] = _works(*res)
        if not _MAC_HW[res]:
            if kind.startswith("hevc") and "libx265" in _encoders():
                return ("libx265", "yuv420p10le" if ten else "yuv420p")
            return ("libx264", "yuv420p")
        return res
    cache = {}
    try:
        cache = json.loads(_CACHE.read_text("utf-8"))
    except Exception:
        pass
    if kind in cache:
        return tuple(cache[kind])
    if not IS_MAC:
        encs = _encoders()
        if not encs:                                  # ffmpeg 를 못 찾음 → 기억하지 않고 소프트웨어 인코더로 (설치 후 다시 고름)
            return ("libx265", "yuv420p10le" if ten else "yuv420p") if kind.startswith("hevc") else ("libx264", "yuv420p")
        base = "hevc" if kind.startswith("hevc") else "h264"
        pix = "p010le" if ten else ("nv12" if IS_WIN else "yuv420p")
        res = None
        for hw in (["nvenc", "qsv", "amf"] if IS_WIN else ["nvenc", "vaapi"]):
            c = f"{base}_{hw}"
            if c in encs and _works(c, pix):
                res = (c, pix)
                break
        if not res:
            res = ("libx265", "yuv420p10le" if ten else "yuv420p") if base == "hevc" else ("libx264", "yuv420p")
    cache[kind] = list(res)
    try:
        _CACHE.parent.mkdir(exist_ok=True)
        _CACHE.write_text(json.dumps(cache), "utf-8")
    except Exception:
        pass
    return res


def hevc_args(bitrate="45M", pix_fmt="yuv420p"):
    """최종 영상용 HEVC 인코더 인자. pix_fmt 이 10bit(…10le) 면 10bit 로."""
    ten = "10" in pix_fmt
    codec, pix = _pick("hevc10" if ten else "hevc8")
    prof = ["-profile:v", "main10"] if ten else []
    if codec == "hevc_videotoolbox":
        return ["-c:v", codec, *prof, "-b:v", bitrate, "-pix_fmt", pix_fmt]
    if codec.startswith("libx265"):
        return ["-c:v", codec, "-preset", "fast", "-b:v", bitrate, "-maxrate", bitrate, "-bufsize", bitrate,
                "-pix_fmt", pix, "-x265-params", "log-level=error", *prof]
    if codec.endswith("_nvenc"):
        return ["-c:v", codec, "-preset", "p5", "-rc", "vbr", "-b:v", bitrate, *prof, "-pix_fmt", pix]
    return ["-c:v", codec, "-b:v", bitrate, *prof, "-pix_fmt", pix]


def h264_proxy_args():
    codec, pix = _pick("h264")
    if codec == "libx264":
        return ["-c:v", codec, "-preset", "veryfast", "-b:v", "6M", "-maxrate", "8M", "-bufsize", "12M",
                "-profile:v", "high", "-pix_fmt", "yuv420p"]
    return ["-c:v", codec, "-b:v", "6M", "-maxrate", "8M", "-profile:v", "high", "-pix_fmt", "yuv420p"]


def hwaccel_args(enabled=True):
    """원본 디코딩 가속 (맥만. 윈도우는 그래픽카드마다 달라 끄고 소프트웨어로 — 안정성 우선)"""
    if not (enabled and IS_MAC):
        return []
    k = ("h264_videotoolbox", "yuv420p")               # 샌드박스 안(GPT 등)에서는 하드웨어를 못 쓴다 → 소프트웨어로 읽는다
    if k not in _MAC_HW:
        _MAC_HW[k] = _works(*k)
    return ["-hwaccel", "videotoolbox"] if _MAC_HW[k] else []


def ff_filter_path(p) -> str:
    """ffmpeg 필터 안(file='...')에 넣을 경로. 원래 경로를 그대로 넘긴다 (미리 바꾼 경로를 넘겨도 같은 결과).
    윈도우 C:\\... 는 C\\:/... 로, 경로 안의 콜론(맥 Finder 의 "/" 이름)과 작은따옴표도 필터가 읽을 수 있게 바꾼다."""
    s = str(p).replace("\\:", ":").replace("\\'", "'")     # 예전 방식으로 미리 바꿔 넘긴 경로는 되돌려 놓고 한 번만 바꾼다
    if IS_WIN:
        s = s.replace("\\", "/")
    s = s.replace(":", "\\:")
    return s.replace("'", "\\'\\''")          # 따옴표 안에서: \ + 닫고 + \' + 다시 열기 → 필터 옵션 단계에 \' 로 넘어간다


def fix_ssl():
    """맥에 python.org 파이썬을 깔고 인증서 설치를 안 한 경우 https 가 전부 막힌다 (CERTIFICATE_VERIFY_FAILED).
    인증서 묶음이 비어 있으면 certifi 나 맥에 들어 있는 묶음(/etc/ssl/cert.pem)을 쓰게 한다."""
    if not IS_MAC or os.environ.get("SSL_CERT_FILE"):
        return ""
    try:
        import ssl
        if ssl.create_default_context().cert_store_stats().get("x509_ca", 0) > 0:
            return ""
    except Exception:
        return ""
    cands = []
    try:
        import certifi
        cands.append(certifi.where())
    except Exception:
        pass
    cands += ["/etc/ssl/cert.pem", "/opt/homebrew/etc/openssl@3/cert.pem", "/usr/local/etc/openssl@3/cert.pem", "/opt/homebrew/etc/ca-certificates/cert.pem"]
    for c in cands:
        if os.path.isfile(c) and os.path.getsize(c) > 1000:
            os.environ["SSL_CERT_FILE"] = c
            return c
    return ""


fix_ssl()


def venv_python(root: Path):
    """_build/reels_venv 의 파이썬 (있으면)"""
    p = root / "_build" / "reels_venv" / ("Scripts/python.exe" if IS_WIN else "bin/python")
    return str(p) if p.exists() else sys.executable


def capcut_draft_dir():
    """캡컷 프로젝트(초안) 폴더. 환경변수 CUTCAKE_CAPCUT_DIR 로 바꿀 수 있다. 없으면 None."""
    env = os.environ.get("CUTCAKE_CAPCUT_DIR")
    cands = [env] if env else []
    if IS_WIN:
        la = os.environ.get("LOCALAPPDATA", str(Path.home() / "AppData" / "Local"))
        cands += [os.path.join(la, "CapCut", "User Data", "Projects", "com.lveditor.draft")]
    else:
        cands += [str(Path.home() / "Movies" / "CapCut" / "User Data" / "Projects" / "com.lveditor.draft")]
    for c in cands:
        if c and os.path.isdir(c):
            return c
    return None


# ---------- 리뷰 화면 열기 ----------
UI_HOST = "cutcake.localhost"          # 크롬·엣지·파이어폭스는 *.localhost 를 이 컴퓨터로 연결한다


def _app_browser():
    """주소창 없는 전용 창(--app)을 띄울 수 있는 브라우저 경로. 없으면 None."""
    cands = []
    if sys.platform == "win32":
        bases = [os.environ.get(k) for k in ("PROGRAMFILES", "PROGRAMFILES(X86)", "LOCALAPPDATA")]
        for rel in ("Google/Chrome/Application/chrome.exe", "Microsoft/Edge/Application/msedge.exe"):
            cands += [Path(b) / rel for b in bases if b]
    elif sys.platform == "darwin":
        for name in ("Google Chrome", "Microsoft Edge", "Brave Browser"):
            cands += [Path("/Applications") / (name + ".app"), Path.home() / "Applications" / (name + ".app")]
    for c in cands:
        try:
            if c.exists():
                return str(c)
        except OSError:
            pass
    return None


def ui_url(path="/", port=8765, nice=None):
    if nice is None:
        nice = sys.platform == "win32"
    return f"http://{UI_HOST if nice else '127.0.0.1'}:{port}{path}"


def open_ui(path="/", port=8765):
    """리뷰 화면을 연다. 크롬·엣지가 있으면 주소창 없는 전용 창으로, 없으면 기본 브라우저로. 연 주소를 돌려준다."""
    if os.environ.get("CUTCAKE_PLAIN_BROWSER") != "1":
        app = mac_native_app()
        if app:                                   # 맥: CutCake 전용 창 (독에 CutCake 로 보인다)
            try:
                subprocess.Popen(["open", "-a", app, "--args", path], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
                return ui_url(path, port, nice=False)
            except Exception:
                pass
        b = _app_browser()
        if b:
            url = ui_url(path, port, nice=True)
            try:
                if sys.platform == "darwin":
                    subprocess.Popen(["open", "-na", b, "--args", "--app=" + url],
                                     stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
                else:
                    subprocess.Popen([b, "--app=" + url], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                                     creationflags=0x00000008 | 0x00000200)   # 서버가 꺼져도 창은 남는다
                return url
            except Exception:
                pass
    import webbrowser
    url = ui_url(path, port)
    webbrowser.open(url)
    return url


# ---------- 맥: 실행 아이콘 ----------
_MAC_PLIST = """<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0"><dict>
  <key>CFBundleName</key><string>CutCake</string>
  <key>CFBundleIdentifier</key><string>com.cutcakeai.open</string>
  <key>CFBundleExecutable</key><string>CutCake</string>
  <key>CFBundleIconFile</key><string>cutcake</string>
  <key>CFBundlePackageType</key><string>APPL</string>
  <key>CFBundleShortVersionString</key><string>%s</string>
  <key>LSUIElement</key><true/>
</dict></plist>
"""
# 전용 창 앱(Review/bin/CutCakeWindow 가 있을 때): 자기 창을 가진 진짜 앱이라 독·앱 전환기에 CutCake 로 보인다
_MAC_PLIST_NATIVE = """<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0"><dict>
  <key>CFBundleName</key><string>CutCake</string>
  <key>CFBundleDisplayName</key><string>CutCake</string>
  <key>CFBundleIdentifier</key><string>com.cutcakeai.app</string>
  <key>CFBundleExecutable</key><string>CutCake</string>
  <key>CFBundleIconFile</key><string>cutcake</string>
  <key>CFBundlePackageType</key><string>APPL</string>
  <key>CFBundleShortVersionString</key><string>%s</string>
  <key>CFBundleVersion</key><string>%s</string>
  <key>LSMinimumSystemVersion</key><string>11.0</string>
  <key>NSHighResolutionCapable</key><true/>
  <key>NSPrincipalClass</key><string>NSApplication</string>
  <key>CFBundleDevelopmentRegion</key><string>en</string>
  <key>CFBundleLocalizations</key><array><string>ko</string><string>en</string></array>
  <key>CFBundleAllowMixedLocalizations</key><true/>
  <key>NSAppTransportSecurity</key><dict>
    <key>NSAllowsLocalNetworking</key><true/>
    <key>NSAllowsArbitraryLoadsInWebContent</key><true/>
  </dict>
</dict></plist>
"""


def _is_native(exe: Path):
    """실행 파일이 스크립트(#!)가 아니라 전용 창 프로그램인가"""
    try:
        with open(exe, "rb") as f:
            return f.read(2) != b"#!"
    except OSError:
        return False


def mac_installed_app():
    """dmg 로 설치한 CutCake 앱(서명된 앱, 안에 키트 묶음이 들어 있다) 경로. 없으면 None."""
    if not IS_MAC:
        return None
    for base in (Path("/Applications"), Path.home() / "Applications"):
        app = base / "CutCake.app"
        try:
            if (app / "Contents" / "Resources" / "kit.zip").is_file() and (app / "Contents" / "MacOS" / "CutCake").exists():
                return str(app)
        except OSError:
            pass
    return None


def mac_native_app():
    """전용 창으로 열 CutCake.app 경로 (dmg 로 설치한 앱 → 응용 프로그램 → 바탕화면 순). 없으면 None."""
    if not IS_MAC:
        return None
    inst = mac_installed_app()
    if inst:
        return inst
    for base in (Path.home() / "Applications", Path.home() / "Desktop"):
        exe = base / "CutCake.app" / "Contents" / "MacOS" / "CutCake"
        if exe.exists() and _is_native(exe):
            return str(base / "CutCake.app")
    return None


def _write_mac_app(app: Path, root: Path, version, native_bin, script):
    """CutCake.app 을 만든다(또는 전용 창으로 바꾼다). native_bin 이 있으면 전용 창, 없으면 예전처럼 여는 스크립트."""
    import shutil
    (app / "Contents" / "MacOS").mkdir(parents=True, exist_ok=True)
    (app / "Contents" / "Resources").mkdir(parents=True, exist_ok=True)
    exe = app / "Contents" / "MacOS" / "CutCake"
    if native_bin:
        tmp = exe.with_name("CutCake.new")
        shutil.copyfile(native_bin, tmp)
        os.chmod(tmp, 0o755)
        os.replace(tmp, exe)
        (app / "Contents" / "Resources" / "root.txt").write_text(str(root), "utf-8")
        (app / "Contents" / "Info.plist").write_text(_MAC_PLIST_NATIVE % (version or "1.0", version or "1.0"), "utf-8")
    else:
        exe.write_bytes(script)
        os.chmod(exe, 0o755)
        (app / "Contents" / "Info.plist").write_text(_MAC_PLIST % (version or "1.0"), "utf-8")
    icns = app / "Contents" / "Resources" / "cutcake.icns"
    if not icns.exists():
        try:
            import base64
            import appicon
            icns.write_bytes(base64.b64decode(appicon.ICNS_B64))
        except Exception:
            pass
    for cmd in (["xattr", "-dr", "com.apple.quarantine", str(app)], ["touch", str(app)]):   # 내려받은 파일 표시를 지우고, 아이콘·종류가 새로 읽히게
        try:
            subprocess.run(cmd, capture_output=True, timeout=10)
        except Exception:
            pass


def ensure_mac_launcher(root: Path, state_dir: Path, version=""):
    """맥에 CutCake 실행 아이콘을 만든다: 바탕화면, 응용 프로그램, 작업 폴더.
    자리마다 한 번만 만든다 — 사용자가 지운 아이콘을 다시 만들지 않는다. 만든 자리 목록을 돌려준다.
    전용 창 프로그램(Review/bin/CutCakeWindow)이 있으면 그것으로 만들고, 예전에 스크립트로 만들어 둔 아이콘도 전용 창으로 바꾼다."""
    if not IS_MAC:
        return []
    made = []
    try:
        script = (root / "Review" / "CutCake 열기.command").read_bytes()
        nb = root / "Review" / "bin" / "CutCakeWindow"
        native_bin = nb if nb.is_file() and nb.stat().st_size > 10000 else None
        mark = Path(state_dir) / "launcher_made.json"
        try:
            done = set(json.loads(mark.read_text("utf-8")))
        except Exception:
            done = set()
        spots = {"desktop": Path.home() / "Desktop", "apps": Path.home() / "Applications", "work": Path(root)}
        installed = mac_installed_app()             # dmg 로 설치한 앱이 있으면 아이콘을 새로 만들지 않는다 (그 앱이 곧 아이콘이다)
        for key, base in spots.items():
            app = base / "CutCake.app"
            exe = app / "Contents" / "MacOS" / "CutCake"
            try:
                if installed and (str(app) == installed or not exe.exists()):
                    continue                        # 서명된 앱은 건드리지 않는다. 없는 자리에 새로 만들지도 않는다.
                if exe.exists():
                    old = False
                    if native_bin and _is_native(exe):          # 전용 창 프로그램이 새로 왔으면 바꾼다
                        old = exe.stat().st_size != native_bin.stat().st_size or exe.read_bytes() != native_bin.read_bytes()
                    if native_bin and not old and _is_native(exe):    # 앱 정보(언어 등)가 바뀌었으면 다시 쓴다
                        try:
                            want = _MAC_PLIST_NATIVE % (version or "1.0", version or "1.0")
                            old = (app / "Contents" / "Info.plist").read_text("utf-8") != want
                        except Exception:
                            old = True
                    if native_bin and (not _is_native(exe) or old):
                        _write_mac_app(app, root, version, native_bin, script)
                        made.append(key)
                elif key not in done:
                    _write_mac_app(app, root, version, native_bin, script)
                    made.append(key)
            except Exception:
                pass                                  # 바탕화면은 맥 보안 설정에 막힐 수 있다 — 다시 시도하지 않는다
            done.add(key)
        try:
            mark.parent.mkdir(parents=True, exist_ok=True)
            mark.write_text(json.dumps(sorted(done)), "utf-8")
        except Exception:
            pass
    except Exception:
        pass
    return made
