"""자동 배선 시험: 예제 보드를 만들고 복사본(*_routed.kicad_pcb)을 router.route 로 배선한 뒤 kicad-cli DRC.

실행: "C:/Program Files/KiCad/10.0/bin/python.exe" test_router.py [예제 이름 ...]   (기본 duo34 split36_matrix)
"""
import collections
import json
import shutil
import subprocess
import sys
import tomllib
from pathlib import Path

HERE = Path(__file__).parent
sys.path.insert(0, str(HERE))
KPY = r"C:/Program Files/KiCad/10.0/bin/python.exe"
KCLI = r"C:/Program Files/KiCad/10.0/bin/kicad-cli.exe"

import router  # noqa: E402


def main():
    names = sys.argv[1:] or ["duo34", "split36_matrix"]
    rows = []
    for ex in names:
        cfg = HERE / "examples" / f"{ex}.toml"
        name = tomllib.loads(cfg.read_text(encoding="utf-8"))["name"]
        out = HERE / "examples" / "build" / name
        gen = subprocess.run([KPY, str(HERE / "splitgen.py"), str(cfg), "--no-check"], capture_output=True, text=True)
        if gen.returncode != 0 and not (out / f"{name}.kicad_pcb").exists():
            print(f"{ex}: splitgen 실패\n{gen.stdout[-800:]}{gen.stderr[-800:]}")
            continue
        src, dst = out / f"{name}.kicad_pcb", out / f"{name}_routed.kicad_pcb"
        shutil.copy(src, dst)
        for ext in ("kicad_pro", "kicad_dru", "route.json"):    # 설계 규칙·배선 힌트도 같은 이름으로 (열 방출 스포크 규칙, 층 선호)
            if (out / f"{name}.{ext}").exists():
                shutil.copy(out / f"{name}.{ext}", out / f"{name}_routed.{ext}")
        res = router.route(dst, log=lambda s: print(f"  [{name}] {s}", flush=True))
        rpt = out / "drc_routed.json"
        subprocess.run([KCLI, "pcb", "drc", "--format", "json", "--severity-error", "--severity-warning",
                        "-o", str(rpt), str(dst)], capture_output=True)
        d = json.loads(rpt.read_text(encoding="utf-8"))
        kinds = collections.Counter(v["type"] for v in d["violations"])
        rows.append((name, len(res["routed"]), len(res["failed"]), res["seconds"], res["tracks"], res["vias"],
                     sum(kinds.values()), dict(kinds), len(d.get("unconnected_items", []))))
        for v in d["violations"][:10]:
            print(f"  [{name}] DRC {v['type']}: " + ", ".join(i["description"] for i in v.get("items", [])))
        for v in d.get("unconnected_items", [])[:10]:
            print(f"  [{name}] 미연결: " + ", ".join(i["description"] for i in v.get("items", [])))
    print(f"\n{'보드':10s} {'배선':>4s} {'실패':>4s} {'시간s':>6s} {'트랙':>5s} {'비아':>4s} {'DRC':>4s} {'미연결':>5s}")
    for name, ok, fail, sec, tr, vi, nd, kinds, unc in rows:
        print(f"{name:10s} {ok:4d} {fail:4d} {sec:6.1f} {tr:5d} {vi:4d} {nd:4d} {unc:5d}  {kinds or ''}")
    sys.exit(0 if rows and all(r[2] == 0 and r[6] == 0 and r[8] == 0 for r in rows) else 1)


if __name__ == "__main__":
    main()
