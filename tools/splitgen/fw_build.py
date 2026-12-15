"""생성 폴더의 펌웨어 설정(zmk-config/ 또는 qmk/)을 WSL 에서 빌드해 펌웨어 파일(.uf2 / .hex / .bin)을 꺼내 온다.

GitHub Actions 없이 이 PC 에서. 준비 (한 번, WSL 에서, sudo 없음): fw/zmk_setup.sh → ~/zmk-build, fw/qmk_setup.sh → ~/qmk-build.
흐름: 설정을 tar 로 WSL ~/<zmk|qmk>-build/src/<이름> 에 넘김 → fw/<종류>_build.sh (KEEP=1: 펌웨어 파일을 남김)
→ ~/<종류>-build/out/<이름>/ 의 펌웨어를 tar 로 꺼내 <출력>/ 에 풀고 WSL 쪽 파일은 지운다 (디스크 아끼기).

실행: "C:/Program Files/KiCad/10.0/bin/python.exe" fw_build.py <생성 폴더> [-o 출력 폴더 (기본 <생성 폴더>/firmware_bin)]
WSL 배포판은 ZMK_WSL_DISTRO (기본: WSL 기본 배포판). test_firmware.py 도 여기 함수를 쓴다.
"""
import io
import os
import subprocess
import sys
import tarfile
from pathlib import Path

HERE = Path(__file__).parent
DISTRO = os.environ.get("ZMK_WSL_DISTRO")
READY = {"zmk": "~/zmk-build/ws/zmk/app/CMakeLists.txt", "qmk": "~/qmk-build/qmk_firmware/Makefile"}
FW_EXT = (".uf2", ".hex", ".bin")


def wsl(cmd, data=None):
    args = ["wsl"] + (["-d", DISTRO] if DISTRO else []) + ["--", "bash", "-c", cmd]
    r = subprocess.run(args, input=data, capture_output=True)
    return r.returncode, r.stdout.decode("utf-8", "replace").replace("\0", "")


def have(kind):
    """WSL 에 그 종류 빌드 환경이 있는지."""
    return not wsl(f"test -f {READY[kind]}")[0]


def safe(name):
    return "".join(c if c.isascii() and (c.isalnum() or c in "-_") else "_" for c in name)


def kind_of(gen):
    """생성 폴더 → "zmk" | "qmk" | None."""
    gen = Path(gen)
    return "zmk" if (gen / "zmk-config" / "build.yaml").exists() else "qmk" if (gen / "qmk").is_dir() else None


