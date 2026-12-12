"""duo34.kicad_pcb 의 넷으로 회로도(duo34.kicad_sch)를 만든다. PCB가 원본이고 회로도는 문서용.

- 심볼 핀마다 전역 라벨(넷 이름)을 붙여 연결한다. 연결 없는 핀은 no_connect.
- 심볼 UUID = uuid5(네임스페이스, 참조번호) — gen_pcb.py 가 풋프린트 경로를 같은 값으로 넣어 PCB와 연결된다.
- MCU 핀 이름은 "왼손 기능/오른손 기능" (PCB를 뒤집으면 두 열의 기능이 바뀐다).

실행: "C:/Program Files/KiCad/10.0/bin/python.exe" gen_sch.py   (gen_pcb.py 다음)
"""
import re
import uuid
from pathlib import Path

import pcbnew

HERE = Path(__file__).parent
SYMLIB = Path(r"C:/Program Files/KiCad/10.0/share/kicad/symbols")
SCH_NS = uuid.UUID("6c0a3a52-4f0e-4d8e-9a57-6d756f333400")
ROOT = str(uuid.uuid5(SCH_NS, "root-sheet"))
PINS_L = ["P0.06", "P0.08", "GND", "GND", "P0.17", "P0.20", "P0.22", "P0.24", "P1.00", "P0.11", "P1.04", "P1.06"]
PINS_R = ["B+", "GND", "RST", "3V3", "P0.31", "P0.29", "P0.02", "P1.15", "P1.13", "P1.11", "P0.10", "P0.09"]


def uid(*k):
    return str(uuid.uuid5(SCH_NS, "/".join(map(str, k))))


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
    return {m.group(4): (float(m.group(1)), float(m.group(2)), int(float(m.group(3))))
            for m in re.finditer(r'\(pin \w+ \w+\s*\(at ([-\d.]+) ([-\d.]+) ([-\d.]+)\).*?\(number "([^"]+)"', block, re.S)}


def mcu_symbol():
    pins = []
    for i in range(12):
        y = 13.97 - 2.54 * i
        pins.append((str(i + 1), f"{PINS_L[i]}/{PINS_R[i]}", -27.94, y, 0))
        pins.append((str(24 - i), f"{PINS_R[i]}/{PINS_L[i]}", 27.94, y, 180))
    eff = "(effects (font (size 1.27 1.27)))"
    body = "\n".join(f'\t\t\t(pin passive line (at {x} {y} {a}) (length 5.08) (name "{n}" {eff}) (number "{num}" {eff}))'
                     for num, n, x, y, a in pins)
    return f'''(symbol "SuperMini_nRF52840"
		(pin_names (offset 1.016))
		(exclude_from_sim no)
		(in_bom yes)
		(on_board yes)
		(property "Reference" "U" (at 0 19.05 0) {eff})
		(property "Value" "SuperMini_nRF52840" (at 0 -19.05 0) {eff})
		(property "Footprint" "duo34:SuperMini_nRF52840_Reversible" (at 0 0 0) (hide yes) {eff})
		(property "Datasheet" "" (at 0 0 0) (hide yes) {eff})
		(property "Description" "nice!nano v2 compatible nRF52840. Pin name = LEFT (F side) / RIGHT (B side) function" (at 0 0 0) (hide yes) {eff})
		(symbol "SuperMini_nRF52840_0_1"
			(rectangle (start -22.86 16.51) (end 22.86 -16.51) (stroke (width 0.254) (type default)) (fill (type background)))
		)
		(symbol "SuperMini_nRF52840_1_1"
{body}
		)
	)'''


# 참조번호 접두 → (라이브러리, 심볼)
KINDS = [
    (r"SW\d+$", "Switch", "SW_Push"),
    (r"SW_RST$", "Switch", "SW_Push"),
    (r"SW_PWR$", "Switch", "SW_SPDT"),
    (r"J\w+[FB]$", "Jumper", "SolderJumper_2_Open"),
    (r"BT1$", "Connector_Generic", "Conn_01x02"),
    (r"H\d+$", "Mechanical", "MountingHole"),
    (r"U1$", "duo34", "SuperMini_nRF52840"),
]

board = pcbnew.LoadBoard(str(HERE / "duo34.kicad_pcb"))
parts = []
for fp in board.GetFootprints():
    ref = fp.GetReference()
    lib, name = next((l, n) for pat, l, n in KINDS if re.match(pat, ref))
    nets = {}
    for p in fp.Pads():
        if p.GetNumber():
            n = p.GetNetname()
            nets.setdefault(p.GetNumber(), "" if n.startswith("unconnected-") else n)
    fpid = fp.GetFPID()
    parts.append(dict(ref=ref, lib=lib, name=name, value=fp.GetValue(), nets=nets, in_bom=not fp.IsExcludedFromBOM(),
                      footprint=f"{fpid.GetLibNickname().wx_str() or 'duo34'}:{fpid.GetLibItemName().wx_str()}"))


def sort_key(p):
    m = re.match(r"(\D*)(\d*)", p["ref"])
    return (m.group(1), int(m.group(2)) if m.group(2) else 0, p["ref"])


parts.sort(key=sort_key)

# 배치 (mm, 2.54 격자)
G = 2.54


def snap(v):
    return round(v / G) * G


