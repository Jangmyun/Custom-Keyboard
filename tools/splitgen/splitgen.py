"""splitgen — 스플릿 키보드 설정(TOML) 하나로 KiCad 회로도와 부품 배치 PCB를 만든다 (배선은 하지 않음).

실행: "C:/Program Files/KiCad/10.0/bin/python.exe" splitgen.py examples/duo34.toml [-o 출력폴더] [--no-check]
출력: <name>.kicad_pcb / .kicad_sch / .kicad_pro, <name>.pretty/, <name>.kicad_sym, 라이브러리 표, 3d/, pinmap.json
기본 출력 폴더: 설정 파일 옆 build/<name>/
"""
import argparse
import json
import shutil
import sys
import tomllib
from pathlib import Path

HERE = Path(__file__).parent
sys.path.insert(0, str(HERE))

import checks  # noqa: E402
import kicad_pcb  # noqa: E402
import kicad_sch  # noqa: E402
import model  # noqa: E402


def pinmap(m, size, poly):
    pm = {"board_mm": [round(size[0], 2), round(size[1], 2)], "outline": poly,
          "holes": m["board"].get("holes", []), "wiring": m["mode"],
          "mcu": [m["mcu_at"][0], m["mcu_at"][1], m["mcu_at"][2]], "signals": m["signals"], "keys": []}
    for kind, key in (("reset", "rst"), ("battery", "jst"), ("power", "pwr")):
        if kind in m["parts_cfg"]:
            pm[key] = m["parts_cfg"][kind]["at"]
    for k, key in enumerate(m["keys"]):
        e = {"key": k, "pos": [round(key["x"], 3), round(key["y"], 3)], "rot": key["rot"]}
        if m["mode"] == "direct":
            e.update(m["signals"][f"K{k}"])
        else:
            e.update(row=key["row"], col=key["col"])
        pm["keys"].append(e)
    return pm


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("config")
    ap.add_argument("-o", "--out")
    ap.add_argument("--no-check", action="store_true")
    a = ap.parse_args()
    cfg_path = Path(a.config).resolve()
    cfg = tomllib.loads(cfg_path.read_text(encoding="utf-8"))
    m = model.build(cfg)
    out = Path(a.out).resolve() if a.out else cfg_path.parent / "build" / m["name"]
    out.mkdir(parents=True, exist_ok=True)

    kicad_sch.symbol_blocks(m)
    sym_pins = {q["ref"]: {n: v[3] for n, v in q["pins"].items()} for q in m["parts"]}
    fpids, size, poly = kicad_pcb.write(m, out, sym_pins)
    labels, ncs = kicad_sch.write(m, out, fpids)
    (out / "pinmap.json").write_text(json.dumps(pinmap(m, size, poly), indent=1, ensure_ascii=False), encoding="utf-8")
    shutil.copytree(HERE / "resources" / "3d", out / "3d", dirs_exist_ok=True,
                    ignore=shutil.ignore_patterns("*.py"))

    n_sw = sum(q["kind"] == "switch" for q in m["parts"])
    n_j = sum(q["kind"] == "jumper" for q in m["parts"])
    print(f"{m['name']}: 키 {n_sw}, 부품 {len(m['parts'])}, 점퍼 {n_j}, 보드 {size[0]:.1f} x {size[1]:.1f} mm, "
          f"회로도 라벨 {labels} / no_connect {ncs} → {out}")
    mx = m["board"].get("max_size")
    errors = []
    if mx and (size[0] > mx[0] or size[1] > mx[1]):
        errors.append(f"보드 {size[0]:.1f} x {size[1]:.1f} mm > 최대 {mx[0]} x {mx[1]} mm")
    if not a.no_check:
        errors += checks.electrical(m, out / f"{m['name']}.kicad_pcb")
        e2, summary = checks.kicad_cli(out, m["name"])
        errors += e2
        print(summary)
    for side in ("left", "right") if m["reversible"] else ("left",):
        print(f"{side}: " + ", ".join(f"{n}={f[side]}" for n, f in m["signals"].items()))
    print("PASS" if not errors else "FAIL\n  " + "\n  ".join(errors))
    sys.exit(1 if errors else 0)


if __name__ == "__main__":
    main()
