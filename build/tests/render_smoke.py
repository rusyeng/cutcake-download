#!/usr/bin/env python3
"""CutCake 설치본 실제 렌더 점검 (윈도우·맥 러너와 개발 환경에서 같이 쓴다).

  <CutCake 파이썬> render_smoke.py <작업 폴더>

작업 폴더 안에 작은 시험 원본을 만들고, 설치된 Review/*.py 를 그대로 실행해 본다. 줄마다 "RESULT <이름>: OK|FAIL|SKIP ..." 를 찍는다.
표준 라이브러리와 ffmpeg 만 쓴다.
"""
import json
import os
import re
import subprocess
import sys
import urllib.request
from pathlib import Path

WS = Path(sys.argv[1]).resolve()
PY = sys.executable
PROJ = "smoke 테스트"                     # 공백·한글이 든 폴더 이름
RAW = WS / "RAW Footage" / PROJ
JS = WS / "Exports" / "json"
ENV = dict(os.environ, CUTCAKE_NO_HINT="1", PYTHONUTF8="1", PYTHONIOENCODING="utf-8")
FAILS = []


def out(name, ok, detail=""):
    tag = "OK" if ok is True else "SKIP" if ok is None else "FAIL"
    if ok is False:
        FAILS.append(name)
    print(f"RESULT {name}: {tag} {str(detail).strip()[:420]}".replace("\n", " | "), flush=True)


def sh(cmd, timeout=900, cwd=None):
    r = subprocess.run([str(x) for x in cmd], capture_output=True, text=True, encoding="utf-8", errors="replace",
                       timeout=timeout, cwd=str(cwd or WS), env=ENV)
    return r.returncode, (r.stdout or ""), (r.stderr or "")


def ff(*a):
    rc, o, e = sh(["ffmpeg", "-v", "error", "-y", *a])
    return rc == 0, e[-300:]


def tail(o, e):
    t = (e.strip() or o.strip()).splitlines()
    return " | ".join(t[-3:])[-400:]


def make_media():
    for d in (RAW, JS, WS / "BGM", WS / "LUTs", WS / "Feedback"):
        d.mkdir(parents=True, exist_ok=True)
    res = {}
    res["a"] = ff("-f", "lavfi", "-i", "testsrc2=s=1280x720:r=30:d=3", "-f", "lavfi", "-i", "sine=f=330:d=3",
                  "-c:v", "libx264", "-pix_fmt", "yuv420p", "-c:a", "aac", "-shortest", RAW / "a.mp4")
    res["b_noaudio"] = ff("-f", "lavfi", "-i", "testsrc2=s=1280x720:r=30:d=3", "-vf", "hue=h=40",
                          "-c:v", "libx264", "-pix_fmt", "yuv420p", RAW / "b_noaudio.mp4")
    res["rot"] = ff("-display_rotation", "90", "-i", RAW / "a.mp4", "-c", "copy", RAW / "rot.mp4")
    hl = None
    for enc in (["-c:v", "libx265", "-x265-params", "log-level=error"], ["-c:v", "hevc_videotoolbox"], ["-c:v", "libx264"]):
        meta = [] if "libx264" in enc else ["-bsf:v", "hevc_metadata=colour_primaries=9:transfer_characteristics=18:matrix_coefficients=9"]
        hl = ff("-f", "lavfi", "-i", "testsrc2=s=1280x720:r=30:d=3", "-pix_fmt", "yuv420p10le", *enc, *meta,
                "-color_primaries", "bt2020", "-color_trc", "arib-std-b67", "-colorspace", "bt2020nc", RAW / "hlg.mov")
        if hl[0]:
            break
    res["hlg"] = hl
    # 사진: 검정 바탕 가운데 흰 정사각형 → 렌더 뒤에도 정사각형이어야 한다 (찌그러지면 안 된다)
    sq = "color=c=black:s={w}x{h},drawbox=x=(iw-{s})/2:y=(ih-{s})/2:w={s}:h={s}:color=white:t=fill"
    res["land"] = ff("-f", "lavfi", "-i", sq.format(w=3000, h=2000, s=900), "-frames:v", "1", RAW / "land 3x2.jpg")
    res["port"] = ff("-f", "lavfi", "-i", sq.format(w=2000, h=3000, s=900), "-frames:v", "1", RAW / "port.png")
    res["odd"] = ff("-f", "lavfi", "-i", sq.format(w=1600, h=1200, s=500), "-frames:v", "1", RAW / "50%할인 it's.jpg")
    res["music"] = ff("-f", "lavfi", "-i", "sine=f=220:d=30", WS / "BGM" / "smoke.wav")
    with open(WS / "LUTs" / "smoke lut.cube", "w", encoding="ascii") as f:
        f.write("LUT_3D_SIZE 2\n")
        for b in (0, 1):
            for g in (0, 1):
                for r in (0, 1):
                    f.write(f"{r * 0.95:.3f} {g:.3f} {b * 0.9:.3f}\n")
    bad = {k: v[1] for k, v in res.items() if not v[0]}
    out("media", not bad, bad or "made: " + ", ".join(res))
    rc, o, e = sh(["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries", "stream=color_transfer,pix_fmt,codec_name",
                   "-of", "csv=p=0", RAW / "hlg.mov"])
    out("hlg tag", "arib-std-b67" in o, o.strip())


