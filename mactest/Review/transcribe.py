#!/usr/bin/env python3
"""말소리 받아쓰기 — 영상에서 사람이 한 말을 글과 시각으로 뽑는다 (Whisper).

  python3 Review/transcribe.py --edl Exports/json/<이름>.edit.json     편집한 영상의 시간으로 받아쓴다 (말자막용)
  python3 Review/transcribe.py "<원본 파일>" [--ss 0 --t 60]            원본 한 개를 받아쓴다 (컷 고르기용)
  python3 Review/transcribe.py --status                                 받아 둔 모델과 지금 쓰는 모델
  옵션: --lang ko|en|ja|…(없으면 알아서 판단)   --model std|best   --fresh(저장해 둔 결과를 쓰지 않음)

모델은 두 가지다. 처음 쓸 때 한 번 내려받아 _build/asr 에 둔다.
  std   기본. 약 640MB 를 받아 380MB 를 쓴다.
  best  가장 정확하다. 약 1.1GB 를 받아 1.8GB 를 쓴다. 느리다 (std 의 3~5배).
        사용자가 "자막이 틀렸다 · 잘못 받아썼다" 고 수정 요청을 하면 --model best 로 다시 받아쓴다.
        한 번 best 를 쓰면 그 뒤로는 --model 을 주지 않아도 best 를 쓴다.

결과(JSON): segments[] = {start, end, text, words[{t, w}]}.
  start·end 는 말소리가 실제로 난 구간이다. words 의 t 는 구간 안에서 글자 수로 나눈 **어림값**이다
  → 자막을 넣은 뒤 subsync.py --fix 로 말 시작에 맞춘다.
  Feedback/glossary.json 의 표기 사전은 받아쓴 글에 바로 적용한다 (fixed = 고친 횟수).
  suspect 가 붙은 구간은 말이 아닌 소리를 잘못 받아썼을 수 있다 → 원본을 확인하고 쓴다.
"""
import hashlib
import json
import os
import shutil
import subprocess
import sys
import tarfile
import time
import urllib.request
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
STORE = ROOT / "_build" / "asr"
SR = 16000
BASE_URL = "https://github.com/k2-fsa/sherpa-onnx/releases/download/asr-models/"
MODELS = {
    # 이름: 받는 파일, 파일 이름 앞부분, 받는 크기(MB), 다 풀고 남기는 크기(MB), 화면에 보일 이름
    "std": {"pkg": "sherpa-onnx-whisper-small", "pre": "small", "down": 640, "disk": 380, "label": "Whisper small"},
    "best": {"pkg": "sherpa-onnx-whisper-large-v3", "pre": "large-v3", "down": 1070, "disk": 1780, "label": "Whisper large-v3"},
}
VAD_URL = BASE_URL + "silero_vad.onnx"
STILL = {".jpg", ".jpeg", ".png", ".heic", ".webp"}
# 말이 없는 구간에서 Whisper 가 지어내곤 하는 글 (방송 자막에서 배운 버릇)
GHOST = ("시청해주셔서 감사합니다", "시청해 주셔서 감사합니다", "구독과 좋아요", "구독 좋아요", "다음 영상에서 만나요", "MBC 뉴스", "KBS 뉴스",
         "한글자막 by", "자막 제공", "thanks for watching", "thank you for watching", "subscribe", "ご視聴ありがとうございました")


def say(msg):
    """진행 상황 한 줄 (결과 JSON 과 섞이지 않게 stderr 로)."""
    print(msg, file=sys.stderr, flush=True)


def fail(msg, **kw):
    print(json.dumps(dict({"ok": False, "error": msg}, **kw), ensure_ascii=False))
    sys.exit(1)


# ───────────────────────── 도구 준비 ─────────────────────────

def _venv_py():
    return ROOT / "_build" / "reels_venv" / ("Scripts/python.exe" if os.name == "nt" else "bin/python")


