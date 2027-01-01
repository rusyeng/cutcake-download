"""편집 엔진 고르기 — Claude Code / GPT(Codex CLI) / Gemini(Antigravity CLI 또는 Gemini CLI).

Gemini 는 두 가지로 연결한다: Google 구독(AI Pro·Ultra) → Google 의 Antigravity CLI(agy), 결제를 등록한 API 키 → Gemini CLI.
(Gemini CLI 의 Google 계정 로그인은 2026년 6월에 Google 이 개인 계정에서 끝냈다.)

"피드백 반영" 버튼은 고른 엔진의 명령줄 도구를 창 없이 돌린다. 규칙은 CLAUDE.md 하나를 기준으로 두고,
GPT·Gemini 로 돌릴 때 같은 내용을 AGENTS.md(Codex가 읽음)·GEMINI.md(Gemini가 읽음)로 맞춰 둔다.

Codex·Gemini 는 Node.js 가 필요하다. 컴퓨터에 Node 20 이상이 없으면 nodejs.org 의 공식 파일을
이 컴퓨터 사용자 폴더(맥: ~/Library/Application Support/CutCake/engines, 윈도우: %LOCALAPPDATA%\\CutCake\\engines)에 받아서 쓴다.
"""
import glob
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import tarfile
import threading
import time
import urllib.request
import zipfile
from pathlib import Path

import platform_util as plat

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
SETTINGS = HERE / "settings.json"
LOG = HERE / "logs" / "engine_install.log"

ENGINES = {
    "claude": {"label": "Claude", "maker": "Anthropic", "pkg": None},
    "codex": {"label": "GPT", "maker": "OpenAI Codex", "pkg": "@openai/codex", "script": "bin/codex.js"},
    "gemini": {"label": "Gemini", "maker": "Google Gemini", "pkg": "@google/gemini-cli", "script": "bundle/gemini.js"},
}
RULE_FILES = {"codex": "AGENTS.md", "gemini": "GEMINI.md"}
NODE_MIRROR = os.environ.get("CUTCAKE_NODE_MIRROR", "https://nodejs.org/dist/latest-v22.x/")


def _base():
    if os.environ.get("CUTCAKE_ENGINES_DIR"):                      # 테스트용
        return Path(os.environ["CUTCAKE_ENGINES_DIR"])
    if plat.IS_WIN:
        return Path(os.environ.get("LOCALAPPDATA", str(Path.home() / "AppData" / "Local"))) / "CutCake" / "engines"
    if plat.IS_MAC:
        return Path.home() / "Library" / "Application Support" / "CutCake" / "engines"
    return Path.home() / ".local" / "share" / "CutCake" / "engines"


BASE = _base()
NODE_DIR = BASE / "node"
PREFIX = BASE / "npm"


def _state_dir():
    try:
        import license as lic
        return lic.STATE_DIR
    except Exception:
        return BASE.parent


# ---------- 설정 ----------
def _settings():
    try:
        return json.loads(SETTINGS.read_text("utf-8"))
    except Exception:
        return {}


def current():
    e = _settings().get("engine") or "claude"
    return e if e in ENGINES else "claude"


def set_current(name):
    if name not in ENGINES:
        return {"ok": False, "error": "모르는 엔진입니다."}
    s = _settings()
    s["engine"] = name
    SETTINGS.write_text(json.dumps(s, ensure_ascii=False, indent=1), "utf-8")
    _st.clear()
    return {"ok": True, "engine": name}


def label(name=None):
    return ENGINES[name or current()]["label"]


# ---------- Gemini API 키 (킷 폴더 밖, 이 컴퓨터 사용자 폴더에만) ----------
def _gkey_file():
    return _state_dir() / "gemini_key"


def gemini_key():
    if os.environ.get("GEMINI_API_KEY"):
        return os.environ["GEMINI_API_KEY"].strip()
    try:
        return _gkey_file().read_text("utf-8").strip()
    except Exception:
        return ""


def set_gemini_key(key):
    key = re.sub(r"\s+", "", (key or "")).strip("\"'`")      # 붙여 넣다 섞인 공백·줄바꿈·따옴표는 뺀다
    if not key:
        try:
            _gkey_file().unlink()
        except Exception:
            pass
        _st.clear()
        return {"ok": True, "cleared": True}
    if not re.fullmatch(r"[A-Za-z0-9_.\-]{20,200}", key):       # 예전 키(AIza…)와 새 키(AQ.…, 점이 들어간다) 모두
        return {"ok": False, "error": "키 모양이 다릅니다. AI Studio에서 받은 키를 그대로 붙여 넣어 주십시오."}
    f = _gkey_file()
    f.parent.mkdir(parents=True, exist_ok=True)
    f.write_text(key, "utf-8")
    try:
        os.chmod(f, 0o600)
    except Exception:
        pass
    _set_gemini_mode("key")
    _st.clear()
    return {"ok": True}


