"""링크로 영상 가져오기 — 유튜브·릴스 같은 주소를 사용자 컴퓨터에서 받아 작업 폴더에 넣는다 (맥·윈도우 공통).

- 레퍼런스(kind="ref"): References/<프로젝트 또는 Links>/ 에 1080p 까지 받아 분석용으로만 쓴다
- 내 영상 다시 편집(kind="raw"): RAW Footage/<프로젝트>/ 에 가장 좋은 화질로 받아 원본처럼 쓴다
- 받는 도구(yt-dlp)는 처음 쓸 때 이 작업 폴더(_build/linktools)에 설치하고, 실패하면 최신판으로 올린 뒤 한 번 더 해 본다
- 도구는 세 가지 길로 받아 본다(pip → PyPI 직접 → GitHub 직접). 안 되면 이유를 Review/logs/linktools.log 에 남긴다
- 영상은 이 컴퓨터로만 받는다. 어디에도 다시 올리지 않는다.
"""
import re
import shutil
import subprocess
import sys
import threading
import time
import uuid
from pathlib import Path

import platform_util as plat

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
NOWIN = {"creationflags": 0x08000000} if sys.platform == "win32" else {}   # 윈도우에서 검은 창이 뜨지 않게

_jobs = {}
_lock = threading.Lock()
_tool_lock = threading.Lock()

MSG_LOGIN = "로그인해야 볼 수 있는 영상이라 받지 못했습니다. 화면 녹화로 저장한 뒤 ‘파일 올리기’로 넣어 주십시오."
MSG_NEED = "로그인해야 볼 수 있는 영상입니다."
MSG_NOLOGIN = "브라우저 로그인으로도 받지 못했습니다. 이 컴퓨터의 브라우저에서 해당 사이트에 로그인되어 있는지 확인하고 다시 눌러 주십시오. 그래도 안 되면 직접 저장한 뒤 ‘파일 올리기’로 넣어 주십시오."
MSG_URL = "이 주소에서는 영상을 찾지 못했습니다. 영상 하나의 주소인지 확인해 주십시오."
MSG_GONE = "볼 수 없는 영상입니다. 비공개이거나 지워진 영상일 수 있습니다."
MSG_NET = "인터넷 연결을 확인하고 다시 눌러 주십시오."
MSG_TOOL = "링크로 받는 도구를 설치하지 못했습니다. 잠시 뒤 다시 눌러 주십시오. 계속 안 되면 영상을 파일로 저장한 뒤 ‘파일 올리기’로 넣어 주십시오."
MSG_TOOL_NET = "링크로 받는 도구를 내려받지 못했습니다. 이 컴퓨터에서 내려받는 서버(pypi.org, github.com)에 연결되지 않습니다. 인터넷 연결을 확인해 주십시오. 회사·학교 네트워크나 보안 프로그램이 막고 있으면 다른 네트워크(휴대폰 핫스팟 등)에서 한 번만 받으면 그 뒤로는 됩니다."
MSG_TOOL_SSL = "링크로 받는 도구를 내려받지 못했습니다. 이 컴퓨터의 보안 프로그램이나 네트워크가 보안 연결을 바꾸고 있어 받을 수 없습니다. 다른 네트워크(휴대폰 핫스팟 등)에서 한 번만 받으면 그 뒤로는 됩니다."
MSG_TOOL_PERM = "링크로 받는 도구를 작업 폴더에 저장하지 못했습니다. 보안 프로그램이 막았을 수 있습니다. 보안 프로그램에서 CutCake 작업 폴더를 허용한 뒤 다시 눌러 주십시오."
MSG_TOOL_DISK = "디스크 공간이 모자라 링크로 받는 도구를 설치하지 못했습니다. 공간을 비운 뒤 다시 눌러 주십시오."
MSG_TOOL_EN = {
    MSG_TOOL: "Could not set up the link downloader. Try again in a moment. If it keeps failing, save the video as a file and add it with Upload files.",
    MSG_TOOL_NET: "Could not download the link downloader. This computer cannot reach the download servers (pypi.org, github.com). Check your internet connection. If a company or school network or security software is blocking it, do it once on another network (a phone hotspot, for example) and it will work from then on.",
    MSG_TOOL_SSL: "Could not download the link downloader. Security software or the network on this computer is altering secure connections. Do it once on another network (a phone hotspot, for example) and it will work from then on.",
    MSG_TOOL_PERM: "Could not save the link downloader to the work folder. Security software may have blocked it. Allow the CutCake work folder in your security software, then try again.",
    MSG_TOOL_DISK: "Not enough disk space to set up the link downloader. Free some space, then try again.",
}
MSG_SSL = "이 컴퓨터의 보안 인증서 설정 때문에 받지 못했습니다. CutCake를 최신 버전으로 다시 설치한 뒤 눌러 주십시오."
MSG_BIG = "영상이 너무 큽니다 (4GB 초과). 파일로 받아서 폴더에 직접 넣어 주십시오."