def build(gen, name, keep=False, log=print):
    """빌드 한 번. 반환: 줄 목록 [(OK|FAIL, 보드·MCU, 대상, 바이트 또는 오류)] — 빌드 환경이 없으면 None.
    keep: 펌웨어 파일을 WSL ~/<종류>-build/out/<이름>/ 에 남긴다 (fetch 로 꺼냄)."""
    gen = Path(gen)
    kind = kind_of(gen)
    if kind is None or not have(kind):
        return None
    buf = io.BytesIO()
    with tarfile.open(fileobj=buf, mode="w") as tf:
        if kind == "zmk":
            tf.add(gen / "zmk-config" / "config", "config")
            tf.add(gen / "zmk-config" / "build.yaml", "build.yaml")
        else:
            for kb in (gen / "qmk").iterdir():
                tf.add(kb, kb.name)
    wsl(f"rm -rf ~/{kind}-build/src/{name} && mkdir -p ~/{kind}-build/src/{name} && tar xf - -C ~/{kind}-build/src/{name}",
        buf.getvalue())
    script = (HERE / "fw" / f"{kind}_build.sh").read_bytes().replace(b"\r\n", b"\n")
    args = ["wsl"] + (["-d", DISTRO] if DISTRO else []) + ["--", "env"] + (["KEEP=1"] if keep else []) + ["bash", "-s", "--", name]
    p = subprocess.Popen(args, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
    p.stdin.write(script)
    p.stdin.close()
    rows, tail = [], []
    for raw in p.stdout:                 # 대상 하나 끝날 때마다 한 줄 (ZMK 는 대상마다 1분 안팎)
        line = raw.decode("utf-8", "replace").replace("\0", "").strip()
        if not line.startswith(("OK ", "FAIL ")):
            tail = (tail + [line])[-5:]
            continue
        st, _, board, target, info = line.split(maxsplit=4)
        if st == "FAIL":
            _, err = wsl(f"grep -m3 -E 'error:|Error' {info} 2>/dev/null | cut -c1-200")
            info = err.strip().replace("\n", " / ") or info
        rows.append((st, board, target, info))
        log(f"{st:4s} {board} {target} {info + ' B' if st == 'OK' else info}")
    p.wait()
    if not rows:
        rows.append(("FAIL", "-", "-", " / ".join(tail)[-300:] or f"빌드 스크립트 종료 코드 {p.returncode}"))
    return rows


def fetch(kind, name, out):
    """WSL ~/<종류>-build/out/<이름>/ 의 펌웨어 파일 → out/ (WSL 쪽은 지움). 반환: 받은 파일 경로 목록."""
    out = Path(out)
    _, lst = wsl(f"cd ~/{kind}-build/out/{name} 2>/dev/null && ls *.uf2 *.hex *.bin 2>/dev/null")
    files = [f for f in lst.split() if f.endswith(FW_EXT)]
    if not files:
        return []
    args = ["wsl"] + (["-d", DISTRO] if DISTRO else []) + ["--", "bash", "-c",
                                                           f"cd ~/{kind}-build/out/{name} && tar cf - {' '.join(files)}"]
    data = subprocess.run(args, capture_output=True).stdout
    out.mkdir(parents=True, exist_ok=True)
    for f in out.glob("*"):              # 지난 빌드 결과는 지운다 (대상 이름이 바뀌었을 수 있음)
        if f.is_file() and f.suffix in FW_EXT:
            f.unlink()
    got = []
    with tarfile.open(fileobj=io.BytesIO(data)) as tf:
        for m in tf.getmembers():
            if m.isfile() and "/" not in m.name and m.name.endswith(FW_EXT):
                (out / m.name).write_bytes(tf.extractfile(m).read())
                got.append(out / m.name)
    wsl(f"rm -rf ~/{kind}-build/out/{name} ~/{kind}-build/src/{name}")
    return got


def main():
    import argparse
    ap = argparse.ArgumentParser(description="생성한 ZMK·QMK 설정을 WSL 에서 빌드해 펌웨어 파일을 꺼내 온다")
    ap.add_argument("gen", help="splitgen 출력 폴더 (zmk-config/ 또는 qmk/ 가 든 곳)")
    ap.add_argument("-o", "--out", help="펌웨어 파일을 둘 폴더 (기본 <생성 폴더>/firmware_bin)")
    a = ap.parse_args()
    gen = Path(a.gen)
    kind = kind_of(gen)
    if kind is None:
        sys.exit(f"{gen}: zmk-config/build.yaml 도 qmk/ 도 없음 — 먼저 splitgen 으로 생성")
    if not have(kind):
        sys.exit(f"WSL 에 {kind.upper()} 빌드 환경이 없음 — WSL 에서 fw/{kind}_setup.sh 를 먼저 실행 (약 3 GB, sudo 없음)")
    name = safe(gen.resolve().parent.name if gen.name == "gen" else gen.resolve().name)
    print(f"{kind.upper()} 빌드 시작 ({name}) — {'대상마다 1분 안팎' if kind == 'zmk' else '키보드마다 수십 초'}", flush=True)
    rows = build(gen, name, keep=True, log=lambda s: print(s, flush=True))
    got = fetch(kind, name, a.out or gen / "firmware_bin")
    ok = sum(r[0] == "OK" for r in rows)
    print(f"빌드 {len(rows)}, OK {ok}, FAIL {len(rows) - ok} · 펌웨어 파일 {len(got)}: {', '.join(f.name for f in got)}")
    sys.exit(0 if rows and ok == len(rows) and got else 1)


if __name__ == "__main__":
    main()