def _gemini_oauth():
    return (Path.home() / ".gemini" / "oauth_creds.json").exists()


def _gmode_file():
    return _state_dir() / "gemini_auth"


def _set_gemini_mode(mode):
    try:
        f = _gmode_file()
        f.parent.mkdir(parents=True, exist_ok=True)
        f.write_text(mode, "utf-8")
    except Exception:
        pass


# ---------- Antigravity CLI (agy) — Google 구독으로 Gemini 를 쓰는 길 ----------
def find_agy():
    """agy 실행 파일. 사용자가 Google 의 설치 스크립트로 깐 것을 찾는다."""
    c = os.environ.get("CUTCAKE_AGY")
    if c:
        return c if os.path.exists(c) else None
    cands = [shutil.which("agy")]
    home = Path.home()
    if plat.IS_WIN:
        la = Path(os.environ.get("LOCALAPPDATA", str(home / "AppData" / "Local")))
        cands += [la / "agy" / "bin" / "agy.exe", home / ".local" / "bin" / "agy.exe", la / "Programs" / "Antigravity" / "agy.exe", la / "Programs" / "antigravity-cli" / "agy.exe",
                  la / "Antigravity" / "bin" / "agy.exe", la / "Microsoft" / "WinGet" / "Links" / "agy.exe"]
    else:
        cands += [home / ".local" / "bin" / "agy", "/opt/homebrew/bin/agy", "/usr/local/bin/agy"]
    for x in cands:
        if x and os.path.exists(str(x)):
            return str(x)
    return None


def _agy_ok_file():
    return _state_dir() / "agy_ok"


def agy_ready():
    """agy 가 깔려 있고, 이 컴퓨터에서 로그인된 것을 한 번 확인했다 (시작하기 화면의 '연결 확인')."""
    return bool(find_agy()) and _agy_ok_file().exists()


def gemini_mode():
    """Gemini 를 무엇으로 연결했는지: "agy"(Google 구독 — Antigravity CLI) / "key"(API 키) / ""(아직).
    마지막에 고른 쪽을 따르고, 고른 적이 없으면 키가 있으면 키를 쓴다. (예전의 Google 계정 로그인은 이제 쓰지 않는다.)"""
    try:
        want = _gmode_file().read_text("utf-8").strip()
    except Exception:
        want = ""
    has_a, has_k = agy_ready(), bool(gemini_key())
    if want == "agy" and has_a:
        return "agy"
    if want == "key" and has_k:
        return "key"
    return "key" if has_k else "agy" if has_a else ""


# ---------- Node 찾기·받기 ----------
def _node_version(exe):
    try:
        r = plat.run_quiet([exe, "--version"], capture_output=True, text=True, timeout=15)
        m = re.match(r"v(\d+)", r.stdout.strip())
        return int(m.group(1)) if m else 0
    except Exception:
        return 0


def _our_node():
    p = NODE_DIR / ("node.exe" if plat.IS_WIN else "bin/node")
    return str(p) if p.exists() else None


def find_node():
    for exe in (_our_node(), shutil.which("node"), "/opt/homebrew/bin/node", "/usr/local/bin/node"):
        if exe and os.path.exists(exe) and _node_version(exe) >= 20:
            return exe
    return None


def _npm_cli(node):
    d = Path(node).parent
    for c in (d / "node_modules/npm/bin/npm-cli.js", d.parent / "lib/node_modules/npm/bin/npm-cli.js"):
        if c.exists():
            return str(c)
    return None


def _node_asset():
    import platform
    m = platform.machine().lower()
    arch = "arm64" if m in ("arm64", "aarch64") else "x64"
    if plat.IS_WIN:
        return f"win-{arch}.zip"
    if plat.IS_MAC:
        return f"darwin-{arch}.tar.gz"
    return f"linux-{arch}.tar.gz"