pos = {}
keys = [p for p in parts if re.match(r"SW\d+$", p["ref"])]
for i, p in enumerate(keys):
    pos[p["ref"]] = (snap(30 + (i % 6) * 25.4), snap(30 + (i // 6) * 15.24))
pos["U1"] = (snap(90), snap(120))
jumpers = [p for p in parts if p["lib"] == "Jumper"]
for i, p in enumerate(jumpers):
    pos[p["ref"]] = (snap(160 + (i % 2) * 30.48), snap(100 + (i // 2) * 12.7))
pos["SW_RST"] = (snap(160), snap(160))
pos["SW_PWR"] = (snap(200), snap(160))
pos["BT1"] = (snap(240), snap(160))
holes = [p for p in parts if p["lib"] == "Mechanical"]
for i, p in enumerate(holes):
    pos[p["ref"]] = (snap(40 + i * 30.48), snap(180))

blocks = {}
for p in parts:
    key = f'{p["lib"]}:{p["name"]}'
    if key not in blocks:
        b = mcu_symbol() if p["lib"] == "duo34" else lib_block(p["lib"], p["name"])
        blocks[key] = b.replace(f'(symbol "{p["name"]}"', f'(symbol "{key}"', 1)
    p["pins"] = pins_of(blocks[key])

EFF = "(effects (font (size 1.27 1.27)))"


def prop(name, value, x, y, hide=False):
    return (f'\t\t(property "{name}" "{value}" (at {x:.2f} {y:.2f} 0)' + (" (hide yes)" if hide else "")
            + f" {EFF})")


out = [f'''(kicad_sch
	(version 20260306)
	(generator "duo34_gen_sch")
	(generator_version "10.0")
	(uuid "{ROOT}")
	(paper "A3")
	(title_block (title "duo34") (rev "{re.search(r'VERSION = "([^"]+)"', (HERE / "gen_pcb.py").read_text(encoding="utf-8")).group(1)}") (comment 1 "Generated by gen_sch.py from duo34.kicad_pcb nets - the PCB is the source"))
	(lib_symbols''']
out += ["\t\t" + b.replace("\n", "\n\t") for b in blocks.values()]
out.append("\t)")

labels, ncs = [], []
for p in parts:
    sx, sy = pos[p["ref"]]
    u = str(uuid.uuid5(SCH_NS, p["ref"]))
    pin_txt = "\n".join(f'\t\t(pin "{n}" (uuid "{uid(p["ref"], "pin", n)}"))' for n in p["pins"])
    out.append(f'''	(symbol
		(lib_id "{p["lib"]}:{p["name"]}")
		(at {sx:.2f} {sy:.2f} 0)
		(unit 1)
		(exclude_from_sim no)
		(in_bom {"yes" if p["in_bom"] else "no"})
		(on_board yes)
		(dnp no)
		(uuid "{u}")
{prop("Reference", p["ref"], sx, sy - 5.08)}
{prop("Value", p["value"], sx, sy + 5.08)}
{prop("Footprint", p["footprint"], sx, sy, True)}
{prop("Datasheet", "", sx, sy, True)}
{prop("Description", "", sx, sy, True)}
{pin_txt}
		(instances (project "duo34" (path "/{ROOT}" (reference "{p["ref"]}") (unit 1))))
	)''')
    for num, (px, py, pa) in p["pins"].items():
        ax, ay = round(sx + px, 2), round(sy - py, 2)
        net = p["nets"].get(num, "")
        if not net:
            ncs.append(f'\t(no_connect (at {ax:.2f} {ay:.2f}) (uuid "{uid(p["ref"], "nc", num)}"))')
            continue
        la = (pa + 180) % 360
        just = "right" if la == 180 else "left"
        labels.append(f'''	(global_label "{net}" (shape passive) (at {ax:.2f} {ay:.2f} {la}) (fields_autoplaced yes)
		(effects (font (size 1.27 1.27)) (justify {just}))
		(uuid "{uid(p["ref"], "label", num)}")
		(property "Intersheetrefs" "${{INTERSHEET_REFS}}" (at {ax:.2f} {ay:.2f} 0) (hide yes) {EFF})
	)''')
out += labels + ncs
out.append(f'''	(text "One reversible PCB for both halves. LEFT: MCU on F side, bridge the 4 J*F jumpers. RIGHT: flip the PCB, MCU on B side, bridge the 4 J*B jumpers. MCU pin names = LEFT/RIGHT function."
		(exclude_from_sim no) (at 30 205 0) (effects (font (size 1.27 1.27)) (justify left)) (uuid "{uid("note")}"))''')
out.append(f'''	(sheet_instances (path "/" (page "1")))
	(embedded_fonts no)
)''')
(HERE / "duo34.kicad_sch").write_text("\n".join(out) + "\n", encoding="utf-8")

# 사용자 심볼 라이브러리 (편집용)
(HERE / "duo34.kicad_sym").write_text(
    '(kicad_symbol_lib\n\t(version 20251024)\n\t(generator "duo34_gen_sch")\n\t' + mcu_symbol().replace("\n", "\n\t") + "\n)\n",
    encoding="utf-8")
(HERE / "sym-lib-table").write_text(
    '(sym_lib_table\n  (version 7)\n  (lib (name "duo34")(type "KiCad")(uri "${KIPRJMOD}/duo34.kicad_sym")(options "")(descr "duo34"))\n)\n',
    encoding="utf-8")
print(f"symbols {len(parts)}, labels {len(labels)}, no_connect {len(ncs)}")
