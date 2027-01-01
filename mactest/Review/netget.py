"""인터넷에서 받아 오는 일의 공통 도구 — 다시 해 보기, 이어 받기, 원인별 안내, 기록 (맥·윈도우 공통).

처음 쓸 때 내려받는 기능(받아쓰기 도구, 글꼴, 샘플 등)이 컴퓨터·네트워크 사정으로 조용히 실패하지 않게 한다.
- 받다가 끊기면 몇 번 더 해 보고, 큰 파일은 받던 곳부터 이어서 받는다
- 안 되면 왜 안 됐는지(연결 / 보안 연결 / 저장 권한 / 디스크 공간)를 가려 사용자에게 보여 줄 글을 고른다
- 무슨 일이 있었는지는 Review/logs/<이름>.log 에 남긴다
- pip 로 설치가 안 되는 컴퓨터는 PyPI 에서 파일을 직접 받아 설치한다 (wheelget.py)
"""
import os
import subprocess
import sys
import time
import urllib.request
from pathlib import Path

HERE = Path(__file__).resolve().parent
NOWIN = {"creationflags": 0x08000000} if sys.platform == "win32" else {}   # 윈도우에서 검은 창이 뜨지 않게
UA = {"User-Agent": "CutCake"}


def log(name, *parts):
    """Review/logs/<name>.log 에 한 줄 남긴다. 기록 때문에 일이 멈추면 안 되므로 실패해도 조용히 넘어간다."""
    try:
        p = HERE / "logs" / (name + ".log")
        p.parent.mkdir(parents=True, exist_ok=True)
        if p.exists() and p.stat().st_size > 300_000:               # 너무 커지면 뒤쪽만 남긴다
            p.write_text(p.read_text("utf-8", errors="replace")[-120_000:], "utf-8")
        with open(p, "a", encoding="utf-8") as f:
            f.write(time.strftime("[%m-%d %H:%M:%S] ") + " ".join(str(x) for x in parts).rstrip() + "\n")
    except Exception:
        pass


def tail(b, n=25):
    if isinstance(b, bytes):
        b = b.decode("utf-8", errors="replace")
    return "\n".join([x for x in (b or "").strip().splitlines() if x.strip()][-n:])


def classify(text):
    """오류 글을 보고 원인을 가린다: "disk" | "ssl" | "perm" | "net" | "" (모름)"""
    e = (text or "").lower()
    if "no space left" in e or "errno 28" in e or "not enough space" in e or "disk is full" in e or "winerror 112" in e:
        return "disk"
    if "no space left" in e or "enospc" in e:
        return "disk"
    if any(k in e for k in ("certificate", "ssl:", "sslerror", "ssl error", "tlsv1", "unable_to_get_issuer_cert", "self_signed_cert",
                            "unable_to_verify_leaf_signature", "cert_untrusted", "depth_zero_self_signed")):
        return "ssl"
    if any(k in e for k in ("permission denied", "access is denied", "winerror 5", "errno 13", "액세스가 거부", "operation not permitted",
                            "eacces", "eperm")):
        return "perm"
    if any(k in e for k in ("getaddrinfo", "name or service", "name resolution", "nodename nor servname", "timed out", "timeout", "connection",
                            "urlopen error", "proxy", "unreachable", "winerror 10060", "winerror 10061", "winerror 11001", "http error 403",
                            "http error 407", "http error 5", "remote end closed", "incompleteread", "short read", "errno 8",
                            "etimedout", "econnreset", "econnrefused", "enotfound", "eai_again", "socket hang up", "network")):
        return "net"
    return ""


# 원인별 뒷말. 앞에 "<무엇>을 받지 못했습니다." 가 붙는다.
_WHY = {
    "disk": ("디스크 공간이 모자랍니다. 공간을 비운 뒤 다시 해 주십시오.", "There is not enough disk space. Free some space, then try again."),
    "ssl": ("이 컴퓨터의 보안 프로그램이나 네트워크가 보안 연결을 바꾸고 있습니다. 다른 네트워크(휴대폰 핫스팟 등)에서 한 번만 다시 해 주십시오.",
            "Security software or the network on this computer is altering secure connections. Try once on another network (a phone hotspot, for example)."),
    "perm": ("작업 폴더에 저장하지 못했습니다. 보안 프로그램에서 CutCake 폴더를 허용한 뒤 다시 해 주십시오.",
             "It could not be saved to the work folder. Allow the CutCake folder in your security software, then try again."),
    "net": ("인터넷 연결을 확인해 주십시오. 회사·학교 네트워크나 보안 프로그램이 막고 있으면 다른 네트워크(휴대폰 핫스팟 등)에서 다시 해 주십시오.",
            "Check your internet connection. If a company or school network or security software is blocking it, try on another network (a phone hotspot, for example)."),
    "": ("잠시 뒤 다시 해 주십시오.", "Try again in a moment."),
}