def _download_node(log):
    want = _node_asset()
    import netget
    sums = netget.fetch(NODE_MIRROR + "SHASUMS256.txt", timeout=40, limit=4 << 20, tries=4).decode()
    name = sha = None
    for ln in sums.splitlines():
        parts = ln.split()
        if len(parts) == 2 and parts[1].startswith("node-v") and parts[1].endswith(want):
            sha, name = parts
            break
    if not name:
        raise RuntimeError(f"Node 파일을 찾지 못했습니다 ({want})")
    log.write(f"Node 받는 중: {name}\n"); log.flush()
    BASE.mkdir(parents=True, exist_ok=True)
    tmp = BASE / (name + ".dl")
    netget.download(NODE_MIRROR + name, tmp, tries=5, timeout=60)      # 끊기면 받던 곳부터 이어서 받는다
    h = hashlib.sha256()
    with open(tmp, "rb") as f:
        for b in iter(lambda: f.read(1 << 20), b""):
            h.update(b)
    if h.hexdigest() != sha:
        tmp.unlink()
        raise RuntimeError("받은 Node 파일이 손상됐습니다")
    ex = BASE / "_node_extract"
    shutil.rmtree(ex, ignore_errors=True)
    if name.endswith(".zip"):
        with zipfile.ZipFile(tmp) as z:
            z.extractall(ex)
    else:
        with tarfile.open(tmp) as t:
            try:
                t.extractall(ex, filter="tar")
            except TypeError:
                t.extractall(ex)
    tmp.unlink()
    inner = next(ex.iterdir())
    shutil.rmtree(NODE_DIR, ignore_errors=True)
    shutil.move(str(inner), str(NODE_DIR))
    shutil.rmtree(ex, ignore_errors=True)
    log.write("Node 준비 끝\n"); log.flush()
    return _our_node()


# ---------- 엔진 찾기 ----------
def _script(name):
    sc = ENGINES[name]["script"]
    pk = ENGINES[name]["pkg"]
    for root in (PREFIX / "node_modules", PREFIX / "lib" / "node_modules"):
        p = root / pk / sc
        if p.exists():
            return str(p)
    # 사용자가 따로 설치해 둔 것 (npm -g)
    cands = []
    if plat.IS_WIN:
        cands.append(Path(os.environ.get("APPDATA", "")) / "npm" / "node_modules" / pk / sc)
    for pre in ("/opt/homebrew/lib/node_modules", "/usr/local/lib/node_modules", str(Path.home() / ".npm-global/lib/node_modules")):
        cands.append(Path(pre) / pk / sc)
    for c in cands:
        if c.exists():
            return str(c)
    return None


def set_gemini_mode(mode):
    """Gemini 연결 방식을 바꾼다 (둘 다 준비된 경우)."""
    if mode == "agy" and not agy_ready():
        return {"ok": False, "error": "Antigravity 연결을 먼저 확인해 주십시오."}
    if mode == "key" and not gemini_key():
        return {"ok": False, "error": "API 키를 먼저 넣어 주십시오."}
    if mode not in ("agy", "key"):
        return {"ok": False, "error": "모르는 방식입니다."}
    _set_gemini_mode(mode)
    _st.clear()
    return {"ok": True, "mode": mode}


def _node_cmd(name):
    """[node, 스크립트] — .cmd 를 거치지 않고 node 로 바로 실행 (윈도우 따옴표·한글 문제 피함)"""
    if name == "claude":
        return None
    node = find_node()
    sc = _script(name)
    return [node, sc] if node and sc else None


def command(name):
    """이 엔진을 돌리는 명령의 앞부분. Gemini 를 Google 구독으로 연결했으면 Antigravity 실행기."""
    if name == "gemini" and gemini_mode() == "agy":
        return [sys.executable, str(HERE / "agy_run.py"), "--agy", find_agy(), "--ok-file", str(_agy_ok_file())]
    return _node_cmd(name)


def _env(name):
    env = {**os.environ, "PYTHONUTF8": "1"}
    node = find_node()
    if node:
        env["PATH"] = str(Path(node).parent) + os.pathsep + env.get("PATH", "")
    if name == "gemini":
        if gemini_mode() == "agy":                 # Google 구독 — Antigravity CLI 가 자기 로그인을 쓴다. 키는 넘기지 않는다
            env.pop("GEMINI_API_KEY", None)
            env.pop("GOOGLE_GENAI_USE_GCA", None)
            a = find_agy()
            if a:
                env["PATH"] = str(Path(a).parent) + os.pathsep + env.get("PATH", "")
        elif gemini_key():
            env["GEMINI_API_KEY"] = gemini_key()
            env.pop("GOOGLE_GENAI_USE_GCA", None)
        env.setdefault("GEMINI_CLI_TRUST_WORKSPACE", "true")
    try:                                               # 보안 프로그램이 연결을 검사하는 컴퓨터에서도 AI 도구가 연결되게 (netget.node_env)
        import netget
        netget.node_env(env)
    except Exception:
        pass
    return env


