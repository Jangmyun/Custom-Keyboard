"""생성한 ZMK 설정을 실제로 빌드해 보는 시험 (WSL 안의 west + Zephyr SDK).

준비 (한 번): WSL 에서 fw/zmk_setup.sh 실행 → ~/zmk-build (약 3 GB, sudo 없음).
보드마다 splitgen 으로 생성(배선 없음) → zmk-config 를 tar 로 WSL ~/zmk-build/src/<이름> 에 넘김 → fw/zmk_build.sh.
대상: examples/*.toml, examples/build/presets/*.toml, examples/build/edge/*.toml, testdata/work/*/*.toml
(앞의 시험들이 만든 toml. 생성이 거부되거나 zmk-config 가 없는 보드(QMK 전용)는 건너뜀).

실행: "C:/Program Files/KiCad/10.0/bin/python.exe" test_firmware.py [이름 일부 ...]
WSL 배포판은 ZMK_WSL_DISTRO (기본: WSL 기본 배포판). 결과: testdata/firmware_report.md
"""
import io
import os
import subprocess
import sys
import tarfile
import time
from pathlib import Path

HERE = Path(__file__).parent
PY = r"C:/Program Files/KiCad/10.0/bin/python.exe"
OUT = HERE / "examples" / "build" / "fw"
DISTRO = os.environ.get("ZMK_WSL_DISTRO")


def wsl(cmd, data=None):
    args = ["wsl"] + (["-d", DISTRO] if DISTRO else []) + ["--", "bash", "-c", cmd]
    r = subprocess.run(args, input=data, capture_output=True)
    return r.returncode, r.stdout.decode("utf-8", "replace").replace("\0", "")


def sources():
    out = []
    for pat in ("examples/*.toml", "examples/build/presets/*.toml", "examples/build/edge/*.toml", "testdata/work/*/*.toml"):
        out += sorted(HERE.glob(pat))
    return out


def safe(name):
    return "".join(c if c.isascii() and (c.isalnum() or c in "-_") else "_" for c in name)


def main():
    want = sys.argv[1:]
    rc, _ = wsl("test -f ~/zmk-build/ws/zmk/app/CMakeLists.txt")
    if rc:
        sys.exit("WSL 에 ~/zmk-build 가 없음 — fw/zmk_setup.sh 를 WSL 에서 먼저 실행")
    script = (HERE / "fw" / "zmk_build.sh").read_bytes().replace(b"\r\n", b"\n")
    rows, t0 = [], time.time()
    for toml in sources():
        rel = toml.relative_to(HERE).as_posix()
        name = safe(toml.parent.name + "_" + toml.stem if "testdata" in rel else toml.stem)
        if want and not any(w in rel for w in want):
            continue
        gen = OUT / name
        r = subprocess.run([PY, str(HERE / "splitgen.py"), str(toml), "-o", str(gen)], capture_output=True)
        zc = gen / "zmk-config"
        if not (zc / "build.yaml").exists():
            print(f"{name:40s} 건너뜀 ({'생성 실패' if r.returncode and not gen.exists() else 'ZMK 아님'})", flush=True)
            continue
        buf = io.BytesIO()
        with tarfile.open(fileobj=buf, mode="w") as tf:
            tf.add(zc / "config", "config")
            tf.add(zc / "build.yaml", "build.yaml")
        wsl(f"rm -rf ~/zmk-build/src/{name} && mkdir -p ~/zmk-build/src/{name} && tar xf - -C ~/zmk-build/src/{name}",
            buf.getvalue())
        _, out = wsl(f"bash -s -- {name}", script)
        res = [l.split() for l in out.splitlines() if l.startswith(("OK ", "FAIL "))]
        if not res:
            res = [["FAIL", name, "-", "-", out.strip()[-200:]]]
        for st, _, board, target, info in res:
            if st == "FAIL":
                _, log = wsl(f"grep -m3 -E 'error|Error' {info} 2>/dev/null | cut -c1-200")
                info = log.strip().replace("\n", " / ") or info
            rows.append((rel, st, board, target, info))
            print(f"{name:40s} {st:4s} {board:16s} {target:28s} {info if st == 'FAIL' else info + ' B'}", flush=True)
    ok = sum(r[1] == "OK" for r in rows)
    lines = ["# ZMK 빌드 시험", "", f"`test_firmware.py` — 빌드 {len(rows)}, OK {ok}, FAIL {len(rows) - ok}, "
             f"{time.time() - t0:.0f} s", "", "| 설정 | 결과 | 보드 | 대상 | uf2 바이트 / 오류 |", "|---|---|---|---|---|"]
    lines += [f"| {a} | {b} | {c} | {d} | {e} |" for a, b, c, d, e in rows]
    (HERE / "testdata" / "firmware_report.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(f"\n빌드 {len(rows)}, OK {ok}, FAIL {len(rows) - ok} ({time.time() - t0:.0f} s)")


if __name__ == "__main__":
    main()
