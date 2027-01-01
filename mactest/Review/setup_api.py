"""시작하기 화면(/setup) 뒤쪽 — 터미널 없이 Claude 로그인, 새 프로젝트, 설치 확인을 버튼으로.

server.py 가 /setup 과 /api/setup/* 를 여기로 넘긴다. 맥·윈도우 공통.
"""
import json
import os
import re
import subprocess
import sys
import threading
import time
from pathlib import Path

import platform_util as plat
import engines

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
SETTINGS = HERE / "settings.json"
_find_claude = None
_login = {"proc": None, "out": "", "url": "", "started": 0}
_auth = {"t": 0, "v": None}
_selftest = {"proc": None}


def init(find_claude):
    global _find_claude
    _find_claude = find_claude


def _settings():
    try:
        return json.loads(SETTINGS.read_text("utf-8"))
    except Exception:
        return {}


def _save_settings(**kw):
    s = _settings()
    s.update(kw)
    SETTINGS.write_text(json.dumps(s, ensure_ascii=False, indent=1), "utf-8")


def _ca(env):
    """보안 프로그램이 연결을 검사하는 컴퓨터에서도 Claude 가 연결되게 컴퓨터의 인증서 묶음을 넘긴다 (netget.node_env)."""
    try:
        import netget
        netget.node_env(env)
    except Exception:
        pass
    return env


def _env():
    env = _ca({**os.environ, "PYTHONUTF8": "1"})
    return with_token(env)


# ---------- 자동 작업용 1년 토큰 (claude setup-token) ----------
# claude auth login 은 몇 주마다 만료돼서, 피드백 반영 같은 무인 작업은 1년짜리 토큰으로 돌린다.
# 토큰은 이 컴퓨터 사용자 폴더(맥: ~/Library/Application Support/CutCake, 윈도우: %APPDATA%\CutCake)에만 저장.
TOKEN_DAYS = 365
_tok = {"proc": None, "fd": None, "out": "", "url": "", "started": 0, "error": "", "done_at": 0}
_ANSI = re.compile(r"\x1b\][^\x07\x1b]*(?:\x07|\x1b\\)|\x1b\[[0-9;?<>=]*[ -/]*[@-~]|\x1b[@-Z\\-_]")
_TOKEN_RE = re.compile(r"sk-ant-oat\d\d-[A-Za-z0-9_\-]{20,}")


def _token_file():
    import license as lic
    return Path(lic.STATE_DIR) / "claude_token.json"


def load_token():
    try:
        d = json.loads(_token_file().read_text("utf-8"))
        if d.get("token") and time.time() - float(d.get("created", 0)) < TOKEN_DAYS * 86400:
            return d
    except Exception:
        pass
    return None


def with_token(env):
    """Claude 를 실행할 환경에 1년 토큰을 넣는다 (있을 때만)."""
    d = load_token()
    if d and not env.get("CLAUDE_CODE_OAUTH_TOKEN"):
        env = {**env, "CLAUDE_CODE_OAUTH_TOKEN": d["token"]}
    return env


def _save_token(tok):
    f = _token_file()
    f.parent.mkdir(parents=True, exist_ok=True)
    tmp = f.with_suffix(".tmp")
    tmp.write_text(json.dumps({"token": tok, "created": time.time()}), "utf-8")
    try:
        os.chmod(tmp, 0o600)
    except OSError:
        pass
    os.replace(tmp, f)
    _auth["t"] = 0
    _tok.update(done_at=time.time(), error="")