def env_for(name, base_env):
    e = dict(base_env)
    extra = _env(name)
    for k in ("PATH", "GEMINI_API_KEY", "GEMINI_CLI_TRUST_WORKSPACE", "GOOGLE_GENAI_USE_GCA", "NODE_EXTRA_CA_CERTS"):
        if k in extra:
            e[k] = extra[k]
    if name == "gemini":
        for k in ("GEMINI_API_KEY", "GOOGLE_GENAI_USE_GCA"):
            if k not in extra:
                e.pop(k, None)
    return e


# ---------- 설치 ----------
_inst = {"name": "", "thread": None, "error": "", "error_en": "", "detail": "", "started": 0, "step": ""}


def install_status():
    t = _inst["thread"]
    return {"running": bool(t and t.is_alive()), "name": _inst["name"], "step": _inst["step"], "error": _inst["error"],
            "error_en": _inst.get("error_en", ""), "detail": _inst["detail"], "seconds": int(time.time() - _inst["started"]) if _inst["started"] else 0}


def install_start(name):
    if name not in ENGINES or name == "claude":
        return {"ok": False, "error": "설치할 수 없는 엔진입니다."}
    t = _inst["thread"]
    if t and t.is_alive():
        return {"ok": True, "running": True}
    if _node_cmd(name):
        return {"ok": True, "installed": True}
    _inst.update(name=name, error="", error_en="", detail="", started=time.time(), step="준비")

    def run():
        LOG.parent.mkdir(exist_ok=True)
        with open(LOG, "a", encoding="utf-8", errors="replace") as log:
            log.write(f"\n{time.strftime('%Y-%m-%d %H:%M:%S')} {ENGINES[name]['maker']} 설치 시작\n"); log.flush()
            try:
                node = find_node()
                if not node:
                    _inst["step"] = "Node 받는 중"
                    node = _download_node(log)
                npm = _npm_cli(node)
                if not npm:
                    raise RuntimeError("npm 을 찾지 못했습니다")
                _inst["step"] = "설치 중"
                PREFIX.mkdir(parents=True, exist_ok=True)
                import netget
                env = netget.node_env({**os.environ, "PATH": str(Path(node).parent) + os.pathsep + os.environ.get("PATH", "")})
                for attempt in (1, 2):                       # 받다가 끊기는 일이 잦아 한 번 더 해 본다
                    r = plat.run_quiet([node, npm, "install", "-g", "--prefix", str(PREFIX), "--no-fund", "--no-audit",
                                        "--fetch-retries", "3", "--fetch-timeout", "60000",
                                        ENGINES[name]["pkg"] + "@latest"], stdout=log, stderr=subprocess.STDOUT,
                                       stdin=subprocess.DEVNULL, env=env, timeout=900)
                    log.flush()
                    if _script(name):
                        break
                    log.write(f"npm 코드 {r.returncode} ({attempt}번째)\n"); log.flush()
                if not _script(name):
                    raise RuntimeError(f"npm 코드 {r.returncode}")
                log.write("설치 끝\n")
            except Exception as e:
                tail, whole = [], ""
                try:
                    lines = [ln.strip() for ln in LOG.read_text("utf-8", errors="replace").splitlines() if ln.strip()]
                    tail, whole = lines[-2:], "\n".join(lines[-40:])
                except Exception:
                    pass
                try:
                    import netget
                    ko, en = netget.explain(str(e) + "\n" + whole, ENGINES[name]["maker"] + " 연결 도구를", "the " + ENGINES[name]["maker"] + " tool")
                    _inst["error"], _inst["error_en"] = ko, en
                except Exception:
                    _inst["error"] = "설치하지 못했습니다."
                _inst["detail"] = (str(e) + " · " + " / ".join(tail))[:300]
                log.write(f"실패: {e}\n")
            finally:
                _inst["step"] = ""
                _st.clear()
    th = threading.Thread(target=run, daemon=True)
    _inst["thread"] = th
    th.start()
    return {"ok": True, "running": True}


