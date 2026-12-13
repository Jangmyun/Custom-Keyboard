"""설정(TOML dict) → 부품·넷 모델. pcbnew 없이 돈다.

좌표는 왼손 기준 mm, KiCad 방향(y 아래). 각도는 KiCad 방향(화면에서 반시계 +).
모델은 dict 하나: parts(참조번호·풋프린트·위치·패드 넷), signals(GPIO 넷 → 좌/우 핀 기능), keys, board 설정.
패드 넷 None = 연결 없음 (PCB 쓰기에서 회로도와 같은 unconnected-(...) 이름을 붙인다).
"""
import math
import re

MCU_PRESETS = {
    # nice!nano v2 핀배열. 부품면에서 볼 때 USB 위, 왼열/오른열 위→아래
    "supermini_nrf52840": dict(
        footprint="SuperMini_nRF52840_Reversible", symbol="SuperMini_nRF52840", value="SuperMini_nRF52840",
        description="nice!nano v2 compatible nRF52840",
        pins_left=["P0.06", "P0.08", "GND", "GND", "P0.17", "P0.20", "P0.22", "P0.24", "P1.00", "P0.11", "P1.04", "P1.06"],
        pins_right=["B+", "GND", "RST", "3V3", "P0.31", "P0.29", "P0.02", "P1.15", "P1.13", "P1.11", "P0.10", "P0.09"],
        gpio=r"P\d\.\d\d$", pitch=2.54, row_spacing=15.24, silk=(-9, -16.2, 9, 16.5),
        bat="B+", gnd="GND", rst="RST"),
}
MCU_PRESETS["nice_nano_v2"] = MCU_PRESETS["supermini_nrf52840"]

DIODE_PITCH = 7.62          # Diode_THT:D_DO-35_SOD27_P7.62mm_Horizontal, 원점 = 1번(캐소드) 패드


def rotate(x, y, deg):
    a = math.radians(deg)
    return x * math.cos(a) + y * math.sin(a), -x * math.sin(a) + y * math.cos(a)


def norm_deg(a):
    a = math.fmod(a, 360.0)
    return a - 360 if a > 180 else a + 360 if a <= -180 else a


def d2(a, b):
    return (a[0] - b[0]) ** 2 + (a[1] - b[1]) ** 2


# ---------------------------------------------------------------- 키 배치
def layout_keys(lay):
    """키 목록 [{x, y, rot, row, col}]. 순서 = 본체(행 우선) 다음 엄지. keys 를 주면 그대로 쓴다."""
    if "keys" in lay:
        return [dict(x=k["x"], y=k["y"], rot=k.get("rot", 0.0), row=k.get("row"), col=k.get("col")) for k in lay["keys"]]
    u = lay.get("unit", 19.05)
    stagger = lay["column_stagger"]
    keys = [dict(x=c * u, y=r * u + stagger[c], rot=0.0, row=r, col=c)
            for r in range(lay["rows"]) for c in range(len(stagger))]
    for i, t in enumerate(lay.get("thumbs", [])):
        row, col = t.get("matrix", (lay["rows"], i))
        keys.append(dict(x=t["x"], y=t["y"], rot=t.get("rot", 0.0), row=row, col=col))
    return keys


# ---------------------------------------------------------------- MCU 핀 계획
def mcu_pads(p):
    """패드 목록 [(열, 인덱스, 번호)]. 왼열 1..n, 오른열 2n..n+1 (Pro Micro 번호 방식)."""
    n = len(p["pins_left"])
    return [(c, i, str(i + 1) if c == "L" else str(2 * n - i)) for i in range(n) for c in ("L", "R")]


def pad_func(p, col, i, side):
    """F 면 장착(side F)이면 제 열 기능, 뒤집어 B 면 장착이면 반대 열 기능."""
    own, other = (p["pins_left"], p["pins_right"]) if col == "L" else (p["pins_right"], p["pins_left"])
    return own[i] if side == "F" else other[i]