def need_engine():
    """받아쓰기 엔진(sherpa-onnx)과 numpy 를 CutCake 전용 파이썬에 준비한다. 없으면 한 번 설치한다 (15~20MB)."""
    vp = _venv_py()
    try:                                               # 전용 파이썬 안에서 돌고 있는가 (맥은 실행 파일이 같은 곳을 가리켜서 폴더로 견준다)
        in_venv = Path(sys.prefix).resolve() == (ROOT / "_build" / "reels_venv").resolve()
    except Exception:
        in_venv = False
    in_venv = in_venv or bool(os.environ.get("CUTCAKE_TR_REEXEC"))
    try:
        import numpy  # noqa: F401
        import sherpa_onnx  # noqa: F401
        return
    except Exception:
        pass
    if not in_venv:
        if vp.exists():
            r = subprocess.run([str(vp), str(Path(__file__).resolve()), *sys.argv[1:]], env=dict(os.environ, CUTCAKE_TR_REEXEC="1"))
            sys.exit(r.returncode)
        # 윈도우는 전용 파이썬 폴더(_build/reels_venv)가 따로 없다. 설치 프로그램이 넣어 준 파이썬에 그림 도구가 들어 있고, 그 파이썬이 곧 작업용이다.
        try:
            import cv2  # noqa: F401
            own = os.name == "nt"
        except Exception:
            own = False
        if not own:
            fail("CutCake 전용 파이썬이 없어 받아쓰기를 할 수 없습니다. CutCake 설치 프로그램을 다시 실행해 도구를 설치하십시오.", code="novenv")
    say("받아쓰기 도구를 처음 한 번 설치하고 있습니다.")
    import importlib
    import netget
    ok, why = netget.pip_install(sys.executable, ["sherpa-onnx", "numpy"], ["numpy", "sherpa_onnx"], name="transcribe_install", say=say)
    importlib.invalidate_caches()
    try:
        import numpy  # noqa: F401
        import sherpa_onnx  # noqa: F401
    except Exception as ex:
        ko, en = netget.explain(why or str(ex), "받아쓰기 도구를", "the transcription tool")
        fail(ko, error_en=en, code="engine", detail=((why or "") + " " + str(ex))[-400:])


# ───────────────────────── 모델 ─────────────────────────

def _files(name):
    m = MODELS[name]
    d = STORE / name
    return d / f"{m['pre']}-encoder.int8.onnx", d / f"{m['pre']}-decoder.int8.onnx", d / f"{m['pre']}-tokens.txt"


def have(name):
    return (STORE / name / "ok.json").exists() and all(f.exists() and f.stat().st_size > 1000 for f in _files(name))


def prefer():
    try:
        p = json.loads((STORE / "prefer.json").read_text("utf-8")).get("model")
        return p if p in MODELS else "std"
    except Exception:
        return "std"


def set_prefer(name):
    STORE.mkdir(parents=True, exist_ok=True)
    (STORE / "prefer.json").write_text(json.dumps({"model": name, "at": int(time.time())}), "utf-8")


def _open(url, start=0):
    try:
        import platform_util  # noqa: F401  (맥의 인증서 묶음, 윈도우의 PATH 를 바로잡는다)
    except Exception:
        pass
    req = urllib.request.Request(url, headers={"User-Agent": "CutCake"})
    if start:
        req.add_header("Range", f"bytes={start}-")
    return urllib.request.urlopen(req, timeout=60)


def _download(url, dest, what, mb):
    """끊겨도 이어서 받는다. 다른 작업이 같은 파일을 받고 있으면 끝날 때까지 기다린다."""
    part = dest.with_name(dest.name + ".part")
    waited = 0
    while part.exists() and time.time() - part.stat().st_mtime < 20 and not dest.exists():
        if waited == 0:
            say(f"다른 작업이 {what} 받고 있어 끝나기를 기다리고 있습니다.")
        time.sleep(5)
        waited += 5
        if waited > 3600:
            break
    if dest.exists():
        return
    last, tries = -1, 0
    while True:
        got = part.stat().st_size if part.exists() else 0
        try:
            with _open(url, got) as r:
                if got and r.status != 206:             # 이어 받기를 받아 주지 않으면 처음부터
                    got = 0
                total = got + int(r.headers.get("Content-Length") or 0)
                with open(part, "ab" if got else "wb") as f:
                    while True:
                        b = r.read(1 << 20)
                        if not b:
                            break
                        f.write(b)
                        got += len(b)
                        pct = int(got * 100 / total) if total else 0
                        if pct // 10 != last // 10:
                            last = pct
                            say(f"{what} 받고 있습니다 ({pct}%, 전체 약 {mb}MB).")
            if total and got < total:
                raise IOError("short read")
            break
        except Exception as ex:
            tries += 1
            kind = ""
            try:
                import netget
                kind = netget.classify(repr(ex))
                netget.log("transcribe_install", "모델 받기 끊김(%d):" % tries, url, repr(ex)[:300])
            except Exception:
                netget = None
            if tries > 6 or kind in ("ssl", "disk", "perm"):      # 다시 해도 같은 결과인 것은 바로 알린다
                if netget:
                    ko, en = netget.explain(repr(ex), what, "the speech recognition model")
                    fail(ko + " 다음에는 받던 곳부터 이어서 받습니다.", error_en=en + " Next time it resumes where it stopped.", code="download", detail=str(ex)[-300:])
                fail(f"{what} 받지 못했습니다. 인터넷 연결을 확인한 뒤 다시 시도하십시오. 받던 곳부터 이어서 받습니다.", code="download", detail=str(ex)[-300:])
            say("연결이 끊겨 이어서 받고 있습니다.")
            time.sleep(3 * tries)
    part.replace(dest)