# Google 의 공식 설치 스크립트. 주소가 /cli/ 아래로 옮겨져서 새 주소를 먼저 쓰고, 안 되면 옛 주소로 한 번 더 받는다.
AGY_INSTALL = {"sh": "set -o pipefail; curl -fsSL https://antigravity.google/cli/install.sh | bash || curl -fsSL https://antigravity.google/install.sh | bash",
               "ps": ("$ErrorActionPreference='Stop'; [Net.ServicePointManager]::SecurityProtocol=[Net.SecurityProtocolType]::Tls12; "
                      "try { $s = irm https://antigravity.google/cli/install.ps1 } catch { $s = irm https://antigravity.google/install.ps1 }; iex $s")}


def agy_install_start():
    """Google 의 공식 설치 스크립트로 Antigravity CLI 를 깐다 (사용자가 시작하기 화면에서 누른 경우에만)."""
    t = _inst["thread"]
    if t and t.is_alive():
        return {"ok": True, "running": True}
    if find_agy():
        return {"ok": True, "installed": True}
    _inst.update(name="agy", error="", detail="", started=time.time(), step="설치 중")

    def run():
        LOG.parent.mkdir(exist_ok=True)
        with open(LOG, "a", encoding="utf-8", errors="replace") as log:
            log.write(f"\n{time.strftime('%Y-%m-%d %H:%M:%S')} Antigravity CLI 설치 시작\n"); log.flush()
            try:
                cmd = (["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-Command", AGY_INSTALL["ps"]] if plat.IS_WIN
                       else ["/bin/bash", "-c", AGY_INSTALL["sh"]])
                r = plat.run_quiet(cmd, stdout=log, stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL, timeout=600)
                if not find_agy():
                    raise RuntimeError(f"설치 스크립트 코드 {r.returncode}")
                log.write("설치 끝\n")
            except Exception as e:
                tail = []
                try:
                    tail = [ln.strip() for ln in LOG.read_text("utf-8", errors="replace").splitlines() if ln.strip()][-2:]
                except Exception:
                    pass
                _inst["error"] = "Antigravity CLI를 설치하지 못했습니다."
                _inst["detail"] = (str(e) + " · " + " / ".join(tail))[:300]
                log.write(f"실패: {e}\n")
            finally:
                _inst["step"] = ""
                _st.clear()
    th = threading.Thread(target=run, daemon=True)
    _inst["thread"] = th
    th.start()
    return {"ok": True, "running": True}


AGY_LOGIN_HELP = ("Antigravity에 아직 로그인되어 있지 않습니다. 시작하기 화면에서 ‘Google 로그인’을 누르고, "
                  "열리는 브라우저에서 Google AI Pro·Ultra 구독 계정으로 로그인해 주십시오.")
AGY_LOGIN_MIN = (1, 5, 28)      # 이 판부터 'agy login' 이 터미널 화면 없이 브라우저 로그인만 연다


def _agy_env():
    env = {**os.environ, "PYTHONUTF8": "1"}
    env.pop("GEMINI_API_KEY", None)
    return env


def _agy_quick(agy, args, timeout=30):
    """짧은 agy 명령 하나. (종료 코드, 출력) — 실패하면 코드 -1"""
    try:
        r = subprocess.run([agy, *args], cwd=str(ROOT), stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                           stdin=subprocess.DEVNULL, env=_agy_env(), timeout=timeout, **plat.popen_kwargs())
        return r.returncode, r.stdout.decode("utf-8", "replace")
    except Exception as e:
        return -1, str(e)


def _agy_version(agy):
    m = re.search(r"(\d+)\.(\d+)\.(\d+)", _agy_quick(agy, ["--version"], 20)[1])
    return tuple(int(x) for x in m.groups()) if m else None


def _agy_signed_in(agy):
    return _agy_quick(agy, ["login", "--status"], 30)[0] == 0


def _agy_browser_login(agy):
    """'agy login' 을 창 없이 돌린다. 브라우저가 열리고, 사용자가 Google 로그인을 마치면 끝난다. 로그인됐으면 True"""
    p = subprocess.Popen([agy, "login"], cwd=str(ROOT), stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                         stdin=subprocess.DEVNULL, env=_agy_env(), **plat.popen_kwargs())
    _login["proc"] = p

    def feed():
        for raw in iter(lambda: p.stdout.readline(), b""):
            t = re.sub(r"\x1b\[[0-9;?]*[A-Za-z]", "", raw.decode("utf-8", "replace"))
            _login["out"] = (_login["out"] + t)[-4000:]
            if not _login["url"]:
                m = _URL.search(t)
                if m and ("google" in m.group(0) or "oauth" in m.group(0)):
                    _login["url"] = m.group(0)      # 브라우저가 안 열리면 시작하기 화면의 링크로 연다
    threading.Thread(target=feed, daemon=True).start()
    try:
        p.wait(timeout=300)
    except Exception:
        try:
            p.kill()
        except Exception:
            pass
    _login["url"] = ""
    return _agy_signed_in(agy)