def plan_mcu(p, signals, reversible):
    """각 패드의 면별 대상 넷 tgt[(열, i)] = {F: 넷|None, B: 넷|None} 과 신호 넷별 핀 기능.

    리버서블: 두 열이 모두 GPIO인 줄은 점퍼 없이 신호 2개. 나머지 줄은 면마다 기능이 달라 솔더 점퍼로 고른다
    (전원·리셋 줄을 먼저, GPIO 하나뿐인 줄은 신호가 모자랄 때). 신호는 MCU에서 먼 것부터 가장 가까운 빈 패드에.
    """
    is_gpio = lambda f: re.match(p["gpio"], f) is not None
    n = len(p["pins_left"])
    sides = ("F", "B") if reversible else ("F",)
    tgt = {(c, i): {s: None for s in sides} for c, i, _ in mcu_pads(p)}
    power = {p["bat"]: "B+", p["rst"]: "RST", p["gnd"]: "GND"}

    if reversible:
        free_rows = [i for i in range(n) if is_gpio(p["pins_left"][i]) and is_gpio(p["pins_right"][i])]
        single_rows = [i for i in range(n) if i not in free_rows
                       and is_gpio(p["pins_left"][i]) != is_gpio(p["pins_right"][i])]
        free_pads = [(c, i) for i in free_rows for c in ("L", "R")]
    else:
        free_rows, single_rows = [], []
        free_pads = [(c, i) for c, i, _ in mcu_pads(p) if is_gpio(pad_func(p, c, i, "F"))]

    # 전원·리셋: 기능이 맞는 면에 넷 (같은 줄의 다른 기능 GND도 함께)
    touched = set()
    for c, i, _ in mcu_pads(p):
        for s in sides:
            f = pad_func(p, c, i, s)
            if f in (p["bat"], p["rst"]) or (f == p["gnd"] and not reversible):
                tgt[(c, i)][s] = power[f]
                touched.add(i)
    if reversible:
        for c, i, _ in mcu_pads(p):
            if i in touched:
                for s in sides:
                    if pad_func(p, c, i, s) == p["gnd"]:
                        tgt[(c, i)][s] = "GND"
        for s in sides:      # 아직 GND가 없는 면이 있으면 GND 패드 하나 더
            if not any(t[s] == "GND" for t in tgt.values()):
                c, i = next((c, i) for c, i, _ in mcu_pads(p) if pad_func(p, c, i, s) == p["gnd"])
                tgt[(c, i)][s] = "GND"
                touched.add(i)

    # 신호 배정
    funcs = {}
    if len(signals) > len(free_pads) + len(single_rows):
        raise ValueError(f"GPIO 부족: 신호 {len(signals)}개, 가능 {len(free_pads) + len(single_rows)}개")
    first, rest = signals[:len(free_pads)], signals[len(free_pads):]
    free = list(free_pads)
    for s in sorted(first, key=lambda s: -d2(s["at"], p["_center"])):
        best = min(free, key=lambda h: d2(s["at"], p["_pad_xy"](*h)))
        free.remove(best)
        for sd in sides:
            tgt[best][sd] = s["net"]
        funcs[s["net"]] = {sd: pad_func(p, *best, sd) for sd in sides}
    single_rows.sort(key=lambda i: (i not in touched, i))
    for s, i in zip(rest, single_rows):
        gcol = "L" if is_gpio(p["pins_left"][i]) else "R"
        other = "R" if gcol == "L" else "L"
        tgt[(gcol, i)]["F"] = s["net"]          # 제 열 GPIO = F 면 기능
        tgt[(other, i)]["B"] = s["net"]         # 반대 열 패드는 뒤집으면 같은 GPIO
        g = pad_func(p, gcol, i, "F")
        funcs[s["net"]] = {sd: g for sd in sides}
    return tgt, funcs


