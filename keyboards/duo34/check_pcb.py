"""duo34.kicad_pcb 의 리버서블 배선을 좌/우 각각 검증한다.

- 왼손: MCU를 F 면에 부품면 위로, F 점퍼 4개 납땜.
- 오른손: PCB를 뒤집어 MCU를 B 면에, B 점퍼 4개 납땜. MCU 핀 기능은 두 열이 서로 바뀐다.
각 넷에 연결되는 MCU 핀 기능을 모아 다음을 확인한다.
  1) 키 넷 17개: GPIO 하나씩, 서로 다르고 pinmap.json 과 일치
  2) GND 넷: MCU GND 포함, 다른 기능 없음 (전원 단락 없음)
  3) B+ 넷: MCU B+ 와 전원 스위치, RST 넷: MCU RST 와 리셋 버튼
  4) 3V3 은 아무 데도 연결되지 않음

실행: "C:/Program Files/KiCad/10.0/bin/python.exe" check_pcb.py
"""
import json
import sys
from pathlib import Path

import pcbnew

HERE = Path(__file__).parent
sys.path.insert(0, str(HERE))
PINS_L = ["P0.06", "P0.08", "GND", "GND", "P0.17", "P0.20", "P0.22", "P0.24", "P1.00", "P0.11", "P1.04", "P1.06"]
PINS_R = ["B+", "GND", "RST", "3V3", "P0.31", "P0.29", "P0.02", "P1.15", "P1.13", "P1.11", "P0.10", "P0.09"]

board = pcbnew.LoadBoard(str(HERE / "duo34.kicad_pcb"))
fps = {f.GetReference(): f for f in board.GetFootprints()}
pinmap = json.loads((HERE / "pinmap.json").read_text(encoding="utf-8"))["keys"]


def pad_net(ref, num):
    return [p.GetNetname() for p in fps[ref].Pads() if p.GetNumber() == num]


def mcu_func(num, side):
    n = int(num)
    col, i = ("L", n - 1) if n <= 12 else ("R", 24 - n)
    if side == "left":
        return PINS_L[i] if col == "L" else PINS_R[i]
    return PINS_R[i] if col == "L" else PINS_L[i]


errors = []
for side, jside in (("left", "F"), ("right", "B")):
    # 점퍼 납땜 = 두 넷 합치기 (union-find)
    parent = {}

    def find(a):
        parent.setdefault(a, a)
        while parent[a] != a:
            parent[a] = parent[parent[a]]
            a = parent[a]
        return a

    for ref, f in fps.items():
        if ref.startswith("J") and ref.endswith(jside):
            a, b = pad_net(ref, "1")[0], pad_net(ref, "2")[0]
            parent[find(a)] = find(b)
    groups = {}
    for p in fps["U1"].Pads():
        if p.GetNetname() and not p.GetNetname().startswith("unconnected-"):   # 연결 없는 핀(넷 1패드)
            groups.setdefault(find(p.GetNetname()), []).append(mcu_func(p.GetNumber(), side))
    funcs = lambda name: groups.get(find(name), [])

    for k in pinmap:
        f = funcs(f"K{k['key']}")
        if f != [k[side]]:
            errors.append(f"{side} K{k['key']}: MCU {f}, pinmap {k[side]}")
    gnd = funcs("GND")
    if not gnd or set(gnd) != {"GND"}:
        errors.append(f"{side} GND: {gnd}")
    if funcs("B+") != ["B+"] or find(pad_net("SW_PWR", "2")[0]) != find("B+"):
        errors.append(f"{side} B+: {funcs('B+')}")
    if funcs("RST") != ["RST"] or find(pad_net("SW_RST", "1")[0]) != find("RST"):
        errors.append(f"{side} RST: {funcs('RST')}")
    for g, fl in groups.items():
        if "3V3" in fl:
            errors.append(f"{side} 3V3 연결됨: {g}")
        if len(fl) > 1 and set(fl) != {"GND"}:
            errors.append(f"{side} 단락: {g} {fl}")
    used = sorted(f for k in pinmap for f in [k[side]])
    if len(set(used)) != 17:
        errors.append(f"{side} GPIO 중복: {used}")
    print(f"{side}: 키 17개 → {', '.join(k[side] for k in pinmap)}")

# 스위치 리버서블: 각 스위치의 1번 쌍 = GND, 2번 쌍 = 키 넷
for k in range(17):
    ref = f"SW{k + 1}"
    if set(pad_net(ref, "1")) != {"GND"} or set(pad_net(ref, "2")) != {f"K{k}"}:
        errors.append(f"{ref} 패드 넷 {pad_net(ref, '1')} {pad_net(ref, '2')}")

print("PASS" if not errors else "FAIL\n" + "\n".join(errors))
sys.exit(1 if errors else 0)