def _agy_check_start():
    """Gemini 의 'Google 로그인': 로그인이 안 되어 있으면 브라우저 로그인을 열고(터미널 없음), 이어서 실제로 답하는지 한 번 물어본다."""
    agy = find_agy()
    if not agy:
        return {"ok": False, "error": "Antigravity CLI가 아직 설치되지 않았습니다."}
    p = _login["proc"]
    if _login.get("busy") or (p and p.poll() is None):
        return {"ok": True, "running": True, "url": _login["url"]}
    _login.update(proc=None, out="", url="", name="gemini", started=time.time(), error="", busy=True, step="status")

    def work():
        try:
            if not _agy_signed_in(agy):
                v = _agy_version(agy)
                if v and v < AGY_LOGIN_MIN:
                    _login["step"] = "update"
                    _agy_quick(agy, ["update"], 240)        # 옛 판은 'agy login' 이 없다 → 먼저 새 판으로
                    v = _agy_version(agy)
                if v and v < AGY_LOGIN_MIN:
                    _login["error"] = ("Antigravity를 새 판으로 올리지 못했습니다. 인터넷 연결을 확인하고 "
                                       "‘Google 로그인’을 다시 눌러 주십시오.")
                    return
                _login["step"] = "login"
                if not _agy_browser_login(agy):
                    _login["error"] = ("Google 로그인이 끝나지 않았습니다. ‘Google 로그인’을 다시 누르고 "
                                       "열리는 브라우저에서 로그인을 마쳐 주십시오.")
                    return
            _login["step"] = "check"
            p = subprocess.Popen([sys.executable, str(HERE / "agy_run.py"), "--agy", agy, "--check",
                                  "--conv-file", str(HERE / "logs" / "agy_check.conv")], cwd=str(ROOT), stdout=subprocess.PIPE,
                                 stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL, env=_agy_env(), **plat.popen_kwargs())
            _login["proc"] = p
            try:
                out, _ = p.communicate(timeout=120)
                out = out.decode("utf-8", "replace")
            except Exception:
                try:
                    p.kill()
                except Exception:
                    pass
                out = "AGY_FAIL 시간 안에 답이 오지 않았습니다."
            _login["out"] = out[-4000:]
            if p.returncode == 0:
                f = _agy_ok_file()
                f.parent.mkdir(parents=True, exist_ok=True)
                f.write_text(str(int(time.time())), "utf-8")
                _set_gemini_mode("agy")
            elif "AGY_AUTH" in out:
                _login["error"] = AGY_LOGIN_HELP
            elif "AGY_LIMIT" in out:
                _login["error"] = "Antigravity 는 연결됐지만 지금 Google 구독 한도를 다 썼다고 나옵니다. 한도가 풀린 뒤 다시 눌러 주십시오."
            else:
                _login["error"] = "Antigravity 연결을 확인하지 못했습니다: " + " ".join(out.split())[-200:]
        except Exception as e:
            _login["error"] = "Antigravity 연결을 확인하지 못했습니다: " + str(e)[:200]
        finally:
            _login["busy"] = False
            _login["done_at"] = time.time()
            _st.clear()
    threading.Thread(target=work, daemon=True).start()
    return {"ok": True, "running": True}


# ---------- 로그인 ----------
_login = {"proc": None, "out": "", "url": "", "name": "", "started": 0, "error": "", "busy": False, "step": ""}
_URL = re.compile(r"https://[^\s\"'<>]+")