def token_info():
    d = load_token()
    p = _tok["proc"]
    running = bool(p and _alive(p))
    info = {"has": bool(d), "running": running, "url": _tok["url"], "error": _tok["error"],
            "needs_code": running and time.time() - _tok["started"] > 20}
    if d:
        left = int((float(d["created"]) + TOKEN_DAYS * 86400 - time.time()) // 86400)
        info.update(days_left=left, until=time.strftime("%Y-%m-%d", time.localtime(float(d["created"]) + TOKEN_DAYS * 86400)))
    return info


def _alive(p):
    try:
        return p.isalive() if hasattr(p, "isalive") else p.poll() is None
    except Exception:
        return False


def _tok_feed(chunk):
    _tok["out"] = (_tok["out"] + chunk)[-20000:]
    clean = _ANSI.sub("", _tok["out"])
    m = re.search(r"https://claude\.ai/oauth/authorize\S+", clean)
    if m and not _tok["url"]:
        _tok["url"] = m.group(0)
        if plat.IS_WIN:                              # 윈도우 가상 터미널 안의 claude 는 브라우저를 못 열 때가 있어 직접 연다
            try:
                import webbrowser
                webbrowser.open(_tok["url"])
            except Exception:
                pass
    t = _TOKEN_RE.search(clean)                     # 터미널을 400칸으로 열어 토큰이 한 줄로 나옴
    if t and not load_token():
        _save_token(t.group(0))


def token_start():
    """claude setup-token 을 화면 없는 가상 터미널에서 실행. 브라우저 승인만 하면 토큰을 받아 저장한다."""
    p = _tok["proc"]
    if p and _alive(p):
        return {"ok": True, "url": _tok["url"]}
    exe = _find_claude() if _find_claude else None
    if not exe:
        return {"error": "Claude Code 가 아직 설치되지 않았습니다. 시작하기 화면에서 설치가 끝난 뒤 다시 눌러 주십시오.", "need_install": True}
    env = _ca({**os.environ, "PYTHONUTF8": "1", "COLUMNS": "400", "LINES": "60", "TERM": "xterm-256color"})
    env.pop("CLAUDE_CODE_OAUTH_TOKEN", None)
    _tok.update(out="", url="", started=time.time(), error="")
    if plat.IS_WIN:
        try:
            from winpty import PtyProcess                    # pywinpty (설치 파일에 들어 있음)
        except Exception:
            return {"error": "이 설치본에는 자동 토큰 기능이 없습니다. 'Claude 로그인'을 써 주십시오.", "fallback": True}
        p = PtyProcess.spawn([exe, "setup-token"], dimensions=(60, 400), env=env)
        _tok.update(proc=p, fd=None)

        def reader():
            while True:
                try:
                    ch = p.read(4096)
                except Exception:
                    break
                if not ch:
                    if not p.isalive():
                        break
                    time.sleep(0.05)
                    continue
                _tok_feed(ch)
            _tok_finish()
    else:
        import fcntl
        import pty
        import struct
        import termios
        master, slave = pty.openpty()
        fcntl.ioctl(slave, termios.TIOCSWINSZ, struct.pack("HHHH", 60, 400, 0, 0))
        p = subprocess.Popen([exe, "setup-token"], stdin=slave, stdout=slave, stderr=slave, env=env,
                             start_new_session=True, close_fds=True)
        os.close(slave)
        _tok.update(proc=p, fd=master)

        def reader():
            while True:
                try:
                    b = os.read(master, 4096)
                except OSError:
                    break
                if not b:
                    break
                _tok_feed(b.decode("utf-8", errors="replace"))
            try:
                p.wait(timeout=5)
            except Exception:
                pass
            _tok_finish()
    threading.Thread(target=reader, daemon=True).start()
    for _ in range(60):                                      # 승인 주소가 나올 때까지 잠깐 (브라우저는 claude 가 직접 연다)
        if _tok["url"] or not _alive(p):
            break
        time.sleep(0.25)
    return {"ok": True, "url": _tok["url"]}


def _tok_finish():
    if not load_token() or (_tok["done_at"] < _tok["started"]):
        if not _TOKEN_RE.search(_ANSI.sub("", _tok["out"])):
            tail = _ANSI.sub("", _tok["out"]).strip().splitlines()[-1:] or [""]
            _tok["error"] = ("토큰을 받지 못했습니다. 다시 눌러 주십시오. " + tail[0][:120]).strip()
    try:
        if _tok["fd"] is not None:
            os.close(_tok["fd"])
    except OSError:
        pass
    _tok["fd"] = None


def token_code(code):
    p = _tok["proc"]
    if not (p and _alive(p)):
        return {"error": "승인 창이 닫혔습니다. 다시 눌러 주십시오."}
    code = code.strip()
    if not code:
        return {"error": "브라우저에 나온 코드를 붙여넣어 주십시오."}

    def send(txt):
        if _tok["fd"] is not None:
            os.write(_tok["fd"], txt.encode())
        else:
            p.write(txt)
    try:
        # 코드와 Enter 를 따로 보낸다. 한 번에 보내면 윈도우 가상 터미널에서는 붙여넣기로만 들어가고 Enter 가 안 눌린다.
        send(code)
        time.sleep(0.6)
        send("\r")
    except Exception as e:
        return {"error": str(e)}
    for i in range(80):                                     # 최대 20초
        if load_token() or not _alive(p):
            break
        if i == 24:                                         # 6초 지나도 그대로면 Enter 를 한 번 더
            try:
                send("\r")
            except Exception:
                pass
        time.sleep(0.25)
    if not load_token():
        clean = _TOKEN_RE.sub("[token]", _ANSI.sub("", _tok["out"])).replace(code, "[code]")
        tail = [ln.strip() for ln in clean.splitlines() if ln.strip()][-2:]
        _tok["error"] = ("연결이 끝나지 않았습니다. ‘Claude 연결 (1년)’을 다시 눌러 주십시오. " + " / ".join(tail)[:160]).strip()
        try:
            (HERE / "logs").mkdir(exist_ok=True)
            (HERE / "logs" / "token.log").write_text(clean[-4000:], "utf-8")   # 확인용 (토큰·코드는 가림)
        except Exception:
            pass
    return {"ok": bool(load_token()), **token_info()}


def token_clear():
    try:
        _token_file().unlink()
    except FileNotFoundError:
        pass
    _auth["t"] = 0
    return {"ok": True, **token_info()}


def auth_status(force=False):
    """claude auth status --json (10초 기억)"""
    if not force and time.time() - _auth["t"] < 10 and _auth["v"] is not None:
        return _auth["v"]
    exe = _find_claude() if _find_claude else None
    v = {"installed": bool(exe), "loggedIn": False}
    if exe:
        try:
            r = subprocess.run([exe, "auth", "status", "--json"], capture_output=True, text=True, encoding="utf-8",
                               errors="replace", timeout=30, env=_env())
            d = json.loads(r.stdout[r.stdout.find("{"):]) if "{" in r.stdout else {}
            v.update(loggedIn=bool(d.get("loggedIn")), email=d.get("email") or d.get("account", {}).get("email", ""),
                     method=d.get("authMethod", ""))
        except Exception as e:
            v["error"] = str(e)[:200]
    _auth.update(t=time.time(), v=v)
    return v


# ---------- Claude Code 자동 설치 (없으면 시작하기 화면이 창 없이 설치) ----------
_cinst = {"proc": None, "started": 0, "error": "", "detail": "", "tried": False}
CINST_LOG = HERE / "logs" / "claude_install.log"


def claude_install_start(force=False):
    """공식 설치 스크립트로 Claude Code 를 설치한다 (윈도우: install.ps1, 맥: install.sh). 창은 뜨지 않음."""
    p = _cinst["proc"]
    if p and p.poll() is None:
        return {"ok": True, "running": True}
    if _find_claude and _find_claude():
        return {"ok": True, "installed": True}
    if _cinst["tried"] and not force:
        return {"ok": False, "error": _cinst["error"]}
    (HERE / "logs").mkdir(exist_ok=True)
    if plat.IS_WIN:
        cmd = ["powershell.exe", "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass", "-WindowStyle", "Hidden", "-Command",
               "[Net.ServicePointManager]::SecurityProtocol = [Net.SecurityProtocolType]::Tls12; "
               "$ProgressPreference='SilentlyContinue'; irm https://claude.ai/install.ps1 | iex"]
    else:
        cmd = ["/bin/bash", "-c", "set -o pipefail; curl -fsSL https://claude.ai/install.sh | bash"]
    log = open(CINST_LOG, "w", encoding="utf-8", errors="replace")
    log.write(time.strftime("%Y-%m-%d %H:%M:%S") + " Claude Code 설치 시작\n"); log.flush()
    try:
        p = subprocess.Popen(cmd, stdout=log, stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL, env=_env(), **plat.popen_kwargs())
    except OSError as e:
        _cinst.update(error="설치 프로그램을 실행하지 못했습니다.", detail=str(e)[:200], tried=True)
        return {"ok": False, "error": _cinst["error"]}
    _cinst.update(proc=p, started=time.time(), error="", detail="", tried=True)

    def wait():
        rc = p.wait()
        log.close()
        _auth["t"] = 0
        if _find_claude and _find_claude():
            _cinst["error"] = ""
        else:
            tail = [ln.strip() for ln in CINST_LOG.read_text("utf-8", errors="replace").splitlines()
                    if ln.strip() and "설치 시작" not in ln][-3:]
            _cinst["error"] = "설치하지 못했습니다."
            _cinst["detail"] = (f"코드 {rc} · " + " / ".join(tail))[:300]
    threading.Thread(target=wait, daemon=True).start()
    return {"ok": True, "running": True}


def claude_install_status():
    p = _cinst["proc"]
    return {"running": bool(p and p.poll() is None), "error": _cinst["error"], "detail": _cinst["detail"], "tried": _cinst["tried"],
            "seconds": int(time.time() - _cinst["started"]) if _cinst["started"] else 0}


def status():
    import license as lic
    p = _login["proc"]
    s = _settings()
    return {
        "platform": "win" if plat.IS_WIN else ("mac" if plat.IS_MAC else "other"),
        "workdir": str(ROOT),
        "claude": auth_status(),
        "claude_install": claude_install_status(),
        "engines": engines.overview(auth_status()),
        "token": token_info(),
        "login": {"running": bool(p and p.poll() is None), "url": _login["url"],
                  "needs_code": bool(p and p.poll() is None) and time.time() - _login["started"] > 20},   # 20초 넘게 안 끝나면 코드 붙여넣기 칸을 보여 줌
        "capcut": plat.capcut_draft_dir() or "",
        "license": lic.status(),
        "folder_added": bool(s.get("folder_added")),
        "projects": sorted([d.name for d in (ROOT / "RAW Footage").iterdir() if d.is_dir() and not d.name.startswith(("_", "."))])
        if (ROOT / "RAW Footage").is_dir() else [],
    }


def login_start():
    p = _login["proc"]
    if p and p.poll() is None:
        return {"ok": True, "url": _login["url"]}
    exe = _find_claude() if _find_claude else None
    if not exe:
        return {"error": "Claude Code 가 아직 설치되지 않았습니다. 시작하기 화면에서 설치가 끝난 뒤 다시 눌러 주십시오.", "need_install": True}
    p = subprocess.Popen([exe, "auth", "login"], stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                         text=True, encoding="utf-8", errors="replace", env=_env(), **plat.popen_kwargs())
    _login.update(proc=p, out="", url="", started=time.time())

    def reader():
        for ch in iter(lambda: p.stdout.read(1), ""):
            _login["out"] += ch
            m = re.search(r"https://\S+oauth\S+", _login["out"])
            if m:
                _login["url"] = m.group(0)
        _auth["t"] = 0                              # 끝나면 상태 다시 확인
        if p.wait() == 0:
            _login["done_at"] = time.time()         # 로그인 기다리던 반영 작업이 바로 이어서 시작
    threading.Thread(target=reader, daemon=True).start()
    for _ in range(40):                             # 주소가 나올 때까지 잠깐 기다림 (브라우저는 claude 가 직접 연다)
        if _login["url"] or p.poll() is not None:
            break
        time.sleep(0.25)
    return {"ok": True, "url": _login["url"]}


def login_code(code):
    p = _login["proc"]
    if not (p and p.poll() is None):
        return {"error": "로그인 창이 닫혔습니다. 'Claude 로그인'을 다시 눌러 주십시오."}
    try:
        p.stdin.write(code.strip() + "\n")
        p.stdin.flush()
    except Exception as e:
        return {"error": str(e)}
    for _ in range(40):
        if p.poll() is not None:
            break
        time.sleep(0.25)
    _auth["t"] = 0
    return {"ok": True}


def open_path(p):
    p = str(p)
    if plat.IS_WIN:
        os.startfile(p)                                 # noqa: 윈도우 탐색기로 열기
    elif plat.IS_MAC:
        subprocess.Popen(["open", p])
    else:
        subprocess.Popen(["xdg-open", p])


def open_folder(which):
    p = {"root": ROOT, "raw": ROOT / "RAW Footage", "bgm": ROOT / "BGM", "exports": ROOT / "Exports",
         "capcut": plat.capcut_draft_dir() or ROOT}.get(which, ROOT)
    Path(p).mkdir(parents=True, exist_ok=True)
    open_path(p)
    return {"ok": True, "path": str(p)}


def new_project(name, kind=""):
    name = re.sub(r'[\\/:*?"<>|]', "-", (name or "").strip()).strip(". ")
    if not name:
        return {"error": "프로젝트 이름을 적어 주십시오"}
    kind = (kind or "").strip() or "1분 하이라이트"
    d = ROOT / "RAW Footage" / name
    d.mkdir(parents=True, exist_ok=True)
    msg = f"RAW Footage/{name} 원본으로 {kind} 편집해줘. BGM 폴더 음악 중에 분위기 맞는 걸로 골라줘."
    try:
        open_path(d)
    except Exception:
        pass
    return {"ok": True, "path": str(d), "message": msg}


def selftest_start():
    p = _selftest["proc"]
    if p and p.poll() is None:
        return {"ok": True}
    st = HERE / "selftest.py"
    if not st.exists():
        return {"error": "selftest.py 가 없습니다"}
    _selftest["proc"] = subprocess.Popen([sys.executable, str(st)], cwd=str(ROOT), stdout=subprocess.DEVNULL,
                                         stderr=subprocess.DEVNULL, env=_env(), **plat.popen_kwargs())
    return {"ok": True}


def selftest_log():
    p = _selftest["proc"]
    f = HERE / "logs" / "selftest.txt"
    return {"running": bool(p and p.poll() is None), "log": f.read_text("utf-8", errors="replace") if f.exists() else ""}


def handle_post(path, body):
    if path == "/api/setup/login":
        return login_start()
    if path == "/api/setup/token":
        return token_start()
    if path == "/api/setup/token_code":
        return token_code(body.get("code", ""))
    if path == "/api/setup/token_clear":
        return token_clear()
    if path == "/api/setup/code":
        return login_code(body.get("code", ""))
    if path == "/api/setup/open":
        return open_folder(body.get("which", "root"))
    if path == "/api/setup/project":
        return new_project(body.get("name", ""), body.get("kind", ""))
    if path == "/api/setup/folder_added":
        _save_settings(folder_added=bool(body.get("value", True)))
        return {"ok": True}
    if path == "/api/setup/selftest":
        return selftest_start()
    if path == "/api/setup/engine":
        return engines.set_current(body.get("engine", ""))
    if path == "/api/setup/engine_install":
        if body.get("what") == "agy":                       # Gemini 를 Google 구독으로 쓰기 위한 Antigravity CLI
            return engines.agy_install_start()
        return engines.install_start(body.get("engine", ""))
    if path == "/api/setup/gemini_mode":
        return engines.set_gemini_mode(body.get("mode", ""))
    if path == "/api/setup/engine_login":
        return engines.login_start(body.get("engine", ""))
    if path == "/api/setup/gemini_key":
        return engines.set_gemini_key(body.get("key", ""))
    if path == "/api/setup/claude_install":
        return claude_install_start(force=bool(body.get("force")))
    return None