# ---------------------------------------------------------------- 모델
def build(cfg):
    lay, brd, wiring = cfg["layout"], cfg.get("board", {}), cfg.get("wiring", {})
    lib = cfg["name"]
    reversible = brd.get("reversible", True)
    keys = layout_keys(lay)
    mode = wiring.get("mode", "direct")

    mc = cfg["mcu"]
    p = dict(MCU_PRESETS[mc["preset"]])
    mx, my = mc["at"]
    mrot = mc.get("rotation", 0.0)
    n = len(p["pins_left"])

    def pad_local(col, i):
        return (-p["row_spacing"] / 2 if col == "L" else p["row_spacing"] / 2, -(n - 1) / 2 * p["pitch"] + p["pitch"] * i)

    def pad_xy(col, i):
        dx, dy = rotate(*pad_local(col, i), mrot)
        return (mx + dx, my + dy)

    p["_center"], p["_pad_xy"] = (mx, my), pad_xy

    parts = []

    def part(**kw):
        kw.setdefault("rot", 0.0)
        kw.setdefault("back", False)
        kw.setdefault("ref_offset", None)
        kw.setdefault("ref_hidden", False)
        parts.append(kw)
        return kw

    # 스위치 (+ 매트릭스 다이오드)
    sw_fp = cfg.get("switch", {}).get("footprint", "mx_hotswap_reversible")
    assert sw_fp == "mx_hotswap_reversible", sw_fp
    signals = []
    if mode == "direct":
        for k, key in enumerate(keys):
            signals.append(dict(net=f"K{k}", at=(key["x"], key["y"])))
    elif mode == "matrix":
        rows = sorted({k["row"] for k in keys})
        cols = sorted({k["col"] for k in keys})
        for kind, vals, attr in (("ROW", rows, "row"), ("COL", cols, "col")):
            for v in vals:
                ks = [k for k in keys if k[attr] == v]
                signals.append(dict(net=f"{kind}{v}", at=(sum(k["x"] for k in ks) / len(ks), sum(k["y"] for k in ks) / len(ks))))
    else:
        raise ValueError(mode)

    doff = wiring.get("diode_offset", [0.0, 5.8])
    for k, key in enumerate(keys):
        x, y, r = key["x"], key["y"], key["rot"]
        nets = {"1": "GND", "2": f"K{k}"} if mode == "direct" else {"1": f"COL{key['col']}", "2": f"/K{k}"}
        part(ref=f"SW{k + 1}", kind="switch", fp=("custom", sw_fp), at=(x, y), rot=r, value="MX", nets=nets,
             ref_offset=rotate(0, 3.0, r), sym=("Switch", "SW_Push"))
        if mode == "matrix":
            cx, cy = rotate(*doff, r)
            ox, oy = rotate(-DIODE_PITCH / 2, 0, r)
            part(ref=f"D{k + 1}", kind="diode", fp=("kicad", "Diode_THT", "D_DO-35_SOD27_P7.62mm_Horizontal"),
                 at=(x + cx + ox, y + cy + oy), rot=r, value="1N4148", nets={"1": f"ROW{key['row']}", "2": f"/K{k}"},
                 ref_hidden=True, sym=("Device", "D"))

    # MCU + 점퍼
    tgt, funcs = plan_mcu(p, signals, reversible)
    mcu_nets = {}
    jumpers = []
    for col, i, num in mcu_pads(p):
        t = tgt[(col, i)]
        vals = set(t.values())
        if len(vals) == 1:                     # 두 면 같은 넷(또는 단면) → 바로 연결
            mcu_nets[num] = vals.pop()
            continue
        name = f"{col}{i}"
        mcu_nets[num] = f"J_{name}"
        lx, ly = pad_local(col, i)
        jx, jy = rotate(lx + (3.0 if col == "L" else -3.0), ly, mrot)
        for side in ("F", "B"):
            if t[side]:
                jumpers.append(dict(ref=f"J{name}{side}", at=(mx + jx, my + jy), side=side, net=f"J_{name}",
                                    target=t[side], rot=norm_deg(mrot + (0 if col == "L" else 180)), name=name))
    pin_names = [f"{a}/{b}" if reversible else a for a, b in zip(p["pins_left"], p["pins_right"])]
    pin_names += [f"{b}/{a}" if reversible else b for a, b in zip(p["pins_left"], p["pins_right"])][::-1]
    part(ref="U1", kind="mcu", fp=("custom", "mcu"), at=(mx, my), rot=mrot, value=p["value"], nets=mcu_nets,
         ref_hidden=True, sym=(lib, p["symbol"]), pin_names=pin_names)
    for j in sorted(jumpers, key=lambda j: (int(j["name"][1:]), j["name"][0] != "L", j["side"] != "F")):
        part(ref=j["ref"], kind="jumper", fp=("custom", "jumper"), at=j["at"], rot=j["rot"], back=j["side"] == "B",
             value=f"{j['name']}->{j['target']}", nets={"1": j["net"], "2": j["target"]}, ref_hidden=True,
             sym=("Jumper", "SolderJumper_2_Open"))

    # 리셋·배터리·전원
    pt = cfg.get("parts", {})
    if "reset" in pt:
        part(ref="SW_RST", kind="reset", fp=("kicad", "Button_Switch_THT", "SW_PUSH_6mm"), at=tuple(pt["reset"]["at"]),
             rot=pt["reset"].get("rot", 0.0), value="RESET", nets={"1": "RST", "2": "GND"},
             ref_offset=pt["reset"].get("ref_offset"), sym=("Switch", "SW_Push"))
    bat_net = "BAT" if "power" in pt else "B+"
    if "battery" in pt:
        part(ref="BT1", kind="battery", fp=("kicad", "Connector_JST", "JST_PH_B2B-PH-K_1x02_P2.00mm_Vertical"),
             at=tuple(pt["battery"]["at"]), rot=pt["battery"].get("rot", 0.0), value="BATT",
             nets={"1": bat_net, "2": "GND"}, ref_offset=pt["battery"].get("ref_offset"), sym=("Connector_Generic", "Conn_01x02"))
    if "power" in pt:
        part(ref="SW_PWR", kind="power", fp=("custom", "slide_spdt"), at=tuple(pt["power"]["at"]),
             rot=pt["power"].get("rot", 0.0), value="POWER", nets={"2": "B+", "1": "BAT", "3": None},
             ref_offset=pt["power"].get("ref_offset", (0, -2.9)), sym=("Switch", "SW_SPDT"))
    for k, h in enumerate(brd.get("holes", [])):
        part(ref=f"H{k + 1}", kind="hole", fp=("kicad", "MountingHole", "MountingHole_2.2mm_M2"), at=tuple(h),
             value="MountingHole_2.2mm_M2", nets={}, sym=("Mechanical", "MountingHole"))

    sides = ("left", "right") if reversible else ("left",)
    sig_funcs = {net: {sd: f[s] for sd, s in zip(sides, ("F", "B"))} for net, f in funcs.items()}
    return dict(name=lib, version=cfg.get("version", "v0"), reversible=reversible, mode=mode, keys=keys,
                parts=parts, mcu=p, mcu_at=(mx, my, mrot), signals=sig_funcs, board=brd, layout=lay,
                silk=cfg.get("silk", []), parts_cfg=pt)
