"""설정(TOML dict) → 부품·넷 모델. pcbnew 없이 돈다.

좌표는 왼손 기준 mm, KiCad 방향(y 아래). 각도는 KiCad 방향(화면에서 반시계 +).
모델은 dict 하나: parts(참조번호·풋프린트·위치·패드 넷), signals(GPIO 넷 → 좌/우 핀 기능), keys, board 설정.
패드 넷 None = 연결 없음 (PCB 쓰기에서 회로도와 같은 unconnected-(...) 이름을 붙인다).
"""
import math
import re

from mcu import PRESETS, footprint_pads, is_gpio

DIODE_PITCH = 7.62          # Diode_THT:D_DO-35_SOD27_P7.62mm_Horizontal, 원점 = 1번(캐소드) 패드
SWITCHES = ("mx_hotswap_reversible", "choc_hotswap_reversible", "mx_solder_reversible", "choc_solder_reversible")
POWER_NET = {"gnd": "GND", "rst": "RST", "bat": "B+", "vcc": "VCC"}


def rotate(x, y, deg):
    a = math.radians(deg)
    return x * math.cos(a) + y * math.sin(a), -x * math.sin(a) + y * math.cos(a)


def norm_deg(a):
    a = math.fmod(a, 360.0)
    return a - 360 if a > 180 else a + 360 if a <= -180 else a


def d2(a, b):
    return (a[0] - b[0]) ** 2 + (a[1] - b[1]) ** 2


def unit_xy(lay):
    u = lay.get("unit", 19.05)
    return (u, u) if isinstance(u, (int, float)) else tuple(u)


# ---------------------------------------------------------------- 키 배치
def layout_keys(lay):
    """키 목록 [{x, y, rot, row, col, diode}]. 순서 = 본체(행 우선) 다음 엄지. keys 를 주면 그대로 쓴다."""
    if "keys" in lay:
        return [dict(x=k["x"], y=k["y"], rot=k.get("rot", 0.0), row=k.get("row"), col=k.get("col"), diode=k.get("diode"))
                for k in lay["keys"]]
    ux, uy = unit_xy(lay)
    stagger = lay["column_stagger"]
    keys = [dict(x=c * ux, y=r * uy + stagger[c], rot=0.0, row=r, col=c, diode=None)
            for r in range(lay["rows"]) for c in range(len(stagger))]
    for i, t in enumerate(lay.get("thumbs", [])):
        row, col = t.get("matrix", (lay["rows"], i))
        keys.append(dict(x=t["x"], y=t["y"], rot=t.get("rot", 0.0), row=row, col=col, diode=None))
    return keys


