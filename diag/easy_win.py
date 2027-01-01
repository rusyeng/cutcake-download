"""윈도우 새 설치에서 간편 모드 첫 시작을 실제 브라우저로 눌러 본다. 사용법: python easy_win.py <ROOT> <영상 파일>"""
import asyncio
import json
import sys
import urllib.request
from pathlib import Path
from playwright.async_api import async_playwright

B = "http://127.0.0.1:8765"
ROOT = Path(sys.argv[1])
CLIP = sys.argv[2]


def R(*a):
    print("RESULT", *a, flush=True)


def api(path):
    with urllib.request.urlopen(B + path, timeout=20) as r:
        return json.loads(r.read().decode("utf-8"))


async def one(b, w, h, tag, logged):
    ctx = await b.new_context(viewport={"width": w, "height": h}, locale="ko-KR")
    pg = await ctx.new_page()
    errs, bad = [], []
    pg.on("pageerror", lambda e: errs.append(str(e)[:200]))
    pg.on("response", lambda r: bad.append("%s %s" % (r.status, r.url[-50:])) if r.status >= 400 else None)

    async def fake(route):
        r = await route.fetch()
        d = await r.json()
        for x in d.get("engines", {}).get("list", []):
            if x["id"] == "claude":
                x["loggedIn"] = True
                x["installed"] = True
        d.setdefault("claude", {}).update(loggedIn=True, installed=True)
        await route.fulfill(response=r, json=d)
    if logged:
        await pg.route("**/api/setup/status", fake)
    await pg.goto(B + "/")
    await pg.wait_for_timeout(3000)
    ids = "['sNeed','sNew','sWork','sDone'].filter(i=>document.getElementById(i) && !document.getElementById(i).hidden)"
    vis = await pg.evaluate(ids)
    R(tag, "first screen:", pg.url.replace(B, ""), vis)
    if "sNeed" in vis:
        R(tag, "  text:", (await pg.evaluate("document.getElementById('sNeed').innerText")).replace("\n", " / ")[:160])
        link = await pg.evaluate("(() => { const a = document.querySelector('#sNeed a, #sNeed button'); return a ? (a.getAttribute('href') || a.textContent) : '' })()")
        R(tag, "  button goes to:", link)
    if "sNew" in vis:
        for n in (1, 2):                                   # 같은 1분 안에 두 번 만들어도 되는지
            await pg.set_input_files("#pick", CLIP)
            await pg.wait_for_timeout(600)
            await pg.click("#kinds button[data-k]")
            await pg.wait_for_timeout(300)
            dis = await pg.evaluate("document.getElementById('make').disabled")
            await pg.click("#make")
            msg = ""
            for i in range(40):
                await pg.wait_for_timeout(700)
                vis = await pg.evaluate(ids)
                msg = await pg.evaluate("document.getElementById('newMsg').textContent")
                if "sNew" not in vis:
                    break
            R(tag, "make #%d: button disabled before=%s → screen %s msg=%s" % (n, dis, vis, msg[:90]))
            if n == 1:
                await pg.goto(B + "/easy?new=1")
                await pg.wait_for_timeout(2500)
                vis2 = await pg.evaluate(ids)
                if "sNew" not in vis2:                     # 작업 화면으로 바로 돌아가면 새로 만들기 버튼을 찾는다
                    nb = await pg.evaluate("(() => { const b = [...document.querySelectorAll('button')].find(x => /새 영상|하나 더|다른 영상/.test(x.textContent) && !x.closest('[hidden]')); if (b) { b.click(); return b.textContent.trim() } return '' })()")
                    await pg.wait_for_timeout(800)
                    vis2 = await pg.evaluate(ids)
                    R(tag, "  second round: pressed '%s' → %s" % (nb, vis2))
                    if "sNew" not in vis2:
                        break
    R(tag, "page errors:", errs[:4], "| bad responses:", bad[:6])
    await ctx.close()


async def main():
    async with async_playwright() as p:
        b = await p.chromium.launch()
        await one(b, 1280, 800, "no AI connected", False)
        await one(b, 1280, 800, "AI connected (pretend)", True)
        await b.close()
    try:
        jobs = api("/api/jobs").get("jobs") or []
        R("jobs:", [(j.get("kind"), j.get("state"), (j.get("target") or j.get("video") or "")[:40], (j.get("error") or "")[:80]) for j in jobs][:4])
    except Exception as ex:
        R("jobs failed:", repr(ex)[:160])
    raw = next((d for d in ROOT.iterdir() if d.is_dir() and d.name.lower().startswith("raw")), None)
    if raw:
        R("footage folders:", [(d.name, [f.name for f in d.iterdir()][:3]) for d in raw.iterdir() if d.is_dir()][:5])

asyncio.run(main())