TOOLS = ROOT / "_build" / "linktools"       # yt-dlp 를 여기에만 설치한다 (시스템 파이썬은 건드리지 않는다)
LOG = HERE / "logs" / "linktools.log"       # 도구 설치 기록: 어느 경로로 받았고, 안 됐으면 왜 안 됐는지
NOCERT = "cutcake_no_certifi.txt"           # 이 파일이 있는 설치는 certifi 없이 받은 것이다 (컴퓨터의 인증서를 쓴다)
_tool_err = {"msg": ""}                     # 마지막 설치 실패를 사용자에게 보여 줄 글


def _log(*parts):
    """도구 설치 기록을 남긴다. 실패해도 조용히 넘어간다 (기록 때문에 받기가 멈추면 안 된다)."""
    try:
        LOG.parent.mkdir(parents=True, exist_ok=True)
        if LOG.exists() and LOG.stat().st_size > 300_000:          # 너무 커지면 뒤쪽 절반만 남긴다
            LOG.write_text(LOG.read_text("utf-8", errors="replace")[-120_000:], "utf-8")
        with open(LOG, "a", encoding="utf-8") as f:
            f.write(time.strftime("[%m-%d %H:%M:%S] ") + " ".join(str(x) for x in parts).rstrip() + "\n")
    except Exception:
        pass


def _tail(b, n=25):
    if isinstance(b, bytes):
        b = b.decode("utf-8", errors="replace")
    return "\n".join([x for x in (b or "").strip().splitlines() if x.strip()][-n:])


def _py():
    return plat.venv_python(ROOT)


def _env():
    import os
    e = dict(os.environ)
    e["PYTHONPATH"] = str(TOOLS) + (os.pathsep + e["PYTHONPATH"] if e.get("PYTHONPATH") else "")
    e["PYTHONIOENCODING"] = "utf-8"
    return e


def _has_tool(at=None, why=None):
    """yt-dlp 가 실제로 돌아가는지 본다. 빈 폴더만 남은 경우(설치가 중간에 끊긴 경우)도 걸러낸다.
    why(리스트)를 주면 안 될 때 이유를 넣어 준다."""
    try:
        e = _env()
        if at:
            e["PYTHONPATH"] = str(at)
        # 보안 인증서 묶음(certifi)도 같이 있어야 한다. 그것 없이 받을 수밖에 없었던 설치(표시 파일이 있다)만 빼고.
        base = Path(at) if at else TOOLS
        mods = "yt_dlp.YoutubeDL, yt_dlp.__main__" + ("" if (base / NOCERT).exists() else ", certifi")
        r = subprocess.run([_py(), "-c", "import " + mods], capture_output=True, timeout=180, env=e, **NOWIN)
        if r.returncode != 0 and why is not None:
            why.append(_tail(r.stderr, 6))
        return r.returncode == 0
    except Exception as ex:
        if why is not None:
            why.append(repr(ex))
        return False


def _py_version():
    """영상을 받을 때 쓰는 파이썬의 버전 (3, 12). 모르면 서버 파이썬의 버전."""
    try:
        r = subprocess.run([_py(), "-c", "import sys; print(sys.version_info[0], sys.version_info[1])"], capture_output=True, timeout=30, **NOWIN)
        a, b = r.stdout.decode().split()[:2]
        return int(a), int(b)
    except Exception:
        return sys.version_info[0], sys.version_info[1]


