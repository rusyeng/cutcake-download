"""보안 프로그램이 보안 연결을 검사하는 컴퓨터를 흉내 낸 상태에서(가운데에서 연결을 다시 서명하는 프록시 + 그 인증서를 윈도우가 믿음)
CutCake 의 내려받기가 되는지 본다. 사용법: python mitm_check.py <ROOT>"""
import os
import shutil
import subprocess
import sys
import time
import urllib.request
from pathlib import Path

ROOT = Path(sys.argv[1]).resolve()
sys.path.insert(0, str(ROOT / "Review"))
import linkdl  # noqa: E402
import netget  # noqa: E402


def R(*a):
    print("RESULT", *a, flush=True)


py = linkdl._py()
R("proxy env:", os.environ.get("HTTPS_PROXY"))
# 1) 브라우저처럼 컴퓨터의 인증서를 믿는 연결 — 되어야 한다
try:
    with urllib.request.urlopen("https://pypi.org/simple/pip/", timeout=30) as r:
        R("python default connection through the inspector: OK", r.status)
except Exception as ex:
    R("python default connection through the inspector: FAIL", repr(ex)[:200])
# 2) pip 그대로 — 고치기 전의 방식. 여기서 실패하면 노트북에서 본 증상과 같다
t = Path(os.environ.get("RUNNER_TEMP", ".")) / "pip_plain"
shutil.rmtree(t, ignore_errors=True)
r = subprocess.run([py, "-m", "pip", "install", "-q", "--disable-pip-version-check", "--timeout", "20", "--retries", "1", "--target", str(t), "yt-dlp", "certifi"], capture_output=True, text=True, timeout=600)
R("plain pip (the old way): exit", r.returncode, "|", (r.stderr or r.stdout).strip().splitlines()[-1][:260] if (r.stderr or r.stdout).strip() else "")
# 3) 고친 링크 받기
shutil.rmtree(linkdl.TOOLS, ignore_errors=True)
t0 = time.time()
ok = linkdl._install()
R("fixed link tool install: %s form=%s version=%s %.0fs msg=%s" % (ok, "module" if linkdl._is_module() else "binary", linkdl._tool_version(), time.time() - t0, linkdl._tool_err["msg"][:60]))


def go(label, url):
    dest = ROOT / "References" / "검사 프록시"
    shutil.rmtree(dest, ignore_errors=True)
    r = linkdl.start(url, dest)
    t, s = time.time(), r
    while time.time() - t < 300 and s.get("state") == "running":
        time.sleep(0.5)
        s = linkdl.status(r["id"])
    R("%s: %s file=%s size=%s %.0fs err=%s" % (label, s.get("state"), s.get("name"), s.get("size"), time.time() - t, s.get("error")))


go("download a video through the inspector", "https://github.com/mediaelement/mediaelement-files/raw/master/big_buck_bunny.mp4")
# 4) 받아쓰기 도구: pip → 직접 받기
subprocess.run([py, "-m", "pip", "uninstall", "-y", "-q", "sherpa-onnx", "sherpa-onnx-core"], capture_output=True)
t0 = time.time()
ok, why = netget.pip_install(py, ["sherpa-onnx", "numpy"], ["numpy", "sherpa_onnx"], name="transcribe_install")
R("transcription tool install: %s %.0fs %s" % (ok, time.time() - t0, why[-200:].replace("\n", " ")))
# 5) 글꼴·샘플 같은 파일 받기
try:
    d = netget.download("https://github.com/mediaelement/mediaelement-files/raw/master/big_buck_bunny.mp4", ROOT / "_build" / "dl_test.mp4", tries=2)
    R("plain file download: OK", d.stat().st_size)
except Exception as ex:
    R("plain file download: FAIL", repr(ex)[:200], "|", netget.explain(repr(ex), "파일을", "the file")[0])
# 6) Node·npm (AI 연결 도구 설치와 같은 방식)
import engines  # noqa: E402
node = engines.find_node() or engines._download_node(sys.stdout)
npm = engines._npm_cli(node)
R("node:", node, "npm:", bool(npm))
for label, env in (("npm without the computer's certificates (the old way)", dict(os.environ)), ("npm with the computer's certificates (fixed)", netget.node_env(dict(os.environ)))):
    pre = Path(os.environ.get("RUNNER_TEMP", ".")) / ("npm_" + str(int(time.time() * 1000)))
    r = subprocess.run([node, npm, "install", "-g", "--prefix", str(pre), "--no-fund", "--no-audit", "--fetch-retries", "0", "is-number@7.0.0"], capture_output=True, text=True, timeout=300, env=env)
    out = (r.stdout + "\n" + r.stderr)
    code = next((ln for ln in out.splitlines() if "code" in ln and "npm" in ln.lower()), "")
    R("%s: exit %s %s | extra ca: %s" % (label, r.returncode, code[:120], bool(env.get("NODE_EXTRA_CA_CERTS"))))
pem = netget.system_ca_pem()
R("certificate bundle:", pem, open(pem).read().count("BEGIN CERTIFICATE") if pem else 0, "| has the inspector's certificate:", ("mitmproxy" in subprocess.run(["certutil", "-dump", pem], capture_output=True, text=True, errors="replace").stdout) if pem and sys.platform == "win32" else "?")
for name in ("linktools", "transcribe_install", "downloads"):
    p = ROOT / "Review" / "logs" / (name + ".log")
    if p.exists():
        print("--- %s.log (tail)" % name)
        print(p.read_text("utf-8", errors="replace")[-1800:])
