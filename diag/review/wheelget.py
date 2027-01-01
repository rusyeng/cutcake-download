"""pip 없이 PyPI 에서 패키지 파일(휠)을 직접 받아 이 파이썬에 설치한다 — pip 가 막힌 컴퓨터를 위한 두 번째 길.

사용법: <설치할 파이썬> wheelget.py 패키지 [패키지 ...]      (예: sherpa-onnx numpy)
- 이 파이썬·이 컴퓨터에 맞는 파일을 골라 받는다 (pip 가 쓰는 것과 같은 판별 도구를 쓴다)
- 받은 파일은 PyPI 가 알려 준 확인값(SHA-256)과 맞춰 본 뒤에 푼다
- 그 패키지가 필요로 하는 다른 패키지도 같이 받는다. 이미 맞는 버전이 있으면 건너뛴다
- 파이썬의 기본 보안 연결을 쓴다 (윈도우는 윈도우 인증서 저장소)
"""
import hashlib
import io
import json
import sys
import sysconfig
import time
import urllib.request
import zipfile
from pathlib import Path

try:
    from pip._vendor.packaging.requirements import Requirement
    from pip._vendor.packaging.specifiers import SpecifierSet
    from pip._vendor.packaging.tags import sys_tags
    from pip._vendor.packaging.utils import canonicalize_name, parse_wheel_filename
    from pip._vendor.packaging.version import InvalidVersion, Version
except Exception:                                            # pip 가 아예 없는 파이썬
    from packaging.requirements import Requirement
    from packaging.specifiers import SpecifierSet
    from packaging.tags import sys_tags
    from packaging.utils import canonicalize_name, parse_wheel_filename
    from packaging.version import InvalidVersion, Version

try:
    from importlib import metadata as md
except Exception:
    md = None

TAGS = {t: i for i, t in enumerate(sys_tags())}
PYVER = Version("%d.%d.%d" % sys.version_info[:3])
SITE = Path(sysconfig.get_paths()["platlib"])
try:
    import platform_util  # noqa: F401  (맥의 인증서 묶음을 바로잡는다)
except Exception:
    pass


def fetch(url, limit=600 << 20, tries=4):
    last = None
    for i in range(tries):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": "CutCake-wheelget"})
            with urllib.request.urlopen(req, timeout=60) as r:
                data = r.read(limit + 1)
            if len(data) > limit:
                raise ValueError("too big")
            return data
        except Exception as ex:
            last = ex
            if "certificate" in repr(ex).lower() or "HTTP Error 404" in repr(ex):
                break
            time.sleep(2 * (i + 1))
    raise last


def have(req):
    """이미 맞는 버전이 설치돼 있는가"""
    try:
        v = md.version(req.name)
        return req.specifier.contains(v, prereleases=True)
    except Exception:
        return False


def pick(req):
    """이 파이썬에 맞는 가장 새 파일 (주소, 확인값, 파일 이름, 버전)"""
    d = json.loads(fetch("https://pypi.org/pypi/%s/json" % canonicalize_name(req.name), limit=60 << 20).decode("utf-8"))
    vers = []
    for v in d.get("releases") or {}:
        try:
            pv = Version(v)
        except InvalidVersion:
            continue
        if pv.is_prerelease or not req.specifier.contains(pv, prereleases=False):
            continue
        vers.append(pv)
    for pv in sorted(vers, reverse=True):
        best = None
        files = d["releases"].get(str(pv)) or next((d["releases"][k] for k in d["releases"] if _same(k, pv)), [])
        for f in files:
            fn = f.get("filename", "")
            if not fn.endswith(".whl") or f.get("yanked"):
                continue
            rp = f.get("requires_python")
            try:
                if rp and not SpecifierSet(rp).contains(PYVER, prereleases=True):
                    continue
                tags = parse_wheel_filename(fn)[3]
            except Exception:
                continue
            rank = min((TAGS[t] for t in tags if t in TAGS), default=None)
            if rank is not None and (best is None or rank < best[0]):
                best = (rank, f["url"], (f.get("digests") or {}).get("sha256", ""), fn)
        if best:
            return best[1], best[2], best[3], str(pv)
    raise RuntimeError("이 컴퓨터에 맞는 파일이 없습니다: %s (python %s)" % (req, PYVER))


def _same(k, pv):
    try:
        return Version(k) == pv
    except InvalidVersion:
        return False


def unpack(data, fn):
    """휠을 site-packages 에 푼다. 돌려주는 값: 그 패키지가 필요로 하는 것들(Requires-Dist 줄)"""
    needs = []
    with zipfile.ZipFile(io.BytesIO(data)) as z:
        for i in z.infolist():
            name = i.filename.replace("\\", "/")
            if name.endswith("/") or name.startswith("/") or ".." in name.split("/"):
                continue
            parts = name.split("/")
            if parts[0].endswith(".data"):                    # <이름>.data/purelib|platlib/... 는 site-packages 로, 나머지(scripts·headers)는 넣지 않는다
                if len(parts) < 3 or parts[1] not in ("purelib", "platlib"):
                    continue
                parts = parts[2:]
            out = SITE.joinpath(*parts)
            out.parent.mkdir(parents=True, exist_ok=True)
            out.write_bytes(z.read(i))
            if name.endswith(".dist-info/METADATA"):
                for ln in z.read(i).decode("utf-8", errors="replace").splitlines():
                    if not ln.strip():
                        break                                 # 머리말 끝 (그 아래는 설명 글)
                    if ln.startswith("Requires-Dist:"):
                        needs.append(ln.split(":", 1)[1].strip())
    return needs


def install(spec, done, depth=0):
    req = Requirement(spec)
    key = canonicalize_name(req.name)
    if req.marker is not None and not req.marker.evaluate({"extra": ""}):
        return
    if key in done:
        return
    done.add(key)
    if have(req):
        print("%s이미 있음: %s %s" % ("  " * depth, req.name, md.version(req.name)), flush=True)
        return
    url, sha, fn, ver = pick(req)
    data = fetch(url)
    if sha and hashlib.sha256(data).hexdigest() != sha:
        raise RuntimeError("받은 파일이 확인값과 다릅니다: " + fn)
    needs = unpack(data, fn)
    print("%s받음: %s (%.1fMB)" % ("  " * depth, fn, len(data) / 1e6), flush=True)
    if depth < 6:
        for n in needs:
            install(n, done, depth + 1)


def main(argv):
    if not argv:
        print("사용법: wheelget.py 패키지 [패키지 ...]")
        return 2
    print("python %s · %s" % (PYVER, SITE), flush=True)
    done = set()
    for a in argv:
        install(a, done)
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main(sys.argv[1:]))
    except Exception as e:
        print("안 됨: %s: %s" % (type(e).__name__, e), file=sys.stderr)
        sys.exit(1)
