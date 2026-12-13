"""모델 → <name>.kicad_sch (+ MCU 심볼 라이브러리). pcbnew 불필요.

- 심볼 핀마다 전역 라벨(넷 이름)을 붙여 연결한다. 연결 없는 핀은 no_connect.
- 심볼 UUID = uuid5(네임스페이스, 참조번호) — PCB 풋프린트 경로도 같은 값이라 회로도↔PCB가 연결된다.
- 리버서블 MCU 핀 이름은 "왼손 기능/오른손 기능".
"""
import math
import re
import uuid
from pathlib import Path

SYMLIB = Path(r"C:/Program Files/KiCad/10.0/share/kicad/symbols")
SCH_NS = uuid.UUID("6c0a3a52-4f0e-4d8e-9a57-6d756f333400")
EFF = "(effects (font (size 1.27 1.27)))"
G = 2.54


def sym_uuid(ref):
    return str(uuid.uuid5(SCH_NS, ref))


def uid(*k):
    return str(uuid.uuid5(SCH_NS, "/".join(map(str, k))))


def snap(v):
    return round(v / G) * G


def lib_block(lib, name):
    """라이브러리 파일에서 최상위 (symbol "name" ...) 블록 텍스트."""
    text = (SYMLIB / f"{lib}.kicad_sym").read_text(encoding="utf-8")
    i = text.index(f'\n\t(symbol "{name}"')
    depth, j = 0, i + 1
    while True:
        c = text[j]
        if c == "(":
            depth += 1
        elif c == ")":
            depth -= 1
            if depth == 0:
                return text[i + 1:j + 1]
        elif c == '"':                       # 문자열 안 괄호 무시
            j = text.index('"', j + 1)
        j += 1


def pins_of(block):
    """{번호: (x, y, 각도, 이름)}"""
    return {m.group(5): (float(m.group(1)), float(m.group(2)), int(float(m.group(3))), m.group(4))
            for m in re.finditer(r'\(pin \w+ \w+\s*\(at ([-\d.]+) ([-\d.]+) ([-\d.]+)\).*?\(name "([^"]*)".*?\(number "([^"]+)"',
                                 block, re.S)}


def mcu_symbol(m, desc):
    p = m["mcu"]
    names = next(q["pin_names"] for q in m["parts"] if q["kind"] == "mcu")
    left = sorted((q for q in m["fpads"] if q[1] < 0), key=lambda q: (q[2], q[1]))
    right = sorted((q for q in m["fpads"] if q[1] >= 0), key=lambda q: (q[2], -q[1]))
    n = max(len(left), len(right))
    h = (n - 1) / 2 * G
    pins = []
    for side, x, a in ((left, -27.94, 0), (right, 27.94, 180)):
        for i, q in enumerate(side):
            pins.append((q[0], names[q[0]], x, round(h - G * i, 2), a))
    body = "\n".join(f'\t\t\t(pin passive line (at {x} {y} {a}) (length 5.08) (name "{nm}" {EFF}) (number "{num}" {EFF}))'
                     for num, nm, x, y, a in pins)
    s, lib = p["symbol"], m["name"]
    return f'''(symbol "{s}"
		(pin_names (offset 1.016))
		(exclude_from_sim no)
		(in_bom yes)
		(on_board yes)
		(property "Reference" "U" (at 0 {h + 5.08:.2f} 0) {EFF})
		(property "Value" "{p["value"]}" (at 0 {-h - 5.08:.2f} 0) {EFF})
		(property "Footprint" "{lib}:{p["footprint"]}" (at 0 0 0) (hide yes) {EFF})
		(property "Datasheet" "" (at 0 0 0) (hide yes) {EFF})
		(property "Description" "{desc}" (at 0 0 0) (hide yes) {EFF})
		(symbol "{s}_0_1"
			(rectangle (start -22.86 {h + 2.54:.2f}) (end 22.86 {-h - 2.54:.2f}) (stroke (width 0.254) (type default)) (fill (type background)))
		)
		(symbol "{s}_1_1"
{body}
		)
	)'''


