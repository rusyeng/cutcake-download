#!/usr/bin/env python3
"""설치 점검 — 영상을 만들기 전에, 막힐 곳을 미리 찾는다.

AI 연결은 서버(notices)가 따로 본다. 여기는 그 밖의 것: 영상 도구(ffmpeg), 작업용 파이썬 도구, 디스크 여유, 폴더에 쓸 수 있는지, 원본이 있는지.
결과는 화면 위쪽 알림으로 뜨고, 꼭 필요한 것이 없으면 새 작업을 시작하기 전에 이유를 알려 준다.
개선 참여를 켠 사용자는 어떤 항목이 걸렸는지 이름만(ffmpeg·tools·disk·write·raw) 익명으로 보낸다.
"""
import os
import shutil
import subprocess
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
MEDIA = {".mp4", ".mov", ".m4v", ".mxf", ".avi", ".mkv", ".mts", ".jpg", ".jpeg", ".png", ".heic", ".arw", ".cr3", ".nef", ".dng", ".raf"}
_cache = {"t": 0, "items": None}
_tools = {"t": 0, "ok": None}


def _venv_python():
    return ROOT / "_build" / "reels_venv" / ("Scripts/python.exe" if os.name == "nt" else "bin/python")


def _tools_ok():
    """작업용 파이썬에 그림 도구(cv2·numpy·PIL)가 들어 있는지. 한 번 되면 다시 보지 않고, 안 되면 10분마다 다시 본다."""
    now = time.time()
    if _tools["ok"] is True or (_tools["ok"] is False and now - _tools["t"] < 600) or _tools.get("busy"):
        return _tools["ok"] is not False          # 아직 모르면 괜찮다고 본다 (확인은 뒤에서 한다. 화면을 멈추지 않는다)

    def work():
        py = _venv_python()
        ok = False
        try:
            cmd = [str(py) if py.exists() else sys.executable, "-c", "import cv2, numpy, PIL"]
            kw = {"creationflags": 0x08000000} if os.name == "nt" else {}
            ok = subprocess.run(cmd, capture_output=True, timeout=60, **kw).returncode == 0
        except Exception:
            ok = False
        if not ok and py.exists() and time.time() - _tools.get("fixed", 0) > 3600:
            # 설치할 때 받지 못한 것(인터넷이 끊겼거나 막힌 경우)을 스스로 다시 받아 본다. 한 시간에 한 번만.
            _tools["fixed"] = time.time()
            try:
                import netget
                ok, _why = netget.pip_install(py, ["numpy", "opencv-python-headless<5", "pillow"], ["cv2", "numpy", "PIL"], name="tools_install")
            except Exception:
                pass
        _tools.update(t=time.time(), ok=ok, busy=False)
        _cache["items"] = None

    _tools["busy"] = True
    import threading
    threading.Thread(target=work, daemon=True).start()
    return _tools["ok"] is not False


def _has_raw():
    d = ROOT / "RAW Footage"
    try:
        n = 0
        for proj in d.iterdir():
            if not proj.is_dir() or proj.name.startswith(("_", ".")):
                continue
            for f in proj.rglob("*"):
                n += 1
                if f.suffix.lower() in MEDIA:
                    return True
                if n > 3000:
                    return False
    except Exception:
        pass
    return False


def _can_write():
    d = ROOT / "Exports"
    try:
        d.mkdir(exist_ok=True)
        p = d / f".write_test_{os.getpid()}"
        p.write_text("x", "utf-8")
        p.unlink()
        return True
    except Exception:
        return False


def check(force=False):
    """[{id, ok, hard, ko, en}] — hard 는 이것 없이는 영상을 만들 수 없다는 뜻."""
    now = time.time()
    if not force and _cache["items"] is not None and now - _cache["t"] < 30:
        return _cache["items"]
    items = []
    ff = bool(shutil.which("ffmpeg")) and bool(shutil.which("ffprobe"))
    getting = False
    if not ff:                                   # 맥: Homebrew 없이 CutCake 폴더 안에 받아 본다 (뒤에서 한 번)
        try:
            import fftool
            st = fftool.start_bg()
            ff, getting = st == "ok", st == "running"
        except Exception:
            pass
    if getting:
        items.append({"id": "ffmpeg", "ok": False, "hard": True,
                      "ko": "{영상 도구(ffmpeg)를} {받고 있습니다.} {1~2분 뒤에} {다시 눌러 주십시오.}",
                      "en": "Downloading the video tool (ffmpeg). Please try again in a minute or two."})
    else:
        items.append({"id": "ffmpeg", "ok": ff, "hard": True,
                      "ko": "{영상 도구(ffmpeg)를} {찾지 못했습니다.} {인터넷 연결을 확인하고} {CutCake 설치 프로그램을} {다시 실행해 주십시오.}",
                      "en": "The video tool (ffmpeg) was not found. Check your internet connection and run the CutCake installer again."})
    wr = _can_write()
    items.append({"id": "write", "ok": wr, "hard": True,
                  "ko": "{작업 폴더에} {파일을 쓸 수 없습니다.} {폴더 권한을 확인하거나} {다른 위치에 설치해 주십시오.}",
                  "en": "CutCake cannot write to its work folder. Check the folder permissions or install it somewhere else."})
    try:
        free = shutil.disk_usage(str(ROOT)).free / 1e9
    except Exception:
        free = 99.0
    items.append({"id": "disk", "ok": free >= 5, "hard": free < 1,
                  "ko": f"{{디스크 여유 공간이}} {{{free:.1f}GB 남았습니다.}} {{영상을 만들려면}} {{5GB 이상 비워 주십시오.}}",
                  "en": f"Only {free:.1f} GB of disk space is free. Free up at least 5 GB before making a video."})
    items.append({"id": "tools", "ok": bool(_tools_ok()), "hard": False,
                  "ko": "{보정 도구가} {설치되지 않았습니다.} {손떨림·피부·레퍼런스 분석이} {빠질 수 있습니다.} {CutCake 설치 프로그램을} {다시 실행해 주십시오.}",
                  "en": "Some image tools are not installed, so stabilization, skin retouch and reference analysis may be skipped. Please run the CutCake installer again."})
    items.append({"id": "raw", "ok": _has_raw(), "hard": False, "quiet": True,          # 처음에는 누구나 비어 있다 → 알림으로 띄우지 않는다
                  "ko": "{원본 폴더에} {영상이 없습니다.}", "en": "There is no footage in the footage folder yet."})
    _cache.update(t=now, items=items)
    return items


def failed():
    return [i["id"] for i in check() if not i["ok"]]


def blocker(en=False):
    """새 작업을 시작할 수 없는 이유 한 줄. 없으면 None."""
    for i in check():
        if not i["ok"] and i.get("hard"):
            return (i["en"] if en else i["ko"]).replace("{", "").replace("}", "")
    return None


if __name__ == "__main__":
    import json
    print(json.dumps(check(True), ensure_ascii=False, indent=1))
