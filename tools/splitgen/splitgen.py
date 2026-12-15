"""splitgen — 스플릿 키보드 설정(TOML) 하나로 KiCad 회로도와 부품 배치 PCB를 만든다 (배선은 하지 않음).

실행: "C:/Program Files/KiCad/10.0/bin/python.exe" splitgen.py examples/duo34.toml [-o 출력폴더] [--route] [--no-check]
--route: 2층 A* 자동 배선 + 양면 GND 면 (router.py). 검사에서 배선할 연결이 0 이어야 PASS.
--keep-routes: 이전 PCB 에서 사용자가 그린 트랙·비아(그룹 autoroute 밖)를 새 PCB 로 옮기고 나머지만 배선.
출력: <name>.kicad_pcb / .kicad_sch / .kicad_pro, <name>.pretty/, <name>.kicad_sym, 라이브러리 표, 3d/, pinmap.json,
      무선 MCU 면 zmk-config/ (ZMK shield)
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
import holes  # noqa: E402
import kicad_pcb  # noqa: E402
import kicad_sch  # noqa: E402
import model  # noqa: E402
import zmk  # noqa: E402
import qmk  # noqa: E402


def pinmap(m, size, poly):
    pm = {"board_mm": [round(size[0], 2), round(size[1], 2)], "outline": poly,
          "holes": m["board"].get("holes", []), "wiring": m["mode"],
          "mcu": [m["mcu_at"][0], m["mcu_at"][1], m["mcu_at"][2]], "signals": m["signals"], "keys": []}
    if m.get("holes_auto"):       # 자동 배치한 구멍: 좌표 + 여유(mm) + 플레이트에도 뚫리는지
        pm["holes_auto"] = m["holes_auto"]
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


def export(out, name, gerber, render):
    """kicad-cli 로 거버 zip (duo34 build.sh 와 같은 층) 과 렌더."""
    import subprocess
    import zipfile
    pcb = str(out / f"{name}.kicad_pcb")
    if gerber:
        g = out / f"gerber_{name}"
        shutil.rmtree(g, ignore_errors=True)
        g.mkdir()
        subprocess.run([checks.KCLI, "pcb", "export", "gerbers", "--layers",
                        "F.Cu,B.Cu,F.Silkscreen,B.Silkscreen,F.Mask,B.Mask,Edge.Cuts", "-o", str(g) + "/", pcb],
                       capture_output=True, check=True)
        subprocess.run([checks.KCLI, "pcb", "export", "drill", "--format", "excellon", "--excellon-separate-th",
                        "-o", str(g) + "/", pcb], capture_output=True, check=True)
        z = out / f"{name}_gerber.zip"
        with zipfile.ZipFile(z, "w", zipfile.ZIP_DEFLATED) as zf:
            for f in sorted(g.iterdir()):
                zf.write(f, f.name)
        print(f"거버: {z.name} ({len(list(g.iterdir()))} 파일)")
    if render:
        for side in ("top", "bottom"):
            subprocess.run([checks.KCLI, "pcb", "render", "--side", side, "-w", "1400", "-h", "1200", "--background",
                            "opaque", "-o", str(out / f"render_{side}.png"), pcb], capture_output=True, check=True)
        print("렌더: render_top.png, render_bottom.png")


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("config")
    ap.add_argument("-o", "--out")
    ap.add_argument("--no-check", action="store_true")
    ap.add_argument("--route", action="store_true", help="자동 배선")
    ap.add_argument("--keep-routes", action="store_true",
                    help="다시 생성할 때 이전 PCB 의 사용자 트랙·비아(그룹 autoroute 밖)를 옮겨 넣고 나머지만 자동 배선")
    ap.add_argument("--gerber", action="store_true", help="JLCPCB 용 거버+드릴 zip")
    ap.add_argument("--render", action="store_true", help="위·아래 렌더 PNG")
    ap.add_argument("--plate", action="store_true", help="스위치 플레이트 (kicad_pcb + DXF, --gerber 면 판 거버도)")
    ap.add_argument("--bom", action="store_true", help="JLCPCB 조립용 BOM·CPL CSV (SMD 부품)")
    a = ap.parse_args()
    cfg_path = Path(a.config).resolve()
    cfg = tomllib.loads(cfg_path.read_text(encoding="utf-8"))
    cfg, auto_holes = holes.resolve(cfg)       # board.holes = "auto" → 좌표
    m = model.build(cfg)
    if auto_holes:
        hs = m["holes_auto"] = auto_holes["holes"]
        print(f"구멍 자동 배치: {len(hs)}/{auto_holes['wanted']} — " + ", ".join(
            f"({h['at'][0]:.2f}, {h['at'][1]:.2f}){'' if h['plate'] else ' 판X'}" for h in hs))
        if len(hs) < auto_holes["wanted"]:
            print(f"경고: 구멍 자리가 {len(hs)}곳뿐 (원한 수 {auto_holes['wanted']}) — 키 간격·부품 자리를 확인하세요")
    out = Path(a.out).resolve() if a.out else cfg_path.parent / "build" / m["name"]
    out.mkdir(parents=True, exist_ok=True)

    kicad_sch.symbol_blocks(m)
    sym_pins = {q["ref"]: {n: v[3] for n, v in q["pins"].items()} for q in m["parts"]}
    pcb_file = out / f"{m['name']}.kicad_pcb"
    keep = []
    if a.keep_routes and pcb_file.exists():
        import router
        keep = router.user_items(pcb_file)
    fpids, size, poly = kicad_pcb.write(m, out, sym_pins)
    if keep:
        router.put_user_items(pcb_file, keep, log=lambda *x: print(*x, flush=True))
    labels, ncs = kicad_sch.write(m, out, fpids)
    (out / "pinmap.json").write_text(json.dumps(pinmap(m, size, poly), indent=1, ensure_ascii=False), encoding="utf-8")
    (out / f"{m['name']}.kicad_dru").write_text(
        '(version 1)\n# 키보드 전류(수 mA)에는 GND 면 열 방출 스포크 1개로 충분 (좁은 곳 패드)\n'
        '(rule "thermal spokes"\n  (constraint min_resolved_spokes 1))\n'
        + ('# 역실장 LED: 패드가 LED 창 가장자리에서 0.13 mm (Lotus58 등 실제 보드와 같은 풋프린트)\n'
           '(rule "led cutout"\n  (condition "A.memberOfFootprint(\'LED*\')")\n  (constraint edge_clearance (min 0.1mm)))\n'
           if any(q["kind"] == "led" for q in m["parts"]) else ""), encoding="utf-8")
    shutil.copytree(HERE / "resources" / "3d", out / "3d", dirs_exist_ok=True,
                    ignore=shutil.ignore_patterns("*.py"))

    shields = zmk.write(m, out)
    if shields:
        print(f"ZMK 설정: zmk-config/ (shield {', '.join(shields)}, 빌드는 GitHub Actions)")
    qk = qmk.write(m, out)
    if qk:
        print(f"QMK 설정: qmk/{qk}/ (keyboard.json, keymaps/default)")
    n_sw = sum(q["kind"] == "switch" for q in m["parts"])
    n_j = sum(q["kind"] == "jumper" for q in m["parts"])
    print(f"{m['name']}: 키 {n_sw}, 부품 {len(m['parts'])}, 점퍼 {n_j}, 보드 {size[0]:.1f} x {size[1]:.1f} mm, "
          f"회로도 라벨 {labels} / no_connect {ncs}, 실크 정리 {m.get('silk_removed', 0)} → {out}")
    if a.route:
        import router
        r = router.route(out / f"{m['name']}.kicad_pcb", log=lambda *x: print("  배선 진행:", *x, flush=True))
        print(f"배선: 넷 {len(r['routed'])}, 실패 {len(r['failed'])} {r['failed'] or ''}, 트랙 {r['tracks']}, "
              f"비아 {r['vias']}, 남은 연결 {r.get('unconnected', '?')}, {r['seconds']:.0f} s")
    mx = m["board"].get("max_size")
    errors = []
    if mx and (size[0] > mx[0] or size[1] > mx[1]):
        errors.append(f"보드 {size[0]:.1f} x {size[1]:.1f} mm > 최대 {mx[0]} x {mx[1]} mm")
    if not a.no_check:
        errors += checks.electrical(m, out / f"{m['name']}.kicad_pcb")
        e2, summary = checks.kicad_cli(out, m["name"], routed=a.route)
        errors += e2
        print(summary)
    for side in ("left", "right") if m["reversible"] else ("left",):
        print(f"{side}: " + ", ".join(f"{n}={f[side]}" for n, f in m["signals"].items()))
    export(out, m["name"], a.gerber, a.render)
    if a.bom:
        import bom
        ng, nr = bom.write(out / f"{m['name']}.kicad_pcb", out, m["name"])
        print(f"조립: {m['name']}_bom.csv ({ng} 종류), {m['name']}_cpl.csv ({nr} 개) — LCSC 번호는 직접 채우기")
    if a.plate:
        import subprocess
        import plate
        path, size, nc, nh = plate.write(m, out)
        subprocess.run([checks.KCLI, "pcb", "export", "dxf", "--layers", "Edge.Cuts", "--output-units", "mm", "--mode-single", "-o",
                        str(out / f"{m['name']}_plate.dxf"), str(path)], capture_output=True)
        print(f"플레이트: {path.name} ({size[0]:.1f} x {size[1]:.1f} mm, 컷아웃 {nc}, 스탭 {m.get('plate_stabs', 0)}, 구멍 {nh}),{m['name']}_plate.dxf")
        if a.gerber:
            export(out, f"{m['name']}_plate", True, False)
    print("PASS" if not errors else "FAIL\n  " + "\n  ".join(errors))
    sys.exit(1 if errors else 0)


if __name__ == "__main__":
    main()
