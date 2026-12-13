"""생성 결과 검사. 저장된 .kicad_pcb 를 다시 읽어 좌/우(리버서블) 전기 연결을 확인하고 kicad-cli ERC/DRC 를 돌린다.

- 왼손: MCU F 면, J*F 점퍼 납땜. 오른손: 뒤집어 MCU B 면, J*B 점퍼 납땜 (MCU 두 열 기능이 바뀜).
- 신호 넷마다 MCU 핀 기능이 정확히 하나이고 모델(pinmap)과 같은지, GND/B+/RST 에 다른 기능이 섞이지 않았는지.
- DRC 는 배선 전이므로 unconnected_items(라우팅할 연결)는 개수만 알리고, 나머지 위반·회로도 패리티는 0 이어야 통과.
"""
import json
import re
import subprocess

import pcbnew

from mcu import is_gpio as preset_gpio

KCLI = r"C:/Program Files/KiCad/10.0/bin/kicad-cli.exe"


def electrical(m, pcb_path):
    p = m["mcu"]
    board = pcbnew.LoadBoard(str(pcb_path))
    fps = {f.GetReference(): f for f in board.GetFootprints()}
    fn = {num: {"F": fF, "B": fB} for num, _, _, fF, fB in m["fpads"]}
    is_gpio = lambda f: preset_gpio(p, f)
    allowed = {p[r] for r in m["roles"]}

    def pad_net(ref, num):
        return [q.GetNetname() for q in fps[ref].Pads() if q.GetNumber() == num]

    errors = []
    for side, s in (("left", "F"), ("right", "B"))[:2 if m["reversible"] else 1]:
        parent = {}

        def find(a):
            parent.setdefault(a, a)
            while parent[a] != a:
                parent[a] = parent[parent[a]]
                a = parent[a]
            return a

        for ref in fps:
            if re.match(r"J\w+[FB]$", ref) and ref.endswith(s):
                parent[find(pad_net(ref, "1")[0])] = find(pad_net(ref, "2")[0])
        groups = {}
        for q in fps["U1"].Pads():
            nn = q.GetNetname()
            f = fn[q.GetNumber()][s]
            if nn and not nn.startswith("unconnected-") and f:
                groups.setdefault(find(nn), []).append(f)
        funcs = lambda name: groups.get(find(name), [])

        for net, f in m["signals"].items():
            if funcs(net) != [f[side]]:
                errors.append(f"{side} {net}: MCU {funcs(net)}, 예상 {f[side]}")
        if "GND" in {q.GetNetname() for q in fps["U1"].Pads()} and set(funcs("GND")) != {p["gnd"]}:
            errors.append(f"{side} GND: {funcs('GND')}")
        if "bat" in m["roles"] and set(funcs("B+")) != {p["bat"]}:
            errors.append(f"{side} B+: {funcs('B+')}")
        if "SW_RST" in fps and (set(funcs("RST")) != {p["rst"]} or find(pad_net("SW_RST", "1")[0]) != find("RST")):
            errors.append(f"{side} RST: {funcs('RST')}")
        if "J1" in fps:           # 잭 종류와 상관없이 VCC·DATA·GND 핀이 하나씩 있어야
            jn = {find(q.GetNetname()) for q in fps["J1"].Pads() if q.GetNetname()}
            if set(funcs("VCC")) != {p["vcc"]} or not {find("VCC"), find("DATA"), find("GND")} <= jn:
                errors.append(f"{side} TRRS: VCC {funcs('VCC')}, 잭 넷 {sorted(jn)}")
        for g, fl in groups.items():
            if g.startswith("J_") and len(fl) == 1:     # 납땜 안 한 점퍼 쪽: 핀 하나뿐인 떠 있는 넷
                continue
            bad = [f for f in fl if not is_gpio(f) and f not in allowed]
            if bad:
                errors.append(f"{side} 쓰면 안 되는 핀 연결: {g} {bad}")
            if len(set(fl)) > 1:
                errors.append(f"{side} 단락: {g} {fl}")
        used = [f[side] for f in m["signals"].values()]
        if len(set(used)) != len(used):
            errors.append(f"{side} GPIO 중복: {used}")

    if "DATA" in m["signals"] and len(set(m["signals"]["DATA"].values())) != 1:
        errors.append(f"TRRS DATA 가 양손 다른 GPIO: {m['signals']['DATA']}")

    # 스위치·다이오드 넷
    for k, key in enumerate(m["keys"]):
        ref = f"SW{k + 1}"
        want = ({"1": "GND", "2": f"K{k}"} if m["mode"] == "direct" else {"1": f"COL{key['col']}", "2": f"/K{k}"})
        if key.get("swap"):
            want = {"1": want["2"], "2": want["1"]}
        for num, nn in want.items():
            if set(pad_net(ref, num)) != {nn}:
                errors.append(f"{ref} 패드 {num}: {pad_net(ref, num)} ≠ {nn}")
        if m["mode"] == "matrix":
            d = f"D{k + 1}"
            if pad_net(d, "1") != [f"ROW{key['row']}"] or pad_net(d, "2") != [f"/K{k}"]:
                errors.append(f"{d}: {pad_net(d, '1')} {pad_net(d, '2')}")
    return errors


def kicad_cli(out_dir, name, routed=False):
    """ERC·DRC(회로도 패리티 포함). 반환: (오류 목록, 요약 문자열)."""
    errs = []
    erc = out_dir / "erc.json"
    subprocess.run([KCLI, "sch", "erc", "--format", "json", "--severity-error", "--severity-warning",
                    "-o", str(erc), str(out_dir / f"{name}.kicad_sch")], capture_output=True, check=True)
    e = json.loads(erc.read_text(encoding="utf-8"))
    ev = [v for sh in e["sheets"] for v in sh["violations"]]
    errs += [f"ERC {v['type']}: {v['description']}" for v in ev]
    drc = out_dir / "drc.json"
    subprocess.run([KCLI, "pcb", "drc", "--format", "json", "--schematic-parity", "--severity-error",
                    "--severity-warning", "-o", str(drc), str(out_dir / f"{name}.kicad_pcb")],
                   capture_output=True, check=True)
    d = json.loads(drc.read_text(encoding="utf-8"))
    for v in d["violations"]:
        where = ", ".join(i["description"] for i in v.get("items", []))
        errs.append(f"DRC {v['type']}: {v['description']} [{where}]")
    for v in d.get("schematic_parity", []):
        where = ", ".join(i["description"] for i in v.get("items", []))
        errs.append(f"패리티 {v['type']}: {v['description']} [{where}]")
    if routed and d.get("unconnected_items"):
        errs.append(f"배선 안 된 연결 {len(d['unconnected_items'])}개")
    summary = (f"ERC {len(ev)}, DRC {len(d['violations'])}, 패리티 {len(d.get('schematic_parity', []))}, "
               f"배선할 연결 {len(d.get('unconnected_items', []))}")
    return errs, summary