def get_model(name):
    """모델을 준비한다 (없으면 받는다). 필요한 파일만 남기고 나머지는 지운다."""
    if have(name):
        return
    m = MODELS[name]
    STORE.mkdir(parents=True, exist_ok=True)
    need = (m["down"] + m["disk"]) * 1.1
    free = shutil.disk_usage(str(STORE)).free / 1e6
    if free < need:
        fail(f"디스크 여유 공간이 부족해 말소리 인식 모델을 받을 수 없습니다 (필요 약 {need / 1000:.1f}GB, 남은 공간 {free / 1000:.1f}GB). "
             "공간을 비운 뒤 다시 시도하십시오.", code="disk")
    what = "말소리 인식 모델을" if name == "std" else "더 정확한 말소리 인식 모델을"
    tar = STORE / (m["pkg"] + ".tar.bz2")
    _download(BASE_URL + m["pkg"] + ".tar.bz2", tar, what, m["down"])
    say("받은 모델을 풀고 있습니다. 1~3분 걸립니다.")
    d = STORE / name
    tmp = STORE / (name + ".tmp")
    shutil.rmtree(tmp, ignore_errors=True)
    tmp.mkdir(parents=True)
    want = {f.name for f in _files(name)}
    try:
        with tarfile.open(tar, "r:bz2") as t:
            for mem in t:
                base = os.path.basename(mem.name)
                if mem.isfile() and base in want:
                    with t.extractfile(mem) as src, open(tmp / base, "wb") as dst:
                        shutil.copyfileobj(src, dst, 1 << 22)
    except Exception as ex:
        shutil.rmtree(tmp, ignore_errors=True)
        tar.unlink(missing_ok=True)                    # 받은 파일이 깨졌다 → 다음에는 처음부터 다시 받는다
        fail("받은 모델 파일이 온전하지 않습니다. 다시 시도하면 처음부터 다시 받습니다.", code="broken", detail=str(ex)[-300:])
    if {p.name for p in tmp.iterdir()} != want:
        shutil.rmtree(tmp, ignore_errors=True)
        fail("받은 모델에 필요한 파일이 없습니다.", code="broken")
    shutil.rmtree(d, ignore_errors=True)
    tmp.replace(d)
    (d / "ok.json").write_text(json.dumps({"model": m["label"], "at": int(time.time())}), "utf-8")
    tar.unlink(missing_ok=True)
    say("모델을 준비했습니다.")


def get_vad():
    p = STORE / "silero_vad.onnx"
    if not (p.exists() and p.stat().st_size > 100000):
        STORE.mkdir(parents=True, exist_ok=True)
        _download(VAD_URL, p, "말소리 구간을 찾는 도구를", 1)
    return p


# ───────────────────────── 소리 읽기 ─────────────────────────

