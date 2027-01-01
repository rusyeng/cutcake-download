#!/usr/bin/env python3
"""점검용 가짜 Claude: 로그인 없이 'AI 가 첫 영상을 편집하는' 길을 그대로 지나가 본다.
진짜 AI 처럼 셸에서 python3(윈도우는 python) 으로 CutCake 도구를 부른다 — 개발 도구가 없는 맥에서도 되는지 보려는 것이다."""
import glob
import json
import os
import subprocess
import sys
import time

A = sys.argv[1:]
if "--version" in A:
    print("9.9.9 (Claude Code)"); sys.exit(0)
if A[:2] == ["auth", "status"]:
    print(json.dumps({"loggedIn": True, "authMethod": "test", "email": ""})); sys.exit(0)
if "-p" not in A:
    sys.exit(1)
if os.name == "nt":
    sys.stdin.read()
WIN = os.name == "nt"
PYN = "python" if WIN else "python3"


def say(t):
    print(json.dumps({"type": "assistant", "message": {"content": [{"type": "text", "text": t}]}}, ensure_ascii=False), flush=True)


def sh(c):
    if WIN:
        bash = os.environ.get("CLAUDE_CODE_GIT_BASH_PATH") or ""
        r = subprocess.run([bash, "-lc", c] if os.path.exists(bash) else c, shell=not os.path.exists(bash), capture_output=True, text=True, encoding="utf-8", errors="replace")
    else:
        r = subprocess.run(["/bin/zsh", "-lc", c], capture_output=True, text=True)
    if r.returncode:
        say(f"FAKE command failed ({r.returncode}): {c[:80]} :: {(r.stderr or r.stdout)[-600:]}"); sys.exit(1)
    return r.stdout


fb = max((p for p in glob.glob("Feedback/First_Video*_v1.json")), key=os.path.getmtime)
stem = os.path.basename(fb)[:-5]
proj = stem[:-3]
say("[단계:살펴보기] 원본을 봅니다")
say("python: " + sh(f"{PYN} -c 'import sys; print(sys.executable, sys.version.split()[0])'").strip())
sh(f'{PYN} Review/scan.py "RAW Footage/{proj}"')
say("[단계:구성] 컷을 정합니다")
clips = sorted(os.path.basename(p) for p in glob.glob(f"RAW Footage/{proj}/seoul_*.mp4"))
t, seg = 0.0, []
for c in clips:
    seg.append({"start": round(t, 3), "end": round(t + 0.8, 3), "file": c, "in": 0}); t += 0.8
os.makedirs("Exports/json", exist_ok=True)
with open(f"Exports/json/{stem}.edit.json", "w", encoding="utf-8") as f:
    json.dump({"output": stem + ".mp4", "source_dir": f"RAW Footage/{proj}", "width": 1920, "height": 1080, "fps": "30", "bitrate": "12M", "duration": t, "color_mode": "off",
               "music": {"file": f"BGM/{proj}/first_video_music.m4a", "parts": [[0, t]], "fade_out": 1.5}, "segments": seg}, f, ensure_ascii=False)
say("[단계:렌더] 렌더합니다")
say(sh(f"{PYN} Review/render_edit.py Exports/json/{stem}.edit.json")[-500:])
say("[단계:검수] 확인합니다")
d = json.load(open(fb, encoding="utf-8"))
for i in d["items"]:
    i.update(done=True, doneAt=time.strftime("%Y-%m-%dT%H:%M:%S"), doneNote="test")
json.dump(d, open(fb, "w", encoding="utf-8"), ensure_ascii=False)
print(json.dumps({"type": "result", "subtype": "success", "is_error": False, "result": "done"}), flush=True)
