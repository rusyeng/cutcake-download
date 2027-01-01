"""맥 실제 시험 — 링크 받기. 사용법: <작업 폴더>/_build/reels_venv/bin/python mactest.py <작업 폴더>"""
import shutil
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(sys.argv[1]).resolve()
sys.path.insert(0, str(ROOT / "Review"))
import linkdl  # noqa: E402

YT = "https://www.youtube.com/watch?v=jNQXAC9IVRw"          # 19초짜리 공개 영상
MP4 = "https://github.com/mediaelement/mediaelement-files/raw/master/big_buck_bunny.mp4"


def R(*a):
    print("RESULT", *a, flush=True)


def go(label, url, best=False):
    dest = ROOT / "References" / "_링크 시험"
    r = linkdl.start(url, dest, best=best)
    if r.get("error"):
        return R(label, "시작 못 함:", r["error"])
    t, steps, s = time.time(), [], r
    while time.time() - t < 600:
        s = linkdl.status(r["id"])
        if s.get("step") not in steps:
            steps.append(s.get("step"))
        if s["state"] != "running":
            break
        time.sleep(0.5)
    R("%s: %s 단계=%s 파일=%s 크기=%s %.0f초 오류=%s" % (label, s["state"], steps, s.get("name"), s.get("size"), time.time() - t, s.get("error")))
    if s["state"] == "done":
        f = ROOT / s["file"]
        try:
            p = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries", "stream=width,height,codec_name", "-of", "csv=p=0", str(f)], capture_output=True, text=True, timeout=60)
            R("   화면:", p.stdout.strip())
        except Exception as ex:
            R("   ffprobe 안 됨:", repr(ex)[:100])


R("파이썬:", linkdl._py(), linkdl._py_version(), "| 옛 파이썬:", linkdl._old_python(), "| 순서:", [n for n, _ in linkdl._ways()])
R("지금 도구:", "있음" if linkdl._has_tool() else "없음", "모듈" if linkdl._is_module() else "실행 파일", linkdl._tool_version())
R("ffmpeg:", shutil.which("ffmpeg"), "| deno:", shutil.which("deno"), "| node22:", linkdl._node22())
go("직접 파일", MP4)
R("유튜브 설정:", linkdl._js_args({}, YT))
go("유튜브 (레퍼런스, 1080까지)", YT)
go("유튜브 (내 영상 다시 편집, 최고 화질)", YT, best=True)
R("받은 뒤 도구:", "모듈" if linkdl._is_module() else "실행 파일", linkdl._tool_version(), "풀이 스크립트:", (linkdl.TOOLS / "yt_dlp_ejs").is_dir())
print("--- linktools.log (끝부분)")
try:
    print(open(linkdl.LOG, encoding="utf-8").read()[-2500:])
except Exception as ex:
    print("기록 없음", ex)