def _pcm(path, ss=None, dur=None):
    import numpy as np
    cmd = ["ffmpeg", "-v", "error"]
    if ss is not None:
        cmd += ["-ss", f"{float(ss):.3f}"]
    if dur is not None:
        cmd += ["-t", f"{float(dur):.3f}"]
    cmd += ["-i", str(path), "-vn", "-ac", "1", "-ar", str(SR), "-f", "s16le", "-"]
    r = subprocess.run(cmd, capture_output=True)
    return np.frombuffer(r.stdout[:len(r.stdout) // 2 * 2], dtype=np.int16).astype(np.float32) / 32768.0


def timeline_audio(e, base):
    """편집한 영상의 시간대로 원본 소리를 이어 붙인다. 속도를 바꾼 컷과 소리를 끈 컷은 비워 둔다."""
    import numpy as np
    src_dir = base / e.get("source_dir", "")
    total = int(round(float(e.get("duration") or max(float(s["end"]) for s in e["segments"])) * SR))
    out = np.zeros(total, dtype=np.float32)
    for s in e["segments"]:
        f = src_dir / s["file"]
        d = float(s["end"]) - float(s["start"])
        sp = float(s.get("speed", 1) or 1)
        if d <= 0 or f.suffix.lower() in STILL or not f.exists() or abs(sp - 1) > 0.01 or s.get("mute") or s.get("volume") == 0:
            continue
        a = _pcm(f, float(s.get("in", 0)), d)
        o = int(round(float(s["start"]) * SR))
        m = min(len(a), int(d * SR), total - o)
        if m > 0:
            out[o:o + m] = a[:m]
    return out


# ───────────────────────── 받아쓰기 ─────────────────────────

def _glossary(base):
    try:
        d = json.loads((base / "Feedback" / "glossary.json").read_text("utf-8"))
        return [(t["right"], [w for w in t.get("wrong") or [] if w and w != t["right"]]) for t in d.get("terms") or [] if t.get("right")]
    except Exception:
        return []


def _split_words(text, st, en):
    ws = text.split()
    n = sum(len(w) for w in ws) or 1
    out, t = [], st
    for w in ws:
        out.append({"t": round(t, 2), "w": w})
        t += (en - st) * len(w) / n
    return out


def speech_parts(audio):
    """말소리가 난 구간들 [(시작 표본, 소리)]. 한 구간은 길어도 14초."""
    import sherpa_onnx as so
    cfg = so.VadModelConfig()
    cfg.silero_vad.model = str(get_vad())
    cfg.silero_vad.threshold = 0.4
    cfg.silero_vad.min_silence_duration = 0.3
    cfg.silero_vad.min_speech_duration = 0.2
    cfg.silero_vad.max_speech_duration = 14
    cfg.sample_rate = SR
    vad = so.VoiceActivityDetector(cfg, buffer_size_in_seconds=60)
    win = cfg.silero_vad.window_size
    parts = []

    def drain():
        while not vad.empty():
            seg = vad.front
            parts.append((int(seg.start), list(seg.samples)))
            vad.pop()
    for i in range(0, len(audio) - win + 1, win):
        vad.accept_waveform(audio[i:i + win])
        drain()
    vad.flush()
    drain()
    return parts


def transcribe(audio, name, lang, base):
    import numpy as np
    import sherpa_onnx as so
    enc, dec, tok = _files(name)
    threads = max(1, min(4, os.cpu_count() or 2))
    parts = speech_parts(audio)
    if not parts:
        return {"lang": lang or "", "segments": [], "fixed": 0}

    def make(lg):
        return so.OfflineRecognizer.from_whisper(encoder=str(enc), decoder=str(dec), tokens=str(tok), language=lg, task="transcribe", num_threads=threads)

    def decode(rec, samples):
        s = rec.create_stream()
        s.accept_waveform(SR, np.asarray(samples, dtype=np.float32))
        rec.decode_stream(s)
        return s.result

    if not lang:                                       # 가장 긴 구간 셋으로 어느 나라 말인지 먼저 정한다 (짧은 구간마다 따로 정하면 흔들린다)
        rec0 = make("")
        votes = {}
        for _, smp in sorted(parts, key=lambda p: -len(p[1]))[:3]:
            lg = (getattr(decode(rec0, smp), "lang", "") or "").strip("<|>")
            if lg:
                votes[lg] = votes.get(lg, 0) + len(smp)
        lang = max(votes, key=votes.get) if votes else ""
        del rec0
    rec = make(lang)
    gl = _glossary(base)
    segs, fixed, done = [], 0, 0
    total = sum(len(s) for _, s in parts)
    step = -1
    for st, smp in parts:
        text = (decode(rec, smp).text or "").strip()
        done += len(smp)
        pct = int(done * 100 / total)
        if pct // 20 != step:
            step = pct // 20
            say(f"말소리를 받아쓰고 있습니다 ({pct}%).")
        if not text:
            continue
        for right, wrongs in gl:
            for w in wrongs:
                if w in text:
                    fixed += text.count(w)
                    text = text.replace(w, right)
        a, b = st / SR, (st + len(smp)) / SR
        seg = {"start": round(a, 2), "end": round(b, 2), "text": text, "words": _split_words(text, a, b)}
        low = text.lower()
        if any(g.lower() in low for g in GHOST) and b - a < 4:
            seg["suspect"] = True
        segs.append(seg)
    return {"lang": lang, "segments": segs, "fixed": fixed}


def _key(*parts):
    return hashlib.sha1(json.dumps(parts, ensure_ascii=False, sort_keys=True).encode("utf-8")).hexdigest()[:20]


def status():
    return {"ok": True, "using": prefer() if have(prefer()) else "std",
            "models": {k: {"name": v["label"], "ready": have(k), "download_mb": v["down"], "disk_mb": v["disk"]} for k, v in MODELS.items()}}


def main(argv):
    if "--status" in argv:
        print(json.dumps(status(), ensure_ascii=False, indent=1))
        return 0
    opt = {"lang": "", "model": "", "ss": None, "t": None, "edl": None}
    pos, i = [], 0
    while i < len(argv):
        a = argv[i]
        if a in ("--lang", "--model", "--ss", "--t", "--edl") and i + 1 < len(argv):
            opt[a[2:]] = argv[i + 1]
            i += 2
            continue
        if not a.startswith("--"):
            pos.append(a)
        i += 1
    fresh = "--fresh" in argv
    if not opt["edl"] and not pos:
        print(__doc__)
        return 1
    name = opt["model"] or prefer()
    if name not in MODELS:
        fail("--model 은 std 또는 best 입니다.")
    need_engine()
    t0 = time.time()
    base = ROOT
    if opt["edl"]:
        ep = Path(opt["edl"])
        ep = ep if ep.is_absolute() else (ROOT / ep if (ROOT / ep).exists() else ep.resolve())
        if not ep.exists():
            fail(f"편집 파일이 없습니다: {opt['edl']}")
        e = json.loads(ep.read_text("utf-8"))
        key = _key("edl", [(s.get("file"), s.get("in"), s.get("start"), s.get("end"), s.get("speed"), s.get("mute"), s.get("volume")) for s in e["segments"]],
                   e.get("source_dir"), name, opt["lang"], _glossary(base))
    else:
        src = Path(pos[0])
        src = src if src.is_absolute() else (ROOT / src if (ROOT / src).exists() else src.resolve())
        if not src.exists():
            fail(f"파일이 없습니다: {pos[0]}")
        stt = src.stat()
        key = _key("file", str(src), stt.st_size, int(stt.st_mtime), opt["ss"], opt["t"], name, opt["lang"], _glossary(base))
    cache = STORE / "cache" / (key + ".json")
    if cache.exists() and not fresh:
        try:
            out = json.loads(cache.read_text("utf-8"))
            out["cached"] = True
            print(json.dumps(out, ensure_ascii=False))
            return 0
        except Exception:
            pass
    get_model(name)
    if opt["model"] == "best":
        set_prefer("best")                              # 한 번 더 정확한 모델을 쓰면 그 뒤로도 그 모델을 쓴다
    if opt["edl"]:
        audio = timeline_audio(e, base)
    else:
        audio = _pcm(src, opt["ss"], opt["t"])
        if opt["ss"]:
            pass
    if len(audio) < SR // 2:
        out = {"ok": True, "model": name, "model_name": MODELS[name]["label"], "lang": opt["lang"], "duration": round(len(audio) / SR, 2),
               "segments": [], "text": "", "note": "소리가 없거나 너무 짧습니다."}
        print(json.dumps(out, ensure_ascii=False))
        return 0
    res = transcribe(audio, name, opt["lang"], base)
    off = float(opt["ss"] or 0) if not opt["edl"] else 0.0
    if off:
        for s in res["segments"]:
            s["start"] = round(s["start"] + off, 2)
            s["end"] = round(s["end"] + off, 2)
            for w in s["words"]:
                w["t"] = round(w["t"] + off, 2)
    out = {"ok": True, "model": name, "model_name": MODELS[name]["label"], "lang": res["lang"], "duration": round(len(audio) / SR, 2),
           "time": "timeline" if opt["edl"] else "source", "segments": res["segments"], "text": " ".join(s["text"] for s in res["segments"]),
           "fixed": res["fixed"], "took": round(time.time() - t0, 1)}
    if not res["segments"]:
        out["note"] = "말소리를 찾지 못했습니다."
    if name == "std":
        out["hint"] = "사용자가 자막이 틀렸다고 하면 --model best 로 다시 받아씁니다."
    try:
        cache.parent.mkdir(parents=True, exist_ok=True)
        cache.write_text(json.dumps(out, ensure_ascii=False), "utf-8")
    except Exception:
        pass
    print(json.dumps(out, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