def _gemini_login_start():
    """Gemini CLI 의 Google 계정 로그인을 창 없이 시작한다. CLI 가 브라우저를 열고, 로그인이 끝나면 자격을 저장한다."""
    cmd = command("gemini")
    if not cmd:
        return {"ok": False, "error": "Gemini가 아직 설치되지 않았습니다."}
    p = _login["proc"]
    if p and p.poll() is None:
        return {"ok": True, "running": True, "url": _login["url"]}
    env = _env("gemini")
    env["GOOGLE_GENAI_USE_GCA"] = "true"
    env.pop("GEMINI_API_KEY", None)
    p = subprocess.Popen(cmd + ["--skip-trust", "-o", "text", "-p", "ok"], cwd=str(ROOT), stdout=subprocess.PIPE,
                         stderr=subprocess.STDOUT, stdin=subprocess.PIPE, env=env, **plat.popen_kwargs())
    _login.update(proc=p, out="", url="", name="gemini", started=time.time(), error="")
    try:
        p.stdin.write(b"y\n")                       # "브라우저에서 로그인 화면을 엽니다. 계속하겠습니까?" 에 답한다
        p.stdin.flush()
    except Exception:
        pass

    def feed():
        for raw in iter(lambda: p.stdout.readline(), b""):
            s = raw.decode("utf-8", "replace")
            _login["out"] = (_login["out"] + s)[-4000:]
            if not _login["url"]:
                m = _URL.search(s)
                if m and "accounts.google.com" in m.group(0):
                    _login["url"] = m.group(0)
        p.wait()
        try:
            p.stdin.close()
        except Exception:
            pass
        if _gemini_oauth():
            _set_gemini_mode("google")
        out = re.sub(r"\x1b\[[0-9;?]*[A-Za-z]", "", _login["out"])
        low = out.lower()
        if not _gemini_oauth():
            _login["error"] = ("Google 로그인이 끝나지 않았습니다. 다시 눌러 브라우저에서 로그인을 마쳐 주십시오."
                               if "timed out" in low or not out.strip() else
                               "Google 로그인을 하지 못했습니다: " + " ".join(out.split())[-200:])
        elif any(k in low for k in ("antigravity.google", "google_cloud_project", "no longer supported", "not eligible")):
            _login["error"] = ("Google 계정 로그인 방식은 지금 점검 중입니다. "
                               "‘연결 바꾸기’에서 결제를 등록한 API 키로 연결하거나 Claude·ChatGPT를 써 주십시오.")
        elif any(k in low for k in ("permission_denied", "resource_exhausted", "quota")):
            _login["error"] = ("로그인은 됐지만 이 Google 계정으로는 Gemini CLI를 쓸 수 없다고 나옵니다: "
                               + " ".join(out.split())[-200:])
        _login["done_at"] = time.time()
        _st.clear()
    threading.Thread(target=feed, daemon=True).start()
    return {"ok": True, "running": True}


def login_start(name):
    if name == "gemini":
        return _agy_check_start()            # Gemini 의 '연결 확인' = Antigravity(Google 구독)가 답하는지 확인
    if name != "codex":
        return {"ok": False, "error": "이 엔진은 여기서 로그인하지 않습니다."}
    cmd = command("codex")
    if not cmd:
        return {"ok": False, "error": "GPT(Codex)가 아직 설치되지 않았습니다."}
    p = _login["proc"]
    if p and p.poll() is None:
        return {"ok": True, "running": True, "url": _login["url"]}
    p = subprocess.Popen(cmd + ["login"], cwd=str(ROOT), stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                         stdin=subprocess.DEVNULL, env=_env("codex"), **plat.popen_kwargs())
    _login.update(proc=p, out="", url="", name="codex", started=time.time(), error="")

    def feed():
        for raw in iter(lambda: p.stdout.readline(), b""):
            s = raw.decode("utf-8", "replace")
            _login["out"] = (_login["out"] + s)[-4000:]
            if not _login["url"]:
                m = _URL.search(s)
                if m and "auth" in m.group(0):
                    _login["url"] = m.group(0)          # codex login 이 브라우저를 직접 연다. 안 열리면 시작하기 화면의 링크로
        p.wait()
        _login["done_at"] = time.time()
        _st.clear()
    threading.Thread(target=feed, daemon=True).start()
    return {"ok": True, "running": True}


def auth_changed_at(name):
    """마지막으로 로그인·키를 바꾼 시각 (멈춘 작업을 바로 이어 할지 판단)"""
    if name == "gemini":
        ts = [p.stat().st_mtime for p in (_gkey_file(), _agy_ok_file()) if p.exists()]
        return max(ts or [0])
    return _login.get("done_at") or 0


def login_info():
    p = _login["proc"]
    run = bool(_login.get("busy") or (p and p.poll() is None))
    return {"running": run, "url": _login["url"], "name": _login.get("name") or "",
            "step": (_login.get("step") or "") if run else "", "error": "" if run else (_login.get("error") or "")}


# ---------- 상태 ----------
_st = {}