def explain(err, what_ko, what_en):
    """(한국어 안내, 영어 안내) — 예: explain(오류, "받아쓰기 도구를", "the transcription tool")"""
    k = classify(err if isinstance(err, str) else repr(err))
    return ("%s 받지 못했습니다. %s" % (what_ko, _WHY[k][0]), "Could not get %s. %s" % (what_en, _WHY[k][1]))


def _final(ex):
    """다시 해도 같은 결과인 오류인가 (보안 연결·디스크·권한, 그리고 서버가 거절한 요청 4xx). 그러면 기다리지 않고 바로 알린다."""
    t = repr(ex).lower()
    if classify(t) in ("ssl", "disk", "perm"):
        return True
    code = getattr(ex, "code", None)
    return isinstance(code, int) and 400 <= code < 500 and code not in (408, 425, 429)


def fix_env():
    try:
        import platform_util  # noqa: F401  (맥의 인증서 묶음, 윈도우의 PATH 를 바로잡는다)
    except Exception:
        pass


def fetch(url, timeout=25, limit=80 << 20, tries=3, headers=None):
    """작은 파일을 통째로 받는다. 끊기면 잠깐 쉬었다가 다시 해 본다."""
    fix_env()
    last = None
    for i in range(max(1, tries)):
        try:
            req = urllib.request.Request(url, headers=dict(UA, **(headers or {})))
            with urllib.request.urlopen(req, timeout=timeout) as r:
                data = r.read(limit + 1)
            if len(data) > limit:
                raise ValueError("too big")
            return data
        except Exception as ex:
            last = ex
            if _final(ex) or i + 1 >= max(1, tries):
                break                                   # 다시 해도 같은 결과인 것은 바로 그만둔다
            time.sleep(1.5 * (i + 1))
    raise last


def download(url, dest, progress=None, tries=5, timeout=60, size=0, headers=None):
    """큰 파일을 dest 에 받는다. 끊기면 받던 곳부터 이어서 받는다. progress(받은 바이트, 전체 바이트) 를 불러 준다.
    size 를 주면 다 받은 크기가 맞는지 본다. 안 되면 마지막 오류를 던진다 (받던 파일 .part 는 남겨 다음에 이어 받는다)."""
    fix_env()
    dest = Path(dest)
    dest.parent.mkdir(parents=True, exist_ok=True)
    part = dest.with_name(dest.name + ".part")
    n, last = 0, None
    while n < max(1, tries):
        got = part.stat().st_size if part.exists() else 0
        try:
            h = dict(UA, **(headers or {}))
            if got:
                h["Range"] = "bytes=%d-" % got
            try:
                r = urllib.request.urlopen(urllib.request.Request(url, headers=h), timeout=timeout)
            except urllib.error.HTTPError as he:
                if he.code == 416 and got:              # 받아 둔 조각이 맞지 않는다 → 처음부터
                    part.unlink()
                    continue
                raise
            with r:
                if got and getattr(r, "status", 200) != 206:   # 이어 받기를 받아 주지 않으면 처음부터
                    got = 0
                total = got + int(r.headers.get("Content-Length") or 0)
                with open(part, "ab" if got else "wb") as f:
                    while True:
                        b = r.read(1 << 18)
                        if not b:
                            break
                        f.write(b)
                        got += len(b)
                        if progress:
                            try:
                                progress(got, total or size)
                            except Exception:
                                pass
            if total and got < total:
                raise IOError("short read %d / %d" % (got, total))
            if size and got != size:
                part.unlink()
                raise IOError("size mismatch %d / %d" % (got, size))
            os.replace(part, dest)
            return dest
        except Exception as ex:
            last = ex
            n += 1
            if _final(ex) or n >= max(1, tries):
                break
            time.sleep(min(20, 2 * n))
    raise last


def _import_ok(py, mods, env=None):
    try:
        r = subprocess.run([str(py), "-c", "import " + ", ".join(mods)], capture_output=True, timeout=240, env=env, **NOWIN)
        return r.returncode == 0, tail(r.stderr, 6)
    except Exception as ex:
        return False, repr(ex)