# ---------------------------------------------------------------- MCU 핀 계획
def plan_mcu(p, fpads, signals, reversible, roles, center, pad_xy):
    """패드 번호별 면별 대상 넷 tgt[번호] = {F, B} 과 신호 넷별 면별 핀 기능.

    리버서블: 두 면 기능이 모두 GPIO인 패드는 점퍼 없이 신호 하나 (면마다 GPIO 이름은 다름).
    전원·리셋 패드를 먼저 정하고, GPIO가 한 면에만 있는 패드 쌍은 신호가 모자랄 때 점퍼 2개로 양손 같은 GPIO.
    same=True 신호(TRRS DATA)는 양손 같은 GPIO여야 하므로 거울 자기 자신인 패드나 점퍼 쌍을 먼저 쓴다.
    나머지 신호는 MCU에서 먼 것부터 가장 가까운 빈 패드에.
    """
    sides = ("F", "B") if reversible else ("F",)
    fn = {num: {"F": fF, "B": fB} for num, _, _, fF, fB in fpads}
    xy = {num: (x, y) for num, x, y, _, _ in fpads}
    order = [num for num, *_ in fpads]
    tgt = {num: {s: None for s in sides} for num in order}
    touched = set()
    role_of = {p[r]: r for r in roles if r != "gnd" and p.get(r)}
    for num in order:
        for s in sides:
            f = fn[num][s]
            if f in role_of:
                tgt[num][s] = POWER_NET[role_of[f]]
                touched.add(num)
            elif f == p["gnd"] and not reversible:
                tgt[num][s] = "GND"
    if reversible:
        for num in touched:
            for s in sides:
                if fn[num][s] == p["gnd"]:
                    tgt[num][s] = "GND"
        for s in sides:      # 아직 GND가 없는 면: 반대 면 기능이 없거나 GND인 패드를 우선
            if not any(t[s] == "GND" for t in tgt.values()):
                o = "B" if s == "F" else "F"
                cands = [n for n in order if fn[n][s] == p["gnd"]]
                n = min(cands, key=lambda n: fn[n][o] not in (None, p["gnd"]))
                tgt[n][s] = "GND"
                if fn[n][o] == p["gnd"]:
                    tgt[n][o] = "GND"
                touched.add(n)

    g = lambda f: is_gpio(p, f)
    if reversible:
        free = [n for n in order if g(fn[n]["F"]) and g(fn[n]["B"])]
        mirror = {n: next((m for m in order if abs(xy[m][0] + xy[n][0]) < 0.01 and abs(xy[m][1] - xy[n][1]) < 0.01), None)
                  for n in order}
        singles = [(n, mirror[n]) for n in order if g(fn[n]["F"]) and not g(fn[n]["B"]) and mirror[n]]
        same_free = [n for n in free if fn[n]["F"] == fn[n]["B"]]
    else:
        free = [n for n in order if g(fn[n]["F"])]
        singles, same_free = [], list(free)
    used = set()
    funcs = {}

    def single_key(ab):
        return (not (ab[0] in touched or ab[1] in touched), order.index(ab[0]))

    def take_single(s, a, b):
        tgt[a]["F"] = s["net"]
        tgt[b]["B"] = s["net"]
        funcs[s["net"]] = {sd: fn[a]["F"] for sd in sides}
        used.update((a, b))

    for s in [s for s in signals if s.get("same")]:
        n = next((n for n in same_free if n not in used), None)
        if n is not None:
            for sd in sides:
                tgt[n][sd] = s["net"]
            funcs[s["net"]] = {sd: fn[n][sd] for sd in sides}
            used.add(n)
            continue
        a, b = next(((a, b) for a, b in sorted(singles, key=single_key) if a not in used), (None, None))
        if a is None:
            raise ValueError(f"{s['net']}: 양손 같은 GPIO 자리가 없음")
        take_single(s, a, b)

    rest_sig = [s for s in signals if not s.get("same")]
    free_left = [n for n in free if n not in used]
    first, rest = rest_sig[:len(free_left)], rest_sig[len(free_left):]
    for s in sorted(first, key=lambda s: -d2(s["at"], center)):
        best = min(free_left, key=lambda h: d2(s["at"], pad_xy(h)))
        free_left.remove(best)
        for sd in sides:
            tgt[best][sd] = s["net"]
        funcs[s["net"]] = {sd: fn[best][sd] for sd in sides}
    singles = sorted((ab for ab in singles if ab[0] not in used), key=single_key)
    if len(rest) > len(singles):
        raise ValueError(f"GPIO 부족: 신호 {len(signals)}개, 가능 {len(signals) - len(rest) + len(singles)}개")
    for s, (a, b) in zip(rest, singles):
        take_single(s, a, b)
    return tgt, funcs, fn