def edl(name, segs, w=1280, h=720, music=True, **top):
    t, rows = 0.0, []
    for s in segs:
        d = float(s.pop("d", 1.5))
        rows.append(dict({"start": round(t, 3), "end": round(t + d, 3), "in": 0}, **s))
        t = round(t + d, 3)
    e = {"output": f"{name}_v1.mp4", "source_dir": f"RAW Footage/{PROJ}", "width": w, "height": h, "fps": "30", "bitrate": "6M",
         "duration": t, "segments": rows, "color_mode": "off"}
    if music:
        e["music"] = {"file": "BGM/smoke.wav", "parts": [[0, t]], "fade_out": 0.3}
    e.update(top)
    p = JS / f"{name}_v1.edit.json"
    p.write_text(json.dumps(e, ensure_ascii=False, indent=1), "utf-8")
    for old in (WS / "Exports" / e["output"],):
        if old.exists():
            old.unlink()
    return p, e


def render(name, segs, **kw):
    """→ (성공, 설명, 결과 파일)"""
    try:
        p, e = edl(name, segs, **kw)
        rc, o, er = sh([PY, "Review/render_edit.py", f"Exports/json/{p.name}"], timeout=1200)
        v = WS / "Exports" / e["output"]
        if rc != 0 or not v.is_file():
            return False, tail(o, er), v
        rc2, o2, _ = sh(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", v])
        dur = float(o2.strip() or 0)
        notes = " ".join(x for x in o.splitlines() if x.startswith("알림"))[:160]
        return abs(dur - e["duration"]) < 0.2, f"{dur:.2f}s (want {e['duration']}) {notes}", v
    except Exception as ex:
        return False, f"{type(ex).__name__}: {ex}", None


def white_box(video, t):
    """t 초 프레임에서 흰 사각형의 (너비, 높이)"""
    rc, o, e = sh(["ffmpeg", "-v", "info", "-ss", f"{t:.2f}", "-i", video, "-frames:v", "3",
                   "-vf", "cropdetect=limit=0.1:round=2:reset=1", "-f", "null", "-"])
    m = re.findall(r"crop=(\d+):(\d+):", e)
    return (int(m[-1][0]), int(m[-1][1])) if m else None


def volume(video):
    rc, o, e = sh(["ffmpeg", "-v", "info", "-i", video, "-af", "volumedetect", "-vn", "-f", "null", "-"])
    m = re.search(r"mean_volume: (-?[\d.]+) dB", e)
    return float(m.group(1)) if m else None


def main():
    rc, o, e = sh([PY, "-c", "import sys,platform;print(platform.platform(), sys.version.split()[0])"])
    ver = ""
    try:
        ver = re.search(r'VERSION = "([^"]+)"', (WS / "Review" / "license.py").read_text("utf-8")).group(1)
    except Exception:
        pass
    rc2, o2, _ = sh(["ffmpeg", "-version"])
    out("env", True, f"cutcake {ver} | {o.strip()} | {o2.splitlines()[0][:60] if o2 else 'no ffmpeg'}")
    mods = {}
    for m in ("numpy", "cv2", "PIL", "pycapcut", "rawpy", "pillow_heif"):
        rc, o, e = sh([PY, "-c", f"import {m};print(getattr({m},'__version__','ok'))"])
        mods[m] = o.strip() if rc == 0 else "-"
    out("modules", mods["numpy"] != "-" and mods["PIL"] != "-", mods)
    make_media()

    # 사진 준비
    rc, o, e = sh([PY, "Review/photos.py", f"RAW Footage/{PROJ}"])
    try:
        d = json.loads(o.strip().splitlines()[-1])
        out("photos.py", d.get("ok") and d.get("count") == 3, f"count={d.get('count')} skipped={d.get('skipped')}")
        ph = {Path(x["from"]).name: x["file"] for x in d.get("photos", [])}
    except Exception:
        out("photos.py", False, tail(o, e))
        ph = {}

    out("render basic", *render("s_basic", [{"file": "a.mp4"}, {"file": "b_noaudio.mp4"}])[:2])
    out("render LUT (LUTs/*.cube)", *render("s_lut", [{"file": "a.mp4"}, {"file": "b_noaudio.mp4"}], lut="LUTs/smoke lut.cube")[:2])
    out("render LUT strength 0.6", *render("s_lut2", [{"file": "a.mp4"}], lut="LUTs/smoke lut.cube", lut_strength=0.6)[:2])
    out("render HDR(HLG) source", *render("s_hdr", [{"file": "hlg.mov"}, {"file": "a.mp4"}])[:2])
    out("render stab", *render("s_stab", [{"file": "a.mp4", "stab": 0.5}], stab_version=2)[:2])
    out("render portrait-phone clip + stab", *render("s_rot", [{"file": "rot.mp4", "stab": 0.5}, {"file": "rot.mp4", "in": 1}],
                                                     w=720, h=1280, stab_version=2)[:2])
    out("render nat on clip without audio", *render("s_nat", [{"file": "a.mp4", "nat": 0.4}, {"file": "b_noaudio.mp4", "nat": 0.4}])[:2])
    ok, det, v = render("s_talk", [{"file": "a.mp4"}, {"file": "a.mp4", "in": 1}], music=False)
    vol = volume(v) if ok and v else None
    out("render without music (talk)", ok and vol is not None and vol > -60, f"{det} mean_volume={vol}")

    if ph:
        segs = [{"file": "a.mp4"}, {"file": ph.get("land 3x2.jpg", "x"), "d": 2, "punch": 0.0},
                {"file": ph.get("port.png", "x"), "d": 2}, {"file": ph.get("50%할인 it's.jpg", "x"), "d": 2}]
        ok, det, v = render("s_photo", segs)
        out("render photos", ok, det)
        if ok:
            for label, t, tol in (("3:2 photo in 16:9", 2.5, 0.04), ("portrait photo in 16:9", 4.5, 0.04), ("4:3 photo", 6.5, 0.04)):
                b = white_box(v, t)
                good = bool(b) and abs(b[0] / float(b[1]) - 1) <= tol
                out(f"no distortion: {label}", good, f"white square renders as {b}")
        out("render nat on photo", *render("s_photonat", [{"file": "a.mp4"}, {"file": ph.get("land 3x2.jpg", "x"), "nat": 0.3}])[:2])
    else:
        out("render photos", None, "no photos prepared")

    # 색 맞추기
    p, _ = edl("s_cm", [{"file": "a.mp4"}, {"file": "b_noaudio.mp4"}, {"file": "hlg.mov"}])
    e_ = json.loads(p.read_text("utf-8"))
    e_.pop("color_mode", None)
    p.write_text(json.dumps(e_, ensure_ascii=False), "utf-8")
    rc, o, e = sh([PY, "Review/colormatch.py", f"Exports/json/{p.name}", "--write", f"--sheet=Exports/json/s_cm.color.jpg"])
    try:
        d = json.loads(o.strip().splitlines()[-1])
        skipped = [s for s in d.get("segments", []) if s.get("skip")]
        out("colormatch --write", bool(d.get("ok")) and not skipped, f"cuts={d.get('cuts')} before={d.get('before')} skipped={skipped}")
    except Exception:
        out("colormatch --write", False, tail(o, e))
    rc, o, e = sh([PY, "Review/colormatch.py", "--scan", f"RAW Footage/{PROJ}"])
    try:
        d = json.loads(o.strip().splitlines()[-1])
        out("colormatch --scan", bool(d.get("ok")), f"files={len(d.get('files', []))} note={d.get('note', '')}")
    except Exception:
        out("colormatch --scan", False, tail(o, e))

    # 자막 PNG → overlay
    rc, o, e = sh([PY, "Review/subtitle.py", "render", "--design", "clean", "--role", "caption", "--text", "자막 테스트", "--frame", "1280x720",
                   "--out", "Exports/cap/smoke/01.png"])
    try:
        ov = json.loads(o[o.index("{"):])["overlay"]
        ov.update(start=0.2, end=1.2)
        out("render subtitle overlay", *render("s_sub", [{"file": "a.mp4"}], overlays=[ov])[:2])
    except Exception:
        out("render subtitle overlay", False, tail(o, e))

    # 리뷰 서버: 다른 웹사이트의 요청은 막고, 같은 화면·도구의 요청은 받는다
    try:
        base = "http://127.0.0.1:8765"
        op = urllib.request.build_opener(urllib.request.ProxyHandler({}))

        def call(path, headers=None, data=None):
            try:
                r = op.open(urllib.request.Request(base + path, data=data, headers=headers or {}), timeout=10)
                return r.status
            except urllib.error.HTTPError as ex:
                return ex.code
        st = call("/api/license")
        if st != 200:
            out("server guard", None, f"server not reachable ({st})")
        else:
            cross = call("/api/feedback?video=x.mp4", {"Origin": "https://other.example", "Content-Type": "text/plain"}, b"{}")
            img = call("/api/videos", {"Sec-Fetch-Site": "cross-site"})
            same = call("/api/videos", {"Origin": base, "Sec-Fetch-Site": "same-origin"})
            icon = call("/api/videos", {"Host": "cutcake.localhost:8765", "Origin": "http://cutcake.localhost:8765", "Sec-Fetch-Site": "same-origin"})
            out("server guard", cross == 403 and img == 403 and same == 200 and icon == 200,
                f"cross-site POST={cross} cross-site GET={img} same-origin GET={same} app-window(cutcake.localhost) GET={icon}")
    except Exception as ex:
        out("server guard", None, f"server not reachable: {ex}")

    print(f"RESULT SUMMARY: {'ALL OK' if not FAILS else 'FAILED: ' + '; '.join(FAILS)}", flush=True)


if __name__ == "__main__":
    main()
