#!/usr/bin/env python3
"""완성 영상이 실제 브라우저의 간편 화면에서 재생되는지 본다 (그림이 나오고 시간이 가는지).
  python playback.py <서버 포트> <영상 이름> [브라우저 실행 파일]
브라우저는 따로 만든 빈 프로필로, 창 없이 켠다. RESULT 줄을 찍고 실패면 1 로 끝난다."""
import base64, json, os, shutil, socket, struct, subprocess, sys, tempfile, time, urllib.request
from pathlib import Path

PORT, VIDEO = sys.argv[1], sys.argv[2]
CAND = [sys.argv[3]] if len(sys.argv) > 3 and sys.argv[3] else [
    r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe", r"C:\Program Files\Microsoft\Edge\Application\msedge.exe",
    "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome"]
EXE = next((c for c in CAND if Path(c).is_file()), None)
if not EXE:
    print("RESULT playback: FAIL no browser"); sys.exit(1)
prof = tempfile.mkdtemp()
br = subprocess.Popen([EXE, "--headless=new", "--remote-debugging-port=0", "--user-data-dir=" + prof, "--no-first-run", "--mute-audio", "--use-mock-keychain", "--password-store=basic", "--disable-extensions",
                       "--autoplay-policy=no-user-gesture-required", "about:blank"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


class WS:
    def __init__(self, url):
        host, path = url[5:].split("/", 1); h, p = host.split(":")
        self.s = socket.create_connection((h, int(p)), 30); self.n = 0; self.b = b""
        self.s.sendall(f"GET /{path} HTTP/1.1\r\nHost: {host}\r\nUpgrade: websocket\r\nConnection: Upgrade\r\nSec-WebSocket-Key: {base64.b64encode(os.urandom(16)).decode()}\r\nSec-WebSocket-Version: 13\r\n\r\n".encode())
        while b"\r\n\r\n" not in self.b:
            self.b += self.s.recv(4096)
        self.b = self.b.split(b"\r\n\r\n", 1)[1]

    def need(self, n):
        while len(self.b) < n:
            d = self.s.recv(65536)
            if not d:
                raise OSError("closed")
            self.b += d
        r, self.b = self.b[:n], self.b[n:]
        return r

    def call(self, method, **params):
        self.n += 1; d = json.dumps({"id": self.n, "method": method, "params": params}).encode(); m = os.urandom(4)
        head = bytes([0x81, 0x80 | len(d)]) if len(d) < 126 else bytes([0x81, 0xFE]) + struct.pack(">H", len(d))
        self.s.sendall(head + m + bytes(c ^ m[i % 4] for i, c in enumerate(d)))
        while True:
            a, ln = self.need(2); ln &= 127
            ln = struct.unpack(">H", self.need(2))[0] if ln == 126 else struct.unpack(">Q", self.need(8))[0] if ln == 127 else ln
            p = self.need(ln)
            if a & 15 == 1:
                j = json.loads(p)
                if j.get("id") == self.n:
                    return j.get("result", j)

    def js(self, code):
        r = self.call("Runtime.evaluate", expression=code, awaitPromise=True, returnByValue=True, userGesture=True)
        if "exceptionDetails" in r or "result" not in r:
            self.err = json.dumps(r.get("exceptionDetails") or r)[:300]
        return r.get("result", {}).get("value")


ok, st = False, {}
try:
    f = Path(prof) / "DevToolsActivePort"
    for _ in range(120):
        if f.is_file() and f.read_text().strip():
            break
        time.sleep(0.5)
    dp = f.read_text().split()[0]
    tab = next(t for t in json.load(urllib.request.urlopen(f"http://127.0.0.1:{dp}/json", timeout=20)) if t["type"] == "page")
    w = WS(tab["webSocketDebuggerUrl"])
    w.call("Page.navigate", url=f"http://127.0.0.1:{PORT}/easy"); time.sleep(2)
    w.js(f"localStorage.setItem('start.mode','easy');localStorage.setItem('easy.video',JSON.stringify({json.dumps(VIDEO)}))")
    hevc = w.js("document.createElement('video').canPlayType('video/mp4; codecs=\"hvc1.1.6.L123.B0\"')")
    w.js(f"(async()=>{{cur={json.dumps(VIDEO)};store.set('easy.video',cur);await done();}})()")
    t0 = time.time()
    while time.time() - t0 < int(os.environ.get('PLAY_WAIT', '45')):                 # 사본으로 바뀌는 시간까지 기다렸다가 재생 버튼을 누른다
        st = w.js("(()=>{const v=document.getElementById('vid');return{w:v.videoWidth,t:v.currentTime,light:/proxy=1/.test(v.src),err:v.error&&v.error.code,paused:v.paused,msg:document.getElementById('vname').textContent}})()") or {}
        if st.get("w") and st.get("paused") and not st.get("t"):
            w.js("document.querySelector('#pbar .pb-play').click()")
        if st.get("w") and (st.get("t") or 0) > 1:
            px = w.js("(()=>{const v=document.getElementById('vid'),c=document.createElement('canvas');c.width=64;c.height=36;const x=c.getContext('2d');x.drawImage(v,0,0,64,36);const d=x.getImageData(0,0,64,36).data;let s=0;for(let i=0;i<d.length;i+=4)s+=d[i]+d[i+1]+d[i+2];return s/(64*36*3)})()")
            st["brightness"] = round(px or 0, 1); ok = (px or 0) > 5
            break
        time.sleep(1)
    if not ok:
        st["at"] = w.js("location.href"); st["js_error"] = getattr(w, "err", "")
    if ok and len(sys.argv) > 4:                # 옛 버전을 보던 채로 창을 다시 열면 가장 새 버전이 나와야 한다
        w.js(f"localStorage.setItem('easy.video',{json.dumps(VIDEO)})"); w.call("Page.navigate", url=f"http://127.0.0.1:{PORT}/easy"); time.sleep(4)
        st["reopened"] = w.js("cur"); ok = st["reopened"] == sys.argv[4]
    st["hevc"] = hevc; st["sec"] = round(time.time() - t0, 1)
except Exception as e:
    st["error"] = repr(e)
finally:
    br.terminate()
    try:
        br.wait(10)
    except Exception:
        br.kill()
    time.sleep(1); shutil.rmtree(prof, ignore_errors=True)
print(f"RESULT playback {VIDEO}: {'OK' if ok else 'FAIL'} {json.dumps(st, ensure_ascii=False)}", flush=True)
sys.exit(0 if ok else 1)