def status(name, force=False):
    """{installed, loggedIn, how} — 10초 기억"""
    c = _st.get(name)
    if c and not force and time.time() - c["t"] < 10:
        return c["v"]
    v = {"installed": False, "loggedIn": False, "how": ""}
    if name == "codex":
        cmd = command("codex")
        v["installed"] = bool(cmd)
        if cmd:
            try:
                r = plat.run_quiet(cmd + ["login", "status"], capture_output=True, text=True, encoding="utf-8",
                                   errors="replace", timeout=30, env=_env("codex"))
                out = (r.stdout + r.stderr).strip()
                v["loggedIn"] = r.returncode == 0 and "not logged in" not in out.lower()
                v["how"] = out.splitlines()[-1][:80] if v["loggedIn"] and out else ""
            except Exception as e:
                v["error"] = str(e)[:200]
    elif name == "gemini":
        agy = find_agy()
        v["agy"] = bool(agy)                       # Antigravity CLI 가 깔려 있는가
        v["cli"] = bool(_node_cmd("gemini"))       # Gemini CLI (API 키로 쓸 때 필요)
        v["hasKey"] = bool(gemini_key())
        v["agyReady"] = agy_ready()
        v["installed"] = v["agy"] or v["cli"]
        gm = gemini_mode()
        if gm == "agy" or (gm == "key" and v["cli"]):
            v.update(loggedIn=True, how="Google 구독 (Antigravity)" if gm == "agy" else "API 키", mode=gm)
    v["node"] = bool(find_node())
    _st[name] = {"t": time.time(), "v": v}
    return v


def overview(claude_auth):
    out = {"current": current(), "install": install_status(), "login": login_info(), "list": []}
    for k, e in ENGINES.items():
        st = claude_auth if k == "claude" else status(k)
        out["list"].append({"id": k, "label": e["label"], "maker": e["maker"],
                            "installed": bool(st.get("installed")), "loggedIn": bool(st.get("loggedIn")),
                            "how": st.get("how") or "",
                            **({x: st.get(x) for x in ("agy", "cli", "hasKey", "agyReady", "mode")} if k == "gemini" else {})})
    return out


# ---------- 규칙 파일 맞추기 ----------
def sync_rules(name):
    """CLAUDE.md 를 기준으로 AGENTS.md / GEMINI.md 를 같은 내용으로 맞춘다 (내용이 다를 때만 씀)."""
    fn = RULE_FILES.get(name)
    src = ROOT / "CLAUDE.md"
    if not fn or not src.exists():
        return
    body = src.read_text("utf-8")
    head = f"<!-- 이 파일은 CLAUDE.md 를 그대로 옮긴 것입니다. 규칙은 CLAUDE.md 에서 고쳐 주십시오. -->\n"
    dst = ROOT / fn
    try:
        if not dst.exists() or dst.read_text("utf-8") != head + body:
            dst.write_text(head + body, "utf-8")
    except Exception:
        pass


# ---------- 실행 명령 ----------
def build(name, prompt, sid, resume):
    """codex / gemini 실행 명령. 요청 내용은 항상 표준입력으로 넘긴다. → (cmd, sid)"""
    cmd = command(name)
    if not cmd:
        return None, sid
    if name == "codex":
        if resume:
            return cmd + ["exec", "resume", "--last", "--skip-git-repo-check",
                          "-c", 'sandbox_mode="workspace-write"', "-"], sid
        return cmd + ["exec", "--skip-git-repo-check", "-s", "workspace-write", "-C", str(ROOT), "-"], sid
    if name == "gemini" and gemini_mode() == "agy":       # Antigravity: 대화 번호는 agy 가 정한다 → 파일에 적어 두고 이어서 할 때 읽는다
        return cmd + ["--conv-file", str(HERE / "logs" / f"agy_{sid}.conv")] + (["--resume"] if resume else []), sid
    # gemini: -p 의 내용이 표준입력 뒤에 붙는다. 같은 대화 이어가기는 --session-id / --resume
    base = cmd + ["--approval-mode", "yolo", "--skip-trust", "-o", "text"]
    if resume and sid:
        return base + ["--resume", sid, "-p", ""], sid
    return base + ["--session-id", sid, "-p", ""], sid


LOGIN_FAIL = {
    "codex": ("not logged in", "please log in", "401 unauthorized", "invalid_api_key", "codex login", "token_expired",
              "refresh token"),
    "gemini": ("please set an auth method", "api key not valid", "api_key_invalid", "permission_denied",
               "unauthenticated", "gemini_api_key", "access_token_type_unsupported", "agy_auth"),
}
LIMIT_HIT = {
    "codex": ("usage limit", "rate limit", "429", "quota"),
    "gemini": ("resource_exhausted", "quota", "429", "rate limit", "agy_limit"),
}