# ---------------------------------------------------------------- 모델
def build(cfg):
    lay, brd, wiring = cfg["layout"], cfg.get("board", {}), cfg.get("wiring", {})
    lib = cfg["name"]
    reversible = brd.get("reversible", True)
    keys = layout_keys(lay)
    mode = wiring.get("mode", "direct")
    pt = cfg.get("parts", {})

    mc = cfg["mcu"]
    p = dict(PRESETS[mc["preset"]], preset=mc["preset"])
    mx, my = mc["at"]
    mrot = mc.get("rotation", 0.0)
    mback = mc.get("back", False)
    if mback and reversible:
        raise ValueError("mcu.back 은 리버서블이 아닐 때만")
    fpads = footprint_pads(p, reversible)

    def pad_local(num):
        x, y = next((x, y) for n, x, y, *_ in fpads if n == num)
        return (-x if mback else x, y)

    def pad_xy(num):
        dx, dy = rotate(*pad_local(num), mrot)
        return (mx + dx, my + dy)

    parts = []

    def part(**kw):
        kw.setdefault("rot", 0.0)
        kw.setdefault("back", False)
        kw.setdefault("ref_offset", None)
        kw.setdefault("ref_hidden", False)
        parts.append(kw)
        return kw

    sw_fp = cfg.get("switch", {}).get("footprint", "mx_hotswap_reversible")
    if sw_fp not in SWITCHES:
        raise ValueError(f"switch.footprint: {sw_fp} (가능: {SWITCHES})")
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

    roles = {"gnd"}
    if "reset" in pt:
        roles.add("rst")
    if "battery" in pt:
        roles.add("bat")
    if "trrs" in pt:
        roles.add("vcc")
        signals.insert(0, dict(net="DATA", at=tuple(pt["trrs"]["at"]), same=True))
    for r in roles:
        if not p.get(r):
            raise ValueError(f"{mc['preset']} 에는 {r} 핀이 없음 (parts 에서 빼 주세요)")

    doff = wiring.get("diode_offset", [0.0, 5.8] if sw_fp.startswith("mx") else [0.0, -5.6])   # 소켓 반대쪽
    for k, key in enumerate(keys):
        x, y, r = key["x"], key["y"], key["rot"]
        nets = {"1": "GND", "2": f"K{k}"} if mode == "direct" else {"1": f"COL{key['col']}", "2": f"/K{k}"}
        part(ref=f"SW{k + 1}", kind="switch", fp=("custom", sw_fp), at=(x, y), rot=r, value="MX" if "mx" in sw_fp else "Choc",
             nets=nets, ref_offset=rotate(0, 3.0, r), sym=("Switch", "SW_Push"))
        if mode == "matrix":
            if key.get("diode"):          # 명시한 다이오드 중심·각도
                d = key["diode"]
                dr = d.get("rot", r)
                ox, oy = rotate(-DIODE_PITCH / 2, 0, dr)
                dat = (d["x"] + ox, d["y"] + oy)
            else:
                cx, cy = rotate(*doff, r)
                ox, oy = rotate(-DIODE_PITCH / 2, 0, r)
                dat, dr = (x + cx + ox, y + cy + oy), r
            part(ref=f"D{k + 1}", kind="diode", fp=("kicad", "Diode_THT", "D_DO-35_SOD27_P7.62mm_Horizontal"),
                 at=dat, rot=dr, value="1N4148", nets={"1": f"ROW{key['row']}", "2": f"/K{k}"},
                 ref_hidden=True, sym=("Device", "D"))

    # MCU + 점퍼
    tgt, funcs, fn = plan_mcu(p, fpads, signals, reversible, roles, (mx, my), pad_xy)
    hx = max(abs(x) for _, x, *_ in fpads)
    col_rows = {}
    for num, x, y, *_ in fpads:
        col_rows.setdefault(round(x, 2), []).append(y)

    def jname(num, x, y):
        if abs(abs(x) - hx) < 0.01:
            return ("L" if x < 0 else "R") + str(sorted(col_rows[round(x, 2)]).index(y))
        return f"P{num}"

    mcu_nets = {}
    jumpers = []
    for num, x, y, *_ in fpads:
        t = tgt[num]
        if len(set(t.values())) == 1:            # 두 면 같은 넷(또는 단면)
            mcu_nets[num] = t["F"]
            continue
        if any(t[s] is None and fn[num][s] is None for s in t):    # 한 면엔 핀 자체가 없음 → 바로 연결
            mcu_nets[num] = next(v for v in t.values() if v)
            continue
        name = jname(num, x, y)
        mcu_nets[num] = f"J_{name}"
        lx, ly = pad_local(num)
        if name[0] in "LR":       # 헤더 핀: 모듈 안쪽으로 3 mm, 점퍼는 가로
            jx, jy = rotate(lx + (3.0 if lx < 0 else -3.0), ly, mrot)
            jrot = norm_deg(mrot + (0 if lx < 0 else 180))
        else:                     # 안쪽 패드: 모듈 가운데 쪽(y)으로 2.5 mm, 점퍼는 세로
            jx, jy = rotate(lx, ly + (2.5 if ly < 0 else -2.5), mrot)
            jrot = norm_deg(mrot + (90 if ly < 0 else -90))
        for side in ("F", "B"):
            if t[side]:
                jumpers.append(dict(ref=f"J{name}{side}", at=(mx + jx, my + jy), side=side, net=f"J_{name}",
                                    target=t[side], rot=jrot, name=name))
    pin_names = {num: (f"{fF or 'NC'}/{fB or 'NC'}" if reversible else fF) for num, _, _, fF, fB in fpads}
    part(ref="U1", kind="mcu", fp=("custom", "mcu"), at=(mx, my), rot=mrot, back=mback, value=p["value"], nets=mcu_nets,
         ref_hidden=True, sym=(lib, p["symbol"]), pin_names=pin_names)

    def jkey(j):
        return (j["name"][0] not in "LR", int(re.sub(r"\D", "", j["name"]) or 0), j["name"][0] != "L", j["side"] != "F")

    for j in sorted(jumpers, key=jkey):
        part(ref=j["ref"], kind="jumper", fp=("custom", "jumper"), at=j["at"], rot=j["rot"], back=j["side"] == "B",
             value=f"{j['name']}->{j['target']}", nets={"1": j["net"], "2": j["target"]}, ref_hidden=True,
             sym=("Jumper", "SolderJumper_2_Open"))

    # 리셋·배터리·전원·TRRS
    def opt(name):
        c = pt[name]
        return dict(at=tuple(c["at"]), rot=c.get("rot", 0.0), back=c.get("back", False))

    if "reset" in pt:
        rfp = {"tht6mm": ("kicad", "Button_Switch_THT", "SW_PUSH_6mm"),
               "b3u": ("kicad", "Button_Switch_SMD", "SW_SPST_B3U-1000P")}[pt["reset"].get("footprint", "tht6mm")]
        part(ref="SW_RST", kind="reset", fp=rfp, **opt("reset"),
             value="RESET", nets={"1": "RST", "2": "GND"}, ref_offset=pt["reset"].get("ref_offset"), sym=("Switch", "SW_Push"))
    bat_net = "BAT" if "power" in pt else "B+"
    if "battery" in pt:
        part(ref="BT1", kind="battery", fp=("kicad", "Connector_JST", "JST_PH_B2B-PH-K_1x02_P2.00mm_Vertical"),
             **opt("battery"), value="BATT", nets={"1": bat_net, "2": "GND"}, ref_offset=pt["battery"].get("ref_offset"),
             sym=("Connector_Generic", "Conn_01x02"))
    if "power" in pt:
        if "battery" not in pt:
            raise ValueError("parts.power 는 battery 와 함께")
        part(ref="SW_PWR", kind="power", fp=("custom", "slide_spdt"), **opt("power"), value="POWER",
             nets={"2": "B+", "1": "BAT", "3": None}, ref_offset=pt["power"].get("ref_offset", (0, -2.9)),
             sym=("Switch", "SW_SPDT"))
    if "trrs" in pt:
        part(ref="J1", kind="trrs", fp=("custom", "trrs"), **opt("trrs"), value="TRRS",
             nets={"S": "VCC", "T": "DATA", "R2": "GND", "R1": None}, ref_offset=pt["trrs"].get("ref_offset"),
             sym=("Connector_Audio", "AudioJack4"))
    for k, h in enumerate(brd.get("holes", [])):
        part(ref=f"H{k + 1}", kind="hole", fp=("kicad", "MountingHole", "MountingHole_2.2mm_M2"), at=tuple(h[:2]),
             value="MountingHole_2.2mm_M2", nets={}, sym=("Mechanical", "MountingHole"))

    # GND 를 MCU 말고 쓰는 부품이 없으면 (매트릭스만, 리셋·TRRS·배터리 없음) MCU GND 핀은 비워 둔다 (ERC 단일 핀 넷)
    gnd_users = [q for q in parts if q["kind"] != "mcu" and "GND" in q["nets"].values()]
    if not gnd_users:
        u = next(q for q in parts if q["kind"] == "mcu")
        u["nets"] = {k: (None if v == "GND" else v) for k, v in u["nets"].items()}

    sides = ("left", "right") if reversible else ("left",)
    sig_funcs = {net: {sd: f[s] for sd, s in zip(sides, ("F", "B"))} for net, f in funcs.items()}
    return dict(name=lib, version=cfg.get("version", "v0"), reversible=reversible, mode=mode, keys=keys,
                parts=parts, mcu=p, fpads=fpads, mcu_at=(mx, my, mrot), signals=sig_funcs, board=brd, layout=lay,
                silk=cfg.get("silk", []), parts_cfg=pt, roles=sorted(roles), switch=sw_fp)
