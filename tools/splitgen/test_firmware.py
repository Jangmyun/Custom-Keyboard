"""생성한 ZMK·QMK 펌웨어를 실제로 빌드해 보는 시험 (WSL).

준비 (한 번, WSL 에서, sudo 없음): fw/zmk_setup.sh → ~/zmk-build (약 3 GB), fw/qmk_setup.sh → ~/qmk-build.
보드마다 splitgen 으로 생성(배선 없음) → zmk-config 또는 qmk/ 를 tar 로 WSL ~/<zmk|qmk>-build/src/<이름> 에 넘김
→ fw/zmk_build.sh 또는 fw/qmk_build.sh. 빌드 환경이 있는 쪽만 돈다.
대상: examples/*.toml, examples/build/presets/*.toml, examples/build/edge/*.toml, testdata/work/*/*.toml
(앞의 시험들이 만든 toml. 생성이 거부된 보드는 건너뜀).

실행: "C:/Program Files/KiCad/10.0/bin/python.exe" test_firmware.py [--only zmk|qmk] [이름 일부 ...]
WSL 배포판은 ZMK_WSL_DISTRO (기본: WSL 기본 배포판). 결과: testdata/firmware_report.md
"""
import io
import os
import shutil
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
    only = None
    if want[:1] == ["--only"]:
        only, want = want[1], want[2:]
    have = {k: not wsl(f"test -f {t}")[0] for k, t in (("zmk", "~/zmk-build/ws/zmk/app/CMakeLists.txt"),
                                                     ("qmk", "~/qmk-build/qmk_firmware/Makefile"))}
    kinds = [k for k in ("zmk", "qmk") if have[k] and only in (None, k)]
    if not kinds:
        sys.exit("WSL 에 빌드 환경이 없음 — fw/zmk_setup.sh · fw/qmk_setup.sh 를 WSL 에서 먼저 실행")
    script = {k: (HERE / "fw" / f"{k}_build.sh").read_bytes().replace(b"\r\n", b"\n") for k in kinds}
    rows, t0 = [], time.time()
    for toml in sources():
        rel = toml.relative_to(HERE).as_posix()
        name = safe(toml.parent.name + "_" + toml.stem if "testdata" in rel else toml.stem)
        if want and not any(w in rel for w in want):
            continue
        gen = OUT / name
        shutil.rmtree(gen, ignore_errors=True)      # 지난 실행의 출력이 남아 생성 실패를 가리지 않게
        r = subprocess.run([PY, str(HERE / "splitgen.py"), str(toml), "-o", str(gen)], capture_output=True)
        zc, qc = gen / "zmk-config", gen / "qmk"
        kind = "zmk" if (zc / "build.yaml").exists() else "qmk" if qc.is_dir() else None
        if kind not in kinds:
            print(f"{name:40s} 건너뜀 ({kind.upper() + ' 제외' if kind else '생성 실패'})", flush=True)
            continue
        buf = io.BytesIO()
        with tarfile.open(fileobj=buf, mode="w") as tf:
            if kind == "zmk":
                tf.add(zc / "config", "config")
                tf.add(zc / "build.yaml", "build.yaml")
            else:
                for kb in qc.iterdir():
                    tf.add(kb, kb.name)
        wsl(f"rm -rf ~/{kind}-build/src/{name} && mkdir -p ~/{kind}-build/src/{name} && tar xf - -C ~/{kind}-build/src/{name}",
            buf.getvalue())
        _, out = wsl(f"bash -s -- {name}", script[kind])
        res = [l.split() for l in out.splitlines() if l.startswith(("OK ", "FAIL "))]
        if not res:
            res = [["FAIL", name, "-", "-", out.strip()[-200:]]]
        for st, _, board, target, info in res:
            if st == "FAIL":
                _, log = wsl(f"grep -m3 -E 'error:|Error' {info} 2>/dev/null | cut -c1-200")
                info = log.strip().replace("\n", " / ") or info
            rows.append((rel, kind.upper(), st, board, target, info))
            print(f"{name:40s} {kind.upper()} {st:4s} {board:16s} {target:28s} {info if st == 'FAIL' else info + ' B'}",
                  flush=True)
    ok = sum(r[2] == "OK" for r in rows)
    lines = ["# 펌웨어 빌드 시험", "", f"`test_firmware.py` — 빌드 {len(rows)}, OK {ok}, FAIL {len(rows) - ok}, "
             f"{time.time() - t0:.0f} s", "", "| 설정 | 종류 | 결과 | 보드·MCU | 대상 | 펌웨어 바이트 / 오류 |",
             "|---|---|---|---|---|---|"]
    lines += ["| " + " | ".join(r) + " |" for r in rows]
    (HERE / "testdata" / "firmware_report.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(f"\n빌드 {len(rows)}, OK {ok}, FAIL {len(rows) - ok} ({time.time() - t0:.0f} s)")


if __name__ == "__main__":
    main()