def symbol_blocks(m):
    """{lib:name: 블록}, 그리고 각 부품에 pins 를 채운다."""
    p = m["mcu"]
    desc = p["description"] + (". Pin name = LEFT (F side) / RIGHT (B side) function" if m["reversible"] else "")
    blocks = {}
    for q in m["parts"]:
        lib, name = q["sym"]
        key = f"{lib}:{name}"
        if key not in blocks:
            b = mcu_symbol(m, desc) if q["kind"] == "mcu" else lib_block(lib, name)
            blocks[key] = b.replace(f'(symbol "{name}"', f'(symbol "{key}"', 1)
        q["pins"] = pins_of(blocks[key])
    return blocks


def sort_key(ref):
    mm = re.match(r"(\D*)(\d*)", ref)
    return (mm.group(1), int(mm.group(2)) if mm.group(2) else 0, ref)


def place(m):
    """회로도 배치 {참조번호: (x, y, 각도)} (mm, 2.54 격자). 키는 격자, 매트릭스면 스위치 2번 핀 → 짧은 선 → 다이오드 A.
    아래에 MCU·점퍼·기타."""
    pos = {}
    sw = sorted((q for q in m["parts"] if q["kind"] == "switch"), key=lambda q: sort_key(q["ref"]))
    pitch, per = (50.8, 7) if m["mode"] == "matrix" else (25.4, 12)
    for i, q in enumerate(sw):
        x, y = snap(30 + (i % per) * pitch), snap(30 + (i // per) * 15.24)
        swapped = str(q["nets"].get("1", "")).startswith("/K")       # 1·2 핀 바꾼 키: 기호를 돌려 다이오드 쪽 핀을 오른쪽에
        pos[q["ref"]] = (x, y, 180 if swapped else 0)
        pos[q["ref"].replace("SW", "D")] = (x + 13.97, y, 180)   # SW_Push 2번 핀 +5.08, 선 5.08, 180° 회전한 D 의 A 핀 -3.81
    y0 = snap(30 + ((len(sw) - 1) // per + 1) * 15.24 + 25)
    h = (max(sum(q[1] < 0 for q in m["fpads"]), sum(q[1] >= 0 for q in m["fpads"])) - 1) / 2 * G
    pos["U1"] = (snap(90), snap(y0 + h), 0)
    jumpers = sorted((q for q in m["parts"] if q["kind"] == "jumper"), key=lambda q: q["ref"])
    for i, q in enumerate(jumpers):
        pos[q["ref"]] = (snap(160 + (i % 2) * 30.48), snap(y0 + (i // 2) * 15.24), 0)
    for i, kind in enumerate(("reset", "power", "battery", "trrs")):
        for q in m["parts"]:
            if q["kind"] == kind:
                pos[q["ref"]] = (snap(240 + i * 40), snap(y0), 0)
    extra = [q for q in m["parts"] if q["ref"] not in pos and q["kind"] != "hole"]     # 엔코더·OLED·엔코더 다이오드 등
    for i, q in enumerate(sorted(extra, key=lambda q: sort_key(q["ref"]))):
        pos[q["ref"]] = (snap(240 + (i % 3) * 40), snap(y0 + 30 + (i // 3) * 25), 0)
    holes = sorted((q for q in m["parts"] if q["kind"] == "hole"), key=lambda q: sort_key(q["ref"]))
    yb = snap(y0 + max(2 * h, 30 + ((len(extra) + 2) // 3) * 25) + 25)
    for i, q in enumerate(holes):
        pos[q["ref"]] = (snap(40 + i * 30.48), yb, 0)
    return pos, yb + 25


def write(m, out_dir, footprints):
    """footprints: {참조번호: ('lib:이름', BOM 포함)} — PCB 쪽 값 그대로."""
    blocks = symbol_blocks(m)
    # 전원 입력 핀(power_in, 예: SK6812 VDD/VSS)이 있으면 그 넷에 PWR_FLAG — 모듈 핀은 수동이라 ERC 가 '구동 없음'으로 봄
    flag_nets = []
    for q in m["parts"]:
        b = blocks[f"{q['sym'][0]}:{q['sym'][1]}"]
        pin_in = set(re.findall(r'\(pin power_in \w+\s*\(at [^)]*\)[\s\S]*?\(number "([^"]+)"', b))
        for num in pin_in:
            net = q["nets"].get(num)
            if net and net not in flag_nets:
                flag_nets.append(net)
    if flag_nets:
        blocks["power:PWR_FLAG"] = lib_block("power", "PWR_FLAG").replace('(symbol "PWR_FLAG"', '(symbol "power:PWR_FLAG"', 1)
    pos, ybottom = place(m)
    paper = "A3" if ybottom < 280 and max(v[0] for v in pos.values()) < 400 else "A2"
    root = uid("root-sheet")
    name = m["name"]
    note = (f"One reversible PCB for both halves. LEFT: MCU on F side, bridge the J*F jumpers. RIGHT: flip the PCB, "
            f"MCU on B side, bridge the J*B jumpers. MCU pin names = LEFT/RIGHT function." if m["reversible"] else "")
    out = [f'''(kicad_sch
	(version 20260306)
	(generator "splitgen")
	(generator_version "10.0")
	(uuid "{root}")
	(paper "{paper}")
	(title_block (title "{name}") (rev "{m["version"]}") (comment 1 "Generated by splitgen - placement only, route the PCB yourself"))
	(lib_symbols''']
    out += ["\t\t" + b.replace("\n", "\n\t") for b in blocks.values()]
    out.append("\t)")

    def prop(pname, value, x, y, hide=False):
        return (f'\t\t(property "{pname}" "{value}" (at {x:.2f} {y:.2f} 0)' + (" (hide yes)" if hide else "") + f" {EFF})")

    labels, ncs, wires = [], [], []
    for q in sorted(m["parts"], key=lambda q: sort_key(q["ref"])):
        sx, sy, srot = pos[q["ref"]]
        ref = q["ref"]
        pin_txt = "\n".join(f'\t\t(pin "{n}" (uuid "{uid(ref, "pin", n)}"))' for n in q["pins"])
        lib, sname = q["sym"]
        out.append(f'''	(symbol
		(lib_id "{lib}:{sname}")
		(at {sx:.2f} {sy:.2f} {srot})
		(unit 1)
		(exclude_from_sim no)
		(in_bom {"yes" if footprints[ref][1] else "no"})
		(on_board yes)
		(dnp no)
		(uuid "{sym_uuid(ref)}")
{prop("Reference", ref, sx, sy - 5.08)}
{prop("Value", q["value"], sx, sy + 5.08)}
{prop("Footprint", footprints[ref][0], sx, sy, True)}
{prop("Datasheet", "", sx, sy, True)}
{prop("Description", "", sx, sy, True)}
{pin_txt}
		(instances (project "{name}" (path "/{root}" (reference "{ref}") (unit 1))))
	)''')
        c, s = round(math.cos(math.radians(srot))), round(math.sin(math.radians(srot)))
        for num, (px, py, pa, _) in q["pins"].items():
            ax, ay = round(sx + px * c - py * s, 2), round(sy - (px * s + py * c), 2)
            net = q["nets"].get(num)
            if not net:
                ncs.append(f'\t(no_connect (at {ax:.2f} {ay:.2f}) (uuid "{uid(ref, "nc", num)}"))')
                continue
            if m["mode"] == "matrix" and net.startswith("/K") and (q["kind"] == "switch" or
                                                                 (q["kind"] == "diode" and q["ref"][1:].isdigit())):
                if q["kind"] == "switch":     # 스위치 → 다이오드 A 는 선으로 잇고 로컬 라벨 (PCB 넷 이름 "/K0")
                    wires.append(f'\t(wire (pts (xy {ax:.2f} {ay:.2f}) (xy {ax + 5.08:.2f} {ay:.2f})) '
                                 f'(stroke (width 0) (type default)) (uuid "{uid(ref, "wire")}"))')
                    wires.append(f'\t(label "{net.lstrip("/")}" (at {ax + 1.27:.2f} {ay:.2f} 0) '
                                 f'(effects (font (size 1.27 1.27)) (justify left bottom)) (uuid "{uid(ref, "keylabel")}"))')
                continue
            la = (pa + 180 + srot) % 360
            just = "right" if la == 180 else "left"
            labels.append(f'''	(global_label "{net}" (shape passive) (at {ax:.2f} {ay:.2f} {la}) (fields_autoplaced yes)
		(effects (font (size 1.27 1.27)) (justify {just}))
		(uuid "{uid(ref, "label", num)}")
		(property "Intersheetrefs" "${{INTERSHEET_REFS}}" (at {ax:.2f} {ay:.2f} 0) (hide yes) {EFF})
	)''')
    for i, net in enumerate(flag_nets):      # PWR_FLAG + 같은 이름 전역 라벨
        fx, fy = snap(30 + i * 25.4), snap(ybottom - 20)
        out.append(f'''	(symbol (lib_id "power:PWR_FLAG") (at {fx:.2f} {fy:.2f} 0) (unit 1) (exclude_from_sim no) (in_bom no) (on_board no) (dnp no)
		(uuid "{uid("flag", net)}")
{prop("Reference", f"#FLG0{i + 1}", fx, fy - 3.81, True)}
{prop("Value", "PWR_FLAG", fx, fy + 3.81)}
{prop("Footprint", "", fx, fy, True)}
{prop("Datasheet", "", fx, fy, True)}
{prop("Description", "", fx, fy, True)}
		(pin "1" (uuid "{uid("flag", net, "pin")}"))
		(instances (project "{name}" (path "/{root}" (reference "#FLG0{i + 1}") (unit 1))))
	)''')
        labels.append(f'''	(global_label "{net}" (shape passive) (at {fx:.2f} {fy:.2f} 270) (fields_autoplaced yes)
		(effects (font (size 1.27 1.27)) (justify right))
		(uuid "{uid("flag", net, "label")}")
		(property "Intersheetrefs" "${{INTERSHEET_REFS}}" (at {fx:.2f} {fy:.2f} 0) (hide yes) {EFF})
	)''')
    out += labels + ncs + wires
    if note:
        out.append(f'''	(text "{note}"
		(exclude_from_sim no) (at 30 {ybottom - 10:.2f} 0) (effects (font (size 1.27 1.27)) (justify left)) (uuid "{uid("note")}"))''')
    out.append('''	(sheet_instances (path "/" (page "1")))
	(embedded_fonts no)
)''')
    (out_dir / f"{name}.kicad_sch").write_text("\n".join(out) + "\n", encoding="utf-8")
    mcu_key = f'{name}:{m["mcu"]["symbol"]}'
    sym = blocks[mcu_key].replace(f'(symbol "{mcu_key}"', f'(symbol "{m["mcu"]["symbol"]}"', 1)
    (out_dir / f"{name}.kicad_sym").write_text(
        f'(kicad_symbol_lib\n\t(version 20251024)\n\t(generator "splitgen")\n\t{sym.replace(chr(10), chr(10) + chr(9))}\n)\n',
        encoding="utf-8")
    (out_dir / "sym-lib-table").write_text(
        f'(sym_lib_table\n  (version 7)\n  (lib (name "{name}")(type "KiCad")(uri "${{KIPRJMOD}}/{name}.kicad_sym")(options "")(descr "{name}"))\n)\n',
        encoding="utf-8")
    return len(labels), len(ncs)
