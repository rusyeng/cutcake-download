#!/usr/bin/env python3
"""맥 묶음(zip)을 이름과 실행 권한을 그대로 둔 채 풀고 다시 묶는다.

  maczip.py unpack in.zip dir      zip 을 dir 에 푼다 (이름은 zip 에 적힌 그대로, 실행 권한 복원)
  maczip.py pack dir out.zip       dir 안의 것을 zip 으로 묶는다 (이름은 디스크에 있는 그대로, 권한 보존)
  maczip.py compare a.zip b.zip    두 zip 을 비교한다: 서명으로 생긴 파일 말고는 내용이 같아야 한다
"""
import os, stat, sys, zipfile, hashlib

def unpack(src, dst):
    with zipfile.ZipFile(src) as z:
        for i in z.infolist():
            name = i.filename
            if name.startswith("/") or ".." in name.split("/"): raise SystemExit("bad name: " + name)
            if name.startswith("__MACOSX/"): continue
            out = os.path.join(dst, name)
            mode = (i.external_attr >> 16) & 0o7777
            if stat.S_ISLNK(i.external_attr >> 16):
                os.makedirs(os.path.dirname(out), exist_ok=True); os.symlink(z.read(i).decode(), out); continue
            if name.endswith("/"):
                os.makedirs(out, exist_ok=True); continue
            os.makedirs(os.path.dirname(out), exist_ok=True)
            with open(out, "wb") as f: f.write(z.read(i))
            os.chmod(out, mode or 0o644)

def pack(src, dst):
    items = []
    for root, dirs, files in os.walk(src):
        dirs.sort(); files.sort()
        for d in dirs: items.append(os.path.join(root, d))
        for f in files:
            if f == ".DS_Store": continue
            items.append(os.path.join(root, f))
    items.sort(key=lambda p: os.path.relpath(p, src))
    with zipfile.ZipFile(dst, "w", zipfile.ZIP_DEFLATED, compresslevel=9) as z:
        for p in items:
            rel = os.path.relpath(p, src).replace(os.sep, "/")
            st = os.lstat(p)
            if stat.S_ISLNK(st.st_mode):
                zi = zipfile.ZipInfo(rel); zi.create_system = 3; zi.external_attr = (stat.S_IFLNK | 0o755) << 16
                z.writestr(zi, os.readlink(p)); continue
            if stat.S_ISDIR(st.st_mode):
                zi = zipfile.ZipInfo(rel + "/"); zi.create_system = 3; zi.external_attr = ((stat.S_IFDIR | 0o755) << 16) | 0x10
                z.writestr(zi, b""); continue
            zi = zipfile.ZipInfo.from_file(p, rel); zi.create_system = 3; zi.compress_type = zipfile.ZIP_DEFLATED
            zi.external_attr = (stat.S_IFREG | (0o755 if st.st_mode & 0o111 else 0o644)) << 16
            with open(p, "rb") as f: z.writestr(zi, f.read(), compresslevel=9)

def listing(path):
    out = {}
    with zipfile.ZipFile(path) as z:
        for i in z.infolist():
            if i.filename.endswith("/") or i.filename.startswith("__MACOSX/"): continue
            out[i.filename] = (hashlib.sha256(z.read(i)).hexdigest(), bool((i.external_attr >> 16) & 0o111))
    return out

def compare(a, b):
    A, B = listing(a), listing(b)
    app = "CutCake/Install CutCake.app/Contents/"
    made = lambda n: n.startswith(app + "_CodeSignature/") or n == app + "CodeResources" or n.endswith("/Review/bin/CutCakeWindow")
    moved = {app + "MacOS/askpass": app + "Resources/askpass"}
    bad = []
    for n, v in A.items():
        m = moved.get(n, n) if n not in B else n
        if m not in B: bad.append("빠짐: " + n)
        elif B[m] != v and not made(n): bad.append("바뀜: " + n)
    for n in B:
        if n not in A and not made(n) and n not in moved.values(): bad.append("새로 생김: " + n)
    print("파일 %d개 → %d개, 서명과 전용 창으로 생긴 파일 %d개" % (len(A), len(B), sum(1 for n in B if made(n))))
    if bad:
        print("\n".join(bad[:40])); raise SystemExit(1)
    print("서명과 전용 창으로 생긴 파일 말고는 내용과 실행 권한이 같습니다.")

if __name__ == "__main__":
    cmd, x, y = sys.argv[1:4]
    {"unpack": unpack, "pack": pack, "compare": compare}[cmd](x, y)
