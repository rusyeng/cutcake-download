"""링크 받기 점검 — 설치된 CutCake 폴더(ROOT)를 받아 그 안의 linkdl 로 실제로 받아 본다. 사용법: python linktest.py <ROOT> [fresh]"""
import os
import shutil
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(sys.argv[1]).resolve()
sys.path.insert(0, str(ROOT / "Review"))
import linkdl  # noqa: E402

MP4 = "https://github.com/mediaelement/mediaelement-files/raw/master/big_buck_bunny.mp4"
ARCHIVE = "https://archive.org/details/BigBuckBunny_124"
YT = "https://www.youtube.com/watch?v=jNQXAC9IVRw"


def R(*a):
    print("RESULT", *a, flush=True)


def go(label, url, best=False, wait=420):
    dest = ROOT / "References" / "링크 점검"
    shutil.rmtree(dest, ignore_errors=True)
    r = linkdl.start(url, dest, best=best)
    if r.get("error"):
        R(label, "start error:", r["error"])
        return None
    t, steps, s = time.time(), [], r
    while time.time() - t < wait:
        s = linkdl.status(r["id"])
        if s.get("step") not in steps:
            steps.append(s.get("step"))
        if s["state"] != "running":
            break
        time.sleep(0.5)
    R("%s: %s steps=%s file=%s size=%s %.0fs err=%s | en=%s" % (label, s["state"], steps, s.get("name"), s.get("size"), time.time() - t, s.get("error"), (s.get("error_en") or "")[:70]))
    return s


R("python for tool:", linkdl._py(), linkdl._py_version(), "| old python:", linkdl._old_python(), "| ways:", [n for n, _ in linkdl._ways()], "| bin:", linkdl.BIN_NAME)
R("ffmpeg:", shutil.which("ffmpeg"), "| deno:", shutil.which("deno"), "| node22:", linkdl._node22())
if "fresh" in sys.argv:
    shutil.rmtree(linkdl.TOOLS, ignore_errors=True)
t = time.time()
ok = linkdl._install()
R("install: %s form=%s version=%s ejs=%s %.0fs" % (ok, "module" if linkdl._is_module() else "binary", linkdl._tool_version(), (linkdl.TOOLS / "yt_dlp_ejs").is_dir(), time.time() - t))
go("direct mp4", MP4)
# 묵은 도구: 옛 버전을 넣어 두면 받기 전에 스스로 올리는지
if linkdl._is_module():
    vp = linkdl.TOOLS / "yt_dlp" / "version.py"
    keep = vp.read_text("utf-8")
    import re as _re
    vp.write_text(_re.sub(r"__version__\s*=\s*['\"][\d.]+['\"]", "__version__ = '2026.03.01'", keep), "utf-8")
    linkdl._fresh["at"] = 0
    R("stale tool: pretend version", linkdl._tool_version())
    go("direct mp4 with a stale tool", MP4)
    R("stale tool: version after", linkdl._tool_version())
go("archive.org (real extractor, 1080 limit)", ARCHIVE)
go("archive.org best", ARCHIVE, best=True)

# 유튜브: 이 컴퓨터(데이터센터)는 유튜브가 막는 일이 많다 → 넘기는 설정과 yt-dlp 가 JS 도구를 알아보는지만 본다
job = {}
js = linkdl._js_args(job, YT)
R("youtube js args:", js)
try:
    p = subprocess.run(linkdl._tool_cmd() + ["-v", "--simulate", "--no-playlist"] + js + ["--", YT], capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=240, env=linkdl._env())
    for ln in (p.stdout + "\n" + p.stderr).splitlines():
        if any(k in ln for k in ("JS runtimes", "JS Challenge", "ejs", "EJS", "WARNING", "ERROR", "Optional libraries")):
            R("  yt:", ln[:300])
    R("youtube simulate exit:", p.returncode)
except Exception as ex:
    R("youtube simulate EXC", repr(ex)[:200])
go("youtube through the program", YT)

# Node 가 없는 컴퓨터: 받아 오는지
real_which, real_our = shutil.which, None
try:
    import engines
    real_our = engines._our_node
    had = engines._our_node()
    if not had:
        linkdl.shutil.which = lambda n, *a, **k: None if n in ("node", "deno") else real_which(n, *a, **k)
        for pth in ("/opt/homebrew/bin/node", "/usr/local/bin/node"):
            pass
        t = time.time()
        linkdl._js_tried["at"] = 0
        _n22 = linkdl._node22
        linkdl._node22 = lambda: (engines._our_node() if engines._our_node() else None)
        js2 = linkdl._js_args({}, YT)
        R("no node on this computer → fetched: %s args=%s %.0fs" % (bool(engines._our_node()), js2, time.time() - t))
        linkdl._node22 = _n22
    else:
        R("CutCake node already there:", had)
finally:
    linkdl.shutil.which = real_which

# 나머지 길도 하나씩 강제로
for name, get in (("pip", linkdl._get_pip), ("pypi", linkdl._get_pypi), ("github", linkdl._get_github), ("binary", linkdl._get_binary)):
    if name == "github" and linkdl._py_version() < (3, 11):
        continue
    shutil.rmtree(linkdl.TOOLS, ignore_errors=True)
    linkdl._ways = (lambda n, g: (lambda: ((n, g),)))(name, get)
    t = time.time()
    ok = linkdl._install()
    R("forced way %s: install=%s form=%s version=%s ejs=%s %.0fs" % (name, ok, "module" if linkdl._is_module() else "binary", linkdl._tool_version(), (linkdl.TOOLS / "yt_dlp_ejs").is_dir(), time.time() - t))
    if ok:
        go("  direct mp4 via " + name, MP4)
try:
    print("--- linktools.log (tail)")
    print(open(linkdl.LOG, encoding="utf-8").read()[-3500:])
except Exception as ex:
    print("no log", ex)