def pip_install(py, pkgs, mods, name="install", say=None):
    """py(파이썬 실행 파일)에 pkgs 를 설치하고 mods 가 import 되는지 본다. (됐는지, 안 됐을 때의 오류 글)
    1) pip  2) pip 가 안 되면 PyPI 에서 파일을 직접 받아 설치 (wheelget.py)
    기록은 Review/logs/<name>.log"""
    py = str(py)
    ok, why = _import_ok(py, mods)
    if ok:
        return True, ""
    errs = []
    log(name, "설치 시작:", " ".join(pkgs), "·", py)
    try:
        r = subprocess.run([py, "-m", "pip", "install", "-q", "--disable-pip-version-check", "--no-warn-script-location",
                            "--timeout", "20", "--retries", "2"] + list(pkgs), capture_output=True, timeout=1200, **NOWIN)
        if r.returncode != 0:
            errs.append("pip exit %s\n%s" % (r.returncode, tail(r.stderr or r.stdout)))
    except Exception as ex:
        errs.append("pip: " + repr(ex))
    ok, why = _import_ok(py, mods)
    if ok:
        log(name, "  pip: 됨")
        return True, ""
    log(name, "  pip: 안 됨 —", (errs[-1] if errs else why)[:1500])
    if say:
        say("다른 방법으로 다시 받고 있습니다.")
    try:
        r = subprocess.run([py, str(HERE / "wheelget.py")] + list(pkgs), capture_output=True, timeout=1800, **NOWIN)
        out = tail(r.stdout, 30) + ("\n" + tail(r.stderr, 12) if r.returncode != 0 else "")
        for ln in out.splitlines():
            log(name, "  직접:", ln[:300])
        if r.returncode != 0:
            errs.append("direct exit %s\n%s" % (r.returncode, tail(r.stderr or r.stdout, 12)))
    except Exception as ex:
        errs.append("direct: " + repr(ex))
    ok, why = _import_ok(py, mods)
    if ok:
        log(name, "  직접 받기: 됨")
        return True, ""
    errs.append("import: " + why)
    log(name, "  결과: 설치 못 함 —", why[:600])
    return False, "\n".join(errs)


def system_ca_pem():
    """이 컴퓨터가 믿는 인증서(윈도우 인증서 저장소 / 맥 키체인)를 PEM 파일 하나로 만들어 그 경로를 돌려준다. 못 만들면 "".
    보안 프로그램·회사 네트워크가 보안 연결을 검사하는 컴퓨터에서는 브라우저는 되는데 Node·npm 은 안 된다
    (브라우저는 컴퓨터의 인증서를 믿고, Node 는 자기 묶음만 믿기 때문). 이 파일을 NODE_EXTRA_CA_CERTS 로 넘기면 Node 도 같은 것을 믿는다.
    파일은 작업 폴더의 _build/system_ca.pem, 일주일에 한 번 다시 만든다."""
    try:
        out = HERE.parent / "_build" / "system_ca.pem"
        if out.exists() and out.stat().st_size > 2000 and time.time() - out.stat().st_mtime < 7 * 86400:
            return str(out)
        import ssl
        pems = []
        if sys.platform == "win32":
            seen = set()
            for store in ("ROOT", "CA"):
                for cert, enc, trust in ssl.enum_certificates(store):
                    if enc == "x509_asn" and cert not in seen and (trust is True or "1.3.6.1.5.5.7.3.1" in trust):
                        seen.add(cert)
                        pems.append(ssl.DER_cert_to_PEM_cert(cert))
        elif sys.platform == "darwin":
            r = subprocess.run(["/usr/bin/security", "find-certificate", "-a", "-p", "/Library/Keychains/System.keychain",
                                "/System/Library/Keychains/SystemRootCertificates.keychain"], capture_output=True, timeout=30)
            txt = r.stdout.decode("ascii", errors="ignore")
            if "BEGIN CERTIFICATE" in txt:
                pems.append(txt)
        else:
            for c in ssl.create_default_context().get_ca_certs(binary_form=True):
                pems.append(ssl.DER_cert_to_PEM_cert(c))
        if not pems:
            return ""
        out.parent.mkdir(parents=True, exist_ok=True)
        tmp = out.with_name(out.name + ".tmp")
        tmp.write_text("".join(p if p.endswith("\n") else p + "\n" for p in pems), "ascii")
        os.replace(tmp, out)
        return str(out)
    except Exception as ex:
        log("downloads", "컴퓨터 인증서 묶음을 만들지 못함:", repr(ex)[:200])
        return ""


def node_env(env):
    """Node 로 도는 것(npm·AI 도구)을 부를 때의 환경에 컴퓨터 인증서 묶음을 더한다. 사용자가 이미 정해 둔 값은 건드리지 않는다.
    끄려면 Review/settings.json 의 "system_ca": false"""
    try:
        if env.get("NODE_EXTRA_CA_CERTS"):
            return env
        try:
            import json
            if json.loads((HERE / "settings.json").read_text("utf-8")).get("system_ca") is False:
                return env
        except Exception:
            pass
        p = system_ca_pem()
        if p:
            env["NODE_EXTRA_CA_CERTS"] = p
    except Exception:
        pass
    return env