def _fetch(url, timeout=25, limit=80 << 20):
    """주소의 내용을 받는다. 파이썬의 기본 보안 연결을 쓴다 (윈도우는 윈도우 인증서 저장소 — 보안 프로그램이 연결을 검사하는 컴퓨터에서도 통한다)."""
    import urllib.request
    req = urllib.request.Request(url, headers={"User-Agent": "CutCake-linktools"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        data = r.read(limit + 1)
    if len(data) > limit:
        raise ValueError("too big")
    return data


def _unzip(data, dest: Path, only=None):
    """zip(휠·묶음)을 dest 에 푼다. only 를 주면 그 이름으로 시작하는 것만. 폴더 밖으로 나가는 이름은 풀지 않는다."""
    import io
    import zipfile
    n = 0
    with zipfile.ZipFile(io.BytesIO(data)) as z:
        for i in z.infolist():
            name = i.filename.replace("\\", "/")
            if name.endswith("/") or name.startswith("/") or ".." in name.split("/") or (only and not name.startswith(only)):
                continue
            out = dest / name
            out.parent.mkdir(parents=True, exist_ok=True)
            out.write_bytes(z.read(i))
            n += 1
    return n


def _req_ok(spec, ver):
    """휠의 '필요한 파이썬 버전'(예: >=3.10)이 이 파이썬에 맞는지. 모르는 꼴이면 맞다고 본다."""
    for part in (spec or "").split(","):
        m = re.match(r"\s*>=\s*(\d+)\.(\d+)", part)
        if m and ver < (int(m.group(1)), int(m.group(2))):
            return False
    return True


def _pypi_wheel(name, ver):
    """PyPI 에서 이 파이썬에 맞는 가장 새 순수 파이썬 휠의 주소."""
    import json
    d = json.loads(_fetch("https://pypi.org/pypi/%s/json" % name, limit=30 << 20).decode("utf-8"))

    def key(v):
        return [int(x) for x in re.findall(r"\d+", v)[:4]]
    for v in sorted((d.get("releases") or {}), key=key, reverse=True):
        if re.search(r"[a-zA-Z]", v):                       # 시험판(rc·dev)은 건너뛴다
            continue
        for f in d["releases"][v]:
            if f.get("filename", "").endswith("-py3-none-any.whl") and not f.get("yanked") and _req_ok(f.get("requires_python"), ver):
                return f["url"], v
    raise ValueError("no wheel for python %s.%s" % ver)


def _get_pip(new: Path):
    """1) pip 로 설치 (평소 경로)"""
    r = subprocess.run([_py(), "-m", "pip", "install", "-q", "--disable-pip-version-check", "--no-warn-script-location",
                        "--timeout", "20", "--retries", "2", "--target", str(new), "yt-dlp", "certifi"],
                       capture_output=True, timeout=600, **NOWIN)
    if r.returncode != 0:
        raise RuntimeError("pip exit %s\n%s" % (r.returncode, _tail(r.stderr or r.stdout)))


def _get_pypi(new: Path):
    """2) pip 없이 PyPI 에서 휠을 직접 받아 푼다 (pip 가 없거나 pip 만 막힌 컴퓨터)"""
    ver = _py_version()
    url, v = _pypi_wheel("yt-dlp", ver)
    _log("  pypi 직접: yt-dlp", v)
    _unzip(_fetch(url), new)
    try:                                                     # certifi 는 있으면 좋고 없어도 받을 수 있다
        url, v = _pypi_wheel("certifi", ver)
        _unzip(_fetch(url), new)
    except Exception as ex:
        _log("  certifi 는 받지 못함:", repr(ex)[:200])
        (new / NOCERT).write_text("certifi 없이 설치함\n", "utf-8")


def _get_github(new: Path):
    """3) GitHub 의 yt-dlp 묶음에서 프로그램만 꺼낸다 (PyPI 가 막힌 네트워크)"""
    import io
    import zipfile
    data = _fetch("https://github.com/yt-dlp/yt-dlp/releases/latest/download/yt-dlp")
    _unzip(data, new, only="yt_dlp/")
    with zipfile.ZipFile(io.BytesIO(data)) as z:             # 묶음에서는 실행 시작 파일이 맨 위에 따로 있다 → 제자리에 넣는다
        if "__main__.py" in z.namelist() and not (new / "yt_dlp" / "__main__.py").exists():
            (new / "yt_dlp" / "__main__.py").write_bytes(z.read("__main__.py"))
    (new / NOCERT).write_text("certifi 없이 설치함\n", "utf-8")


def _tool_msg(errs):
    """설치 실패 기록을 보고 사용자에게 보여 줄 글을 고른다."""
    e = "\n".join(errs).lower()
    if "no space left" in e or "errno 28" in e or "not enough space" in e:
        return MSG_TOOL_DISK
    if "certificate" in e or "ssl:" in e or "sslerror" in e or "ssl error" in e:
        return MSG_TOOL_SSL
    if any(k in e for k in ("permission denied", "access is denied", "winerror 5", "errno 13", "액세스가 거부")):
        return MSG_TOOL_PERM
    if any(k in e for k in ("getaddrinfo", "name or service", "name resolution", "timed out", "timeout", "connection", "urlopen error",
                            "proxy", "unreachable", "winerror 10060", "winerror 10061", "winerror 11001", "http error 403", "http error 407")):
        return MSG_TOOL_NET
    return MSG_TOOL


def _install(upgrade=False):
    """yt-dlp 를 설치하거나 최신판으로 올린다. 되면 True.
    쓰던 폴더 위에 덮어쓰지 않는다: 새 폴더에 받아서 돌아가는지 확인한 다음 통째로 바꾼다.
    (덮어쓰다 끊기면 빈 폴더만 남아 다시는 받지 못하던 문제가 있었다)
    받는 길은 세 가지를 차례로 해 본다: pip → PyPI 에서 직접 → GitHub 에서 직접. 하나가 막힌 컴퓨터에서도 받게 하려는 것이다.
    무엇이 왜 안 됐는지는 Review/logs/linktools.log 에 남긴다."""
    with _tool_lock:
        if not upgrade and _has_tool():
            return True
        had = _has_tool() if upgrade else False
        errs = []
        new = TOOLS.with_name(TOOLS.name + ".new")
        _log("도구 %s 시작 · python %s · %s" % ("올리기" if upgrade else "설치", ".".join(map(str, _py_version())), _py()))
        for name, get in (("pip", _get_pip), ("pypi", _get_pypi), ("github", _get_github)):
            try:
                shutil.rmtree(new, ignore_errors=True)
                new.mkdir(parents=True, exist_ok=True)
                get(new)
                why = []
                if not _has_tool(new, why):
                    raise RuntimeError("받았지만 실행되지 않음\n" + "\n".join(why))
                old = TOOLS.with_name(TOOLS.name + ".old-" + str(int(time.time())))
                if TOOLS.exists():
                    TOOLS.rename(old)
                new.rename(TOOLS)
                shutil.rmtree(old, ignore_errors=True)
                _log("  %s: 됨" % name)
                _tool_err["msg"] = ""
                return True
            except Exception as ex:
                t = "%s: %s" % (type(ex).__name__, ex)
                errs.append(t)
                _log("  %s: 안 됨 — %s" % (name, t[:1500]))
        shutil.rmtree(new, ignore_errors=True)
        if had or _has_tool():                               # 올리기는 실패했지만 쓰던 도구는 그대로 있다
            _log("  쓰던 도구를 그대로 씁니다")
            return True
        _tool_err["msg"] = _tool_msg(errs)
        _log("  결과: 설치 못 함 → 안내: " + _tool_err["msg"][:60])
        return False


def clean_url(url):
    u = (url or "").strip()
    if len(u) > 2000 or not re.match(r"^https?://[^\s]+$", u, re.I):
        return ""
    return u


def _friendly(err):
    e = (err or "").lower()
    if "certificate_verify_failed" in e or "certificate verify failed" in e:
        return MSG_SSL
    if any(k in e for k in ("login required", "log in", "sign in", "cookies", "rate-limit", "rate limit", "empty media response", "not available to you",
                            "available to everyone", "certain audiences", "age-restricted", "confirm your age", "inappropriate for some")):
        return MSG_LOGIN
    if "unsupported url" in e or "no video" in e or "unable to extract" in e:
        return MSG_URL
    if any(k in e for k in ("private", "unavailable", "removed", "404", "does not exist")):
        return MSG_GONE
    if "larger than max-filesize" in e or "max-filesize" in e:
        return MSG_BIG
    if any(k in e for k in ("timed out", "name or service", "getaddrinfo", "connection", "network", "resolve")):
        return MSG_NET
    last = [x for x in (err or "").strip().splitlines() if x.strip()]
    return "받지 못했습니다. " + (last[-1][:160] if last else "다시 눌러 주십시오.")


def _run(job, url, dest: Path, best: bool, browser=""):
    """yt-dlp 한 번 실행. (받은 파일 경로 | None, 오류 글)"""
    fmt = "bv*+ba/b" if best else "bv*[height<=1080]+ba/b[height<=1080]/b"
    sort = "res:2160,vcodec:h264,ext:mp4:m4a" if best else "res:1080,vcodec:h264,ext:mp4:m4a"
    cmd = [_py(), "-m", "yt_dlp", "--no-playlist", "--no-warnings", "--newline", "--progress", "--no-overwrites",
           "--windows-filenames", "--socket-timeout", "30", "--retries", "3", "--max-filesize", "4G",
           "-f", fmt, "-S", sort, "--merge-output-format", "mp4",
           "-o", str(dest / "%(title).70B [%(id)s].%(ext)s"),
           "--no-simulate", "--print", "after_move:CUTCAKE_FILE=%(filepath)s", "--print", "before_dl:CUTCAKE_TITLE=%(title)s"]
    ff = shutil.which("ffmpeg")
    if ff:
        cmd += ["--ffmpeg-location", str(Path(ff).parent)]
    if browser:                                  # 이 컴퓨터 브라우저의 로그인 상태를 읽기만 한다 (저장·전송하지 않는다)
        cmd += ["--cookies-from-browser", browser]
    cmd += ["--", url]
    out, path = [], None
    try:
        p = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, encoding="utf-8", errors="replace",
                             cwd=str(ROOT), env=_env(), **NOWIN)
    except Exception as e:
        return None, str(e)
    job["proc"] = p
    t0 = time.time()
    part, last = 0, 0.0
    for line in p.stdout:
        line = line.rstrip()
        if line.startswith("CUTCAKE_FILE="):
            path = line.split("=", 1)[1]
        elif line.startswith("CUTCAKE_TITLE="):
            job["title"] = line.split("=", 1)[1][:120]
        else:
            m = re.search(r"\[download\]\s+([\d.]+)%", line)
            if m:                                   # 영상 줄기가 먼저(0~90), 소리 줄기가 뒤(90~99) — 숫자가 뒤로 가지 않게
                v = float(m.group(1))
                if v < last - 20:
                    part += 1
                last = v
                job["progress"] = max(job.get("progress", 0), int(v * 0.9) if part == 0 else min(99, 90 + int(v * 0.09)))
            else:
                out.append(line)
        if time.time() - t0 > 1800 or job.get("cancel"):
            p.kill()
            return None, "시간이 너무 오래 걸려 멈췄습니다. 다시 눌러 주십시오." if not job.get("cancel") else "취소했습니다."
    p.wait()
    if p.returncode == 0 and path and Path(path).is_file():
        return path, ""
    if p.returncode == 0 and not path:          # 이미 받아 둔 파일 (--no-overwrites)
        for line in out:
            m = re.search(r"\[download\] (.+) has already been downloaded", line)
            if m and Path(m.group(1)).is_file():
                return m.group(1), ""
    return None, "\n".join(out[-12:])


def browsers():
    """이 컴퓨터에 있는 브라우저를 로그인 읽기를 시도할 순서로. (윈도우 크롬·엣지는 쿠키 암호화 때문에 실패할 수 있어 파이어폭스를 먼저)"""
    import os
    home = Path.home()
    if sys.platform == "darwin":
        sup = home / "Library" / "Application Support"
        cand = [("chrome", sup / "Google" / "Chrome"), ("safari", home / "Library" / "Safari"), ("edge", sup / "Microsoft Edge"),
                ("whale", sup / "Naver" / "Whale"), ("brave", sup / "BraveSoftware" / "Brave-Browser"), ("firefox", sup / "Firefox")]
    elif sys.platform == "win32":
        loc, roam = Path(os.environ.get("LOCALAPPDATA", "")), Path(os.environ.get("APPDATA", ""))
        cand = [("firefox", roam / "Mozilla" / "Firefox"), ("edge", loc / "Microsoft" / "Edge" / "User Data"),
                ("chrome", loc / "Google" / "Chrome" / "User Data"), ("whale", loc / "Naver" / "Naver Whale" / "User Data"),
                ("brave", loc / "BraveSoftware" / "Brave-Browser" / "User Data")]
    else:
        cand = [("chrome", home / ".config" / "google-chrome"), ("firefox", home / ".mozilla" / "firefox"), ("chromium", home / ".config" / "chromium")]
    out = []
    for name, d in cand:
        try:
            if d.is_dir():
                out.append(name)
        except Exception:
            pass
    return out


def _work(job, url, dest: Path, best: bool, login=False):
    try:
        job["step"] = "tool"
        if not _install():
            msg = _tool_err.get("msg") or MSG_TOOL
            job.update(state="failed", error=msg, error_en=MSG_TOOL_EN.get(msg, ""))
            return
        dest.mkdir(parents=True, exist_ok=True)
        job["step"] = "download"
        path, err = _run(job, url, dest, best)
        if not path and not job.get("cancel") and _friendly(err) not in (MSG_LOGIN, MSG_GONE, MSG_BIG, MSG_SSL):
            _install(upgrade=True)               # 사이트가 바뀌어 옛 도구가 못 받는 일이 잦다 → 최신판으로 한 번 더
            job["progress"] = 0
            path, err = _run(job, url, dest, best)
        if not path and not job.get("cancel") and _friendly(err) == MSG_LOGIN:
            if not login:                        # 사용자가 허락하기 전에는 브라우저 로그인을 읽지 않는다
                job.update(state="failed", error=MSG_NEED, need_login=True, browsers=browsers())
                return
            job["step"] = "login"
            for b in browsers():
                if job.get("cancel"):
                    break
                job["progress"], job["browser"] = 0, b
                path, err = _run(job, url, dest, best, browser=b)
                if path:
                    break
            if not path and not job.get("cancel"):
                job.update(state="failed", error=MSG_NOLOGIN)
                return
        if not path:
            job.update(state="failed", error=_friendly(err) if not job.get("cancel") else "취소했습니다.")
            return
        p = Path(path)
        try:
            rel = p.resolve().relative_to(ROOT.resolve()).as_posix()
        except Exception:
            rel = str(p)
        job.update(state="done", progress=100, file=rel, name=p.name, size=p.stat().st_size)
    except Exception as e:
        job.update(state="failed", error=_friendly(str(e)))
    finally:
        job.pop("proc", None)


def start(url, dest: Path, best=False, login=False):
    u = clean_url(url)
    if not u:
        return {"error": "영상 주소를 붙여넣어 주십시오 (https:// 로 시작)"}
    with _lock:
        if sum(1 for j in _jobs.values() if j["state"] == "running") >= 2:
            return {"error": "지금 받고 있는 영상이 끝난 뒤에 다시 눌러 주십시오."}
        jid = uuid.uuid4().hex[:10]
        job = {"id": jid, "state": "running", "progress": 0, "error": "", "file": "", "name": "", "title": "", "step": "tool", "t": time.time()}
        _jobs[jid] = job
        for k in [k for k, j in _jobs.items() if j["state"] != "running" and time.time() - j["t"] > 3600]:
            _jobs.pop(k, None)
    threading.Thread(target=_work, args=(job, u, dest, best, bool(login)), daemon=True).start()
    return status(jid)


def status(jid):
    j = _jobs.get(jid)
    if not j:
        return {"state": "failed", "error": "받던 작업을 찾지 못했습니다. 다시 눌러 주십시오."}
    return {k: v for k, v in j.items() if k not in ("proc", "cancel", "t")}


def cancel(jid):
    j = _jobs.get(jid)
    if j and j["state"] == "running":
        j["cancel"] = True
        try:
            j["proc"].kill()
        except Exception:
            pass
    return status(jid)
