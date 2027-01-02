#!/usr/bin/env python3
"""설치본에서 '첫 영상 만들기' 버튼이 끝까지 가는지 점검한다 (AI 만 가짜, 나머지는 사용자가 쓰는 그대로).
  <아무 파이썬> first_video.py <작업 폴더> <서버를 돌릴 파이썬> [포트]
줄마다 RESULT … 를 찍고, 실패가 있으면 1 로 끝난다."""
import json
import os
import subprocess
import sys
import tempfile
import time
import urllib.request
from pathlib import Path

WS, PY, PORT = Path(sys.argv[1]).resolve(), sys.argv[2], int(sys.argv[3]) if len(sys.argv) > 3 else 8791
HERE = Path(__file__).resolve().parent
T = Path(tempfile.mkdtemp())
bad = []


def res(n, ok, d=""):
    if not ok:
        bad.append(n)
    print(f"RESULT {n}: {'OK' if ok else 'FAIL'} {str(d)[:400]}".replace("\n", " | "), flush=True)


def get(p, body=None):
    r = urllib.request.Request(f"http://127.0.0.1:{PORT}{p}", data=None if body is None else json.dumps(body).encode(), headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(r, timeout=40) as f:
        b = f.read().decode("utf-8", "replace")
    return json.loads(b) if p.startswith("/api") else b


if os.name == "nt":
    fake = T / "claude.cmd"
    fake.write_text(f'@"{PY}" "{HERE / "fake_claude.py"}" %*\r\n', "utf-8")
else:
    fake = T / "claude"
    fake.write_text(f'#!/bin/sh\nexec "{PY}" "{HERE / "fake_claude.py"}" "$@"\n')
    fake.chmod(0o755)
env = dict(os.environ, CLAUDE_BIN=str(fake), REVIEW_PORT=str(PORT), CUTCAKE_STATE_DIR=str(T / "state"), CUTCAKE_NO_OPEN="1", PYTHONUTF8="1", PYTHONIOENCODING="utf-8")
if os.name != "nt":                       # 로그인할 때 켜지는 서버와 같은 경로 (러너에 깔린 것에 기대지 않는다)
    env["PATH"] = os.environ.get("CUTCAKE_TEST_PATH") or f"/usr/bin:/bin:/usr/sbin:/sbin:{WS}/_build/tools/bin"
    env.pop("DEVELOPER_DIR", None)
log = open(T / "server.log", "w")
srv = subprocess.Popen([PY, str(WS / "Review" / "server.py")], cwd=str(WS), env=env, stdout=log, stderr=subprocess.STDOUT)
try:
    for _ in range(60):
        try:
            get("/api/first"); break
        except Exception:
            time.sleep(0.5)
    for p, w in (("/start", "Connect Claude"), ("/easy", "trySample"), ("/setup", "from=start"), ("/", "CutCake")):
        try:
            b = get(p); res("page " + p, w in b, len(b))
        except Exception as e:
            res("page " + p, False, e)
    for lang in (sys.argv[4].split(",") if len(sys.argv) > 4 else ("ko", "en")):
        t0 = time.time(); get("/api/first", {"lang": lang}); s = {}
        while time.time() - t0 < 420:
            s = get("/api/first")
            if s["state"] in ("done", "failed"):
                break
            time.sleep(1)
        res(f"first video ({lang}) starts", s.get("state") == "done", s)
        if s.get("state") != "done":
            continue
        v, j = s["video"], {}
        while time.time() - t0 < 900:
            js = [x for x in get("/api/jobs").get("jobs", []) if x.get("video") == v]
            j = js[0] if js else {}                # 새 작업이 앞에 온다 (간편 화면과 같은 방식)
            if j.get("state") in ("done", "failed"):
                break
            time.sleep(2)
        f = WS / "Exports" / v
        d = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(f)], capture_output=True, text=True,
                           env=dict(os.environ, PATH=os.environ["PATH"] + os.pathsep + str(WS / "_build" / "tools" / "bin"))).stdout.strip()
        ok = j.get("state") == "done" and f.is_file() and abs(float(d or 0) - 12.8) < 0.4
        res(f"first video ({lang}) finished", ok, f"{v} {d}s in {time.time() - t0:.0f}s job={j.get('state')} {j.get('error') or ''}")
        lp = WS / "Review" / "logs" / (Path(v).stem + ".apply.log")
        L = lp.read_text("utf-8", "replace") if lp.exists() else ""
        print("RESULT " + next((x for x in L.splitlines() if x.startswith("python:")), "python: ?"), flush=True)
        if not ok:
            print(L[-2500:])
            continue
        # 완성 영상이 실제 브라우저(윈도우 Edge, 맥 Chrome)에서 재생되는지, 브라우저가 못 트는 형식이면 사본으로 바뀌는지
        names = [v]
        if lang == "ko" or len(sys.argv) > 4:
            hv = "Playback_HEVC_v1.mp4"; ff = dict(os.environ, PATH=os.environ["PATH"] + os.pathsep + str(WS / "_build" / "tools" / "bin"))
            r = subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", str(f), "-map", "0:v:0", "-map", "0:a:0", "-c:v", "libx265", "-preset", "ultrafast", "-tag:v", "hvc1",
                                "-c:a", "copy", "-movflags", "+faststart", str(WS / "Exports" / hv)], capture_output=True, text=True, env=ff)
            res("make HEVC sample", r.returncode == 0, r.stderr[-200:])
            names += [hv] if r.returncode == 0 else []
        for n in names:
            r = subprocess.run([sys.executable, str(HERE / "playback.py"), str(PORT), n], capture_output=True, text=True, encoding="utf-8", errors="replace", env=dict(os.environ, PYTHONUTF8="1"))
            print(r.stdout.strip() or r.stderr[-800:], flush=True)
            if r.returncode:
                bad.append("playback " + n)
        if lang == "ko" or len(sys.argv) > 4:
            import shutil
            new = v.replace("_v1.", "_v12."); shutil.copyfile(f, WS / "Exports" / v.replace("_v1.", "_v9.")); shutil.copyfile(f, WS / "Exports" / new)
            r = subprocess.run([sys.executable, str(HERE / "playback.py"), str(PORT), v, "", new], capture_output=True, text=True, encoding="utf-8", errors="replace", env=dict(os.environ, PYTHONUTF8="1"))
            print("RESULT reopen shows newest: " + ("OK" if not r.returncode else "FAIL") + " " + (r.stdout.strip() or r.stderr[-800:])[-400:], flush=True)
            if r.returncode:
                bad.append("reopen")
            for x in ("_v9.", "_v12."):
                (WS / "Exports" / v.replace("_v1.", x)).unlink(missing_ok=True)
finally:
    srv.terminate()
    try:
        srv.wait(10)
    except Exception:
        srv.kill()
    log.close()
    if bad:
        print((T / "server.log").read_text("utf-8", "replace")[-2500:])
print("RESULT SUMMARY: " + ("ALL OK" if not bad else "FAILED " + ", ".join(bad)))
sys.exit(1 if bad else 0)
