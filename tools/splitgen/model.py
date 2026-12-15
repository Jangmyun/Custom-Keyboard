"""설정(TOML dict) → 부품·넷 모델. pcbnew 없이 돈다.

좌표는 왼손 기준 mm, KiCad 방향(y 아래). 각도는 KiCad 방향(화면에서 반시계 +).
모델은 dict 하나: parts(참조번호·풋프린트·위치·패드 넷), signals(GPIO 넷 → 좌/우 핀 기능), keys, board 설정.
패드 넷 None = 연결 없음 (PCB 쓰기에서 회로도와 같은 unconnected-(...) 이름을 붙인다).
"""
import copy
import math
import re
from collections import Counter

from mcu import PRESETS, footprint_pads, is_gpio

DIODE_PITCH = 7.62          # Diode_THT:D_DO-35_SOD27_P7.62mm_Horizontal, 원점 = 1번(캐소드) 패드
SWITCHES = ("mx_hotswap_reversible", "choc_hotswap_reversible", "mx_solder_reversible", "choc_solder_reversible",
            "mx_hotswap", "choc_hotswap")          # 뒤 둘 = 단면 핫스왑 (리버서블 아닌 보드)
POWER_NET = {"gnd": "GND", "rst": "RST", "bat": "B+", "vcc": "VCC"}
LABELS = ("label", "label2", "label_r", "label2_r")   # 키 글자 (1층, 2층, 스플릿 오른손 거울 키의 1·2층) → 펌웨어 키맵


def rotate(x, y, deg):
    a = math.radians(deg)
    return x * math.cos(a) + y * math.sin(a), -x * math.sin(a) + y * math.cos(a)


def norm_deg(a):
    a = math.fmod(a, 360.0)
    return a - 360 if a > 180 else a + 360 if a <= -180 else a


def fw_split(m):
    """펌웨어 기준 스플릿 여부와 (오른손 핀까지 채운) 모델. 리버서블이면 그대로, board.split = "mirror" 면
    오른손 PCB 가 왼손의 거울 (같은 GPIO) 이라 보고 오른손 핀 = 왼손 핀."""
    if m["reversible"]:
        return True, m
    if m["board"].get("split") == "mirror":
        return True, dict(m, signals={n: dict(f, right=f["left"]) for n, f in m["signals"].items()})
    return False, m


def encoders(pt):
    """parts.encoder 는 표 하나 또는 표 목록."""
    e = pt.get("encoder", [])
    return [e] if isinstance(e, dict) else list(e)


def d2(a, b):
    return (a[0] - b[0]) ** 2 + (a[1] - b[1]) ** 2


CHOC_UNIT = [18.0, 17.0]      # Choc 키 간격 (가로 18, 세로 17 mm). MX = 19.05


def unit_xy(lay):
    u = lay.get("unit", 19.05)
    return (u, u) if isinstance(u, (int, float)) else tuple(u)


# ---------------------------------------------------------------- 스태빌라이저
# Cherry MX PCB 마운트(나사식·GMK 스크류인 포함) 스태빌라이저: 키 길이(u) 이상 → 스위치 중심에서 좌우 와이어 끝 거리(mm).
# 2~2.75u = 0.94" 간격 (±11.938, Cherry MX 데이터시트 / KiCad Button_Switch_Keyboard SW_Cherry_MX_2.00u_PCB 의 ±11.9),
# 3u 이상은 swillkb kb_builder (lib/builder.py stabs 표) 값, 6u = 3.75" (±47.625), 6.25u = 100 mm (±50, KiCad
# SW_Cherry_MX_6.25u_PCB 와 같음). 표에 없는 길이(3.5u 등)는 그보다 짧은 가장 가까운 칸을 쓴다 (비표준 — 실물 확인).
STAB_SPACING = ((2.0, 11.938), (3.0, 19.05), (4.0, 28.575), (4.5, 34.671), (5.5, 42.8625), (6.0, 47.625), (6.25, 50.0),
                (6.5, 52.38), (7.0, 57.15), (8.0, 66.675))


def stab_of(key, sw_fp):
    """키에 들어갈 스태빌라이저 {spacing, vertical, label} 또는 None. 2u 이상만, 세로로 긴 키(h ≥ 2, h > w)는 90° 돌린 스탭.
    Choc 는 로우 프로파일 스탭 PCB 구멍 표준이 없어 만들지 않는다 (None)."""
    w, h = float(key.get("w", 1.0)), float(key.get("h", 1.0))
    vertical = h > w
    L = h if vertical else w
    if L < 2.0 - 1e-6 or not sw_fp.startswith("mx"):
        return None
    lo, sp = max((e for e in STAB_SPACING if e[0] <= L + 1e-6), key=lambda e: e[0])
    return dict(spacing=sp, vertical=vertical, label=f"{lo:g}u")


# ---------------------------------------------------------------- 키 배치


def layout_keys(lay):
    """키 목록 [{x, y, rot, w, h, row, col, diode}]. 순서 = 본체(행 우선) 다음 엄지. keys 를 주면 그대로 쓴다.
    x, y = 키 중심(mm), w, h = 키캡 크기 (키 단위 u, 기본 1 — KLE 처럼 1.5u·2u·세로 2u). 스위치는 늘 키 중심에."""
    def size(k):
        w, h = float(k.get("w", 1.0)), float(k.get("h", 1.0))
        if not (0.25 <= w <= 10 and 0.25 <= h <= 10):
            raise ValueError(f"키 크기 w={w}, h={h}: 0.25 ~ 10 (키 단위 u)")
        return dict(w=w, h=h)

    if "keys" in lay:
        return [dict(x=k["x"], y=k["y"], rot=k.get("rot", 0.0), **size(k), row=k.get("row"), col=k.get("col"),
                     diode=k.get("diode"), swap=k.get("swap", False), **{f: str(k[f]) for f in LABELS if k.get(f)})
                for k in lay["keys"]]
    ux, uy = unit_xy(lay)
    stagger = lay["column_stagger"]
    keys = [dict(x=c * ux, y=r * uy + stagger[c], rot=0.0, w=1.0, h=1.0, row=r, col=c, diode=None)
            for r in range(lay["rows"]) for c in range(len(stagger))]
    for i, t in enumerate(lay.get("thumbs", [])):        # 엄지는 w·h 도 받는다 (1.5u 엄지 등)
        row, col = t.get("matrix", (lay["rows"], i))
        keys.append(dict(x=t["x"], y=t["y"], rot=t.get("rot", 0.0), **size(t), row=row, col=col, diode=None))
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

    for s in [s for s in signals if s.get("want") and not reversible]:     # 하드웨어 핀 지정 (Pro Micro I2C = D1/D0)
        n = next((n for n in free if n not in used and fn[n]["F"] == s["want"]), None)
        if n is not None:
            tgt[n]["F"] = s["net"]
            funcs[s["net"]] = {"F": s["want"]}
            used.add(n)
            s["placed"] = True

    for s in [s for s in signals if s.get("same") and not s.get("placed")]:
        n = next((n for n in same_free if n not in used), None)
        if n is not None:
            for sd in sides:
                tgt[n][sd] = s["net"]
            funcs[s["net"]] = {sd: fn[n][sd] for sd in sides}
            used.add(n)
            continue
        a, b = next(((a, b) for a, b in sorted(singles, key=single_key) if a not in used), (None, None))
        if a is None:
            raise ValueError(f"{s['net']}: 양손 같은 GPIO 자리가 없음 — 리버서블에서 양손 같은 핀이 필요한 신호(TRRS DATA, "
                             f"OLED SDA·SCL)가 이 MCU 의 점퍼 자리보다 많다. board.reversible = false 로 하거나 OLED/TRRS 중 하나를 빼세요")
        take_single(s, a, b)

    rest_sig = [s for s in signals if not s.get("same") and not s.get("placed")]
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


def keepout(k, i):
    """route.keepout 항목 하나 → {poly, layers, tracks, vias, pour}. rect = [x0, y0, x1, y1] 또는 poly = [[x, y], ...] (mm)."""
    where = f"route.keepout[{i}]"
    if not isinstance(k, dict) or ("rect" in k) == ("poly" in k):
        raise ValueError(f"{where}: rect = [x0, y0, x1, y1] 또는 poly = [[x, y], ...] 중 하나")
    try:
        if "rect" in k:
            x0, y0, x1, y1 = (float(v) for v in k["rect"])
            if x1 - x0 < 0.5 or y1 - y0 < 0.5:
                raise ValueError
            poly = [[x0, y0], [x1, y0], [x1, y1], [x0, y1]]
        else:
            poly = [[float(x), float(y)] for x, y in k["poly"]]
            if len(poly) < 3:
                raise ValueError
    except (TypeError, ValueError):
        raise ValueError(f"{where}: rect 는 x0 < x1, y0 < y1 (0.5 mm 이상), poly 는 점 3개 이상") from None
    layers = k.get("layers", "both")
    if layers not in ("F", "B", "both"):
        raise ValueError(f"{where}.layers = {layers!r}: \"F\", \"B\", \"both\"")
    out = dict(poly=poly, layers=layers, tracks=bool(k.get("tracks", True)), vias=bool(k.get("vias", True)),
               pour=bool(k.get("pour", True)))
    if not (out["tracks"] or out["vias"] or out["pour"]):
        raise ValueError(f"{where}: tracks·vias·pour 가 모두 false 면 막는 게 없음")
    return out


# ---------------------------------------------------------------- 모델
def build(cfg):
    cfg = copy.deepcopy(cfg)          # 호출한 쪽 설정은 건드리지 않는다 (엔코더 자동 매트릭스 자리 등)
    if not re.match(r"^[A-Za-z][\w-]{0,40}$", str(cfg.get("name", ""))):
        raise ValueError(f"보드 이름 {cfg.get('name')!r}: 영문으로 시작, 영문·숫자·_·- 만 (파일 이름·펌웨어 이름에 씀)")
    lay, brd, wiring = cfg["layout"], cfg.get("board", {}), cfg.get("wiring", {})
    lib = cfg["name"]
    reversible = brd.get("reversible", True)
    if brd.get("split") not in (None, "mirror", "none"):
        raise ValueError(f"board.split = {brd.get('split')!r}: \"mirror\" (오른손 PCB = 왼손 거울) 또는 \"none\"")
    sw_fp = cfg.get("switch", {}).get("footprint", "mx_hotswap_reversible")
    route = cfg.get("route", {})
    pw = route.get("power_width")
    if pw is not None and not (isinstance(pw, (int, float)) and 0.2 <= pw <= 2.0):
        raise ValueError(f"route.power_width = {pw!r}: 전원 트랙 폭 mm, 0.2 ~ 2.0 (기본 0.4, 0.25 면 신호와 같은 폭)")
    route = dict(route, keepout=[keepout(k, i) for i, k in enumerate(route.get("keepout", []))])
    if not isinstance(route.get("prefer", {}), dict):
        raise ValueError("route.prefer: { \"넷 패턴\" = \"F\" | \"B\" } 표 (예: prefer = { \"COL*\" = \"B\", \"ROW*\" = \"F\" })")
    for pat, side in route.get("prefer", {}).items():
        if side not in ("F", "B"):
            raise ValueError(f"route.prefer.{pat} = {side!r}: \"F\" (앞면) 또는 \"B\" (뒷면)")
    if sw_fp not in SWITCHES:
        raise ValueError(f"switch.footprint: {sw_fp} (가능: {SWITCHES})")
    if "unit" not in lay and sw_fp.startswith("choc"):     # Choc 는 키 간격 18 × 17 mm 가 기본 (MX 19.05)
        lay["unit"] = list(CHOC_UNIT)
    keys = layout_keys(lay)
    mode = wiring.get("mode", "direct")
    pt = cfg.get("parts", {})

    mc = cfg["mcu"]
    if mc.get("preset") not in PRESETS:
        raise ValueError(f"알 수 없는 MCU 프리셋 {mc.get('preset')!r} (가능: {', '.join(sorted(PRESETS))})")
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
        # 뒷면(뒤집은) 풋프린트: KiCad 의 좌우 뒤집기는 y 를 뒤집으므로 위치 = 회전(x거울(로컬), 각도 + 180°)
        dx, dy = rotate(*pad_local(num), mrot + 180 if mback else mrot)
        return (mx + dx, my + dy)

    parts = []

    def part(**kw):
        kw.setdefault("rot", 0.0)
        kw.setdefault("back", False)
        kw.setdefault("ref_offset", None)
        kw.setdefault("ref_hidden", False)
        parts.append(kw)
        return kw

    signals = []
    if mode == "direct":
        for k, key in enumerate(keys):
            signals.append(dict(net=f"K{k}", at=(key["x"], key["y"])))
    elif mode == "matrix":
        if any(k.get("row") is None or k.get("col") is None for k in keys):
            raise ValueError("매트릭스 배선인데 행·열이 없는 키가 있음 (layout.keys 의 row·col)")
        dup = [rc for rc, n in Counter((k["row"], k["col"]) for k in keys).items() if n > 1]
        if dup:
            raise ValueError(f"매트릭스에서 같은 행·열을 쓰는 키가 있음 {dup[:4]} — 두 키가 같은 스위치처럼 읽힘 "
                             "(layout.keys 의 row·col 을 키마다 다르게)")
        for e in encoders(pt):       # 매트릭스 위치가 없는 엔코더 누름: 마지막 행의 빈 열 (없으면 새 열)
            if "matrix" not in e:
                lr = max(k["row"] for k in keys)
                taken = {k["col"] for k in keys if k["row"] == lr} | {tuple(x["matrix"])[1] for x in encoders(pt)
                                                                         if "matrix" in x and x["matrix"][0] == lr}
                allc = sorted({k["col"] for k in keys})
                e["matrix"] = [lr, next((c for c in allc if c not in taken), max(allc) + 1)]
        enc_rc = [tuple(e["matrix"]) for e in encoders(pt) if "matrix" in e]
        rows = sorted({k["row"] for k in keys} | {r for r, _ in enc_rc})
        cols = sorted({k["col"] for k in keys} | {c for _, c in enc_rc})
        for kind, vals, attr in (("ROW", rows, "row"), ("COL", cols, "col")):
            for v in vals:
                ks = [k for k in keys if k[attr] == v] or [dict(x=e["at"][0], y=e["at"][1]) for e in encoders(pt)]
                signals.append(dict(net=f"{kind}{v}", at=(sum(k["x"] for k in ks) / len(ks), sum(k["y"] for k in ks) / len(ks))))
    else:
        raise ValueError(mode)

    # 로터리 엔코더 (EC11): A·B 는 GPIO (양손 달라도 됨), C = GND. 누름 스위치는 매트릭스 [행, 열] 이면 다이오드로, 아니면 GPIO
    for i, e in enumerate(encoders(pt)):
        signals.append(dict(net=f"ENC{i}_A", at=tuple(e["at"])))
        signals.append(dict(net=f"ENC{i}_B", at=tuple(e["at"])))
        if "matrix" not in e or mode != "matrix":
            signals.append(dict(net=f"ENC{i}_S", at=tuple(e["at"])))
    # OLED (I2C 4핀): SCL·SDA 는 양손 같은 GPIO 여야 (리버서블이면 점퍼). 단면 Pro Micro 는 하드웨어 I2C 핀(D0/D1)
    if "oled" in pt:
        i2c = p.get("i2c", {})
        if reversible and i2c:      # 하드웨어 I2C 핀이 정해진 MCU(ATmega)는 리버서블에서 양손 같은 핀으로 못 맞춤
            raise ValueError(f"{mc['preset']} 의 I2C 는 {i2c.get('sda')}/{i2c.get('scl')} 고정이라 리버서블 보드에서 OLED 를 "
                             f"쓸 수 없음 — board.reversible = false 로 하거나 RP2040 계열 MCU 를 쓰세요")
        for net in ("SDA", "SCL"):
            signals.insert(0, dict(net=net, at=tuple(pt["oled"]["at"]), same=reversible, want=i2c.get(net.lower())))

    roles = {"gnd"}
    if "reset" in pt:
        roles.add("rst")
    if "battery" in pt:
        roles.add("bat")
    if "trrs" in pt or "oled" in pt or cfg.get("rgb", {}).get("per_key"):
        roles.add("vcc")
    if cfg.get("rgb", {}).get("per_key"):      # LED 체인 데이터 (양손 같은 핀: 펌웨어가 한 핀만 씀)
        signals.insert(0, dict(net="RGB", at=(keys[0]["x"], keys[0]["y"]), same=reversible))
    if "trrs" in pt:
        signals.insert(0, dict(net="DATA", at=tuple(pt["trrs"]["at"]), same=True))
    for r in roles:
        if not p.get(r):
            raise ValueError(f"{mc['preset']} 에는 {r} 핀이 없음 (parts 에서 빼 주세요)")

    rgb = cfg.get("rgb", {}).get("per_key", False)
    if rgb:                   # 키마다 LED 가 LED 창(키 아래 5.08)을 쓰므로 다이오드는 오른쪽 아래 SMD 로
        wiring = dict(wiring)
        wiring.setdefault("diode_footprint", "sod123")
        wiring.setdefault("diode_offset", [5.9, 6.2] if sw_fp.startswith("mx") else [6.0, -7.0])   # MX: LED 패드와 0.4 mm (5.5 는 붙음)
    stab_skipped = []         # 2u 이상인데 스탭 구멍을 못 만든 키 (Choc)
    doff = wiring.get("diode_offset", [0.0, 5.8] if sw_fp.startswith("mx") else [0.0, -5.6])   # 소켓 반대쪽
    for k, key in enumerate(keys):
        x, y, r = key["x"], key["y"], key["rot"]
        nets = {"1": "GND", "2": f"K{k}"} if mode == "direct" else {"1": f"COL{key['col']}", "2": f"/K{k}"}
        if key.get("swap"):       # 소켓 1·2 핀 역할 바꿈 (가져온 보드: 원본에서 다이오드 쪽 패드 자리 맞춤)
            nets = {"1": nets["2"], "2": nets["1"]}
        sw = part(ref=f"SW{k + 1}", kind="switch", fp=("custom", sw_fp), at=(x, y), rot=r, value="MX" if "mx" in sw_fp else "Choc",
                  nets=nets, ref_offset=rotate(0, 3.0, r), sym=("Switch", "SW_Push"))
        st = stab_of(key, sw_fp)
        if st:                    # 스탭 구멍은 스위치 풋프린트 변형에 넣는다 (회로도·넷 그대로, 키와 함께 회전)
            sw["stab"] = dict(st, reversible=reversible)
        elif max(key.get("w", 1.0), key.get("h", 1.0)) >= 2.0 - 1e-6:
            stab_skipped.append(f"SW{k + 1}")
        if mode == "matrix":
            d = key.get("diode") or {}
            dfp = d.get("fp", wiring.get("diode_footprint", "tht"))      # "tht" = DO-35 (원점 1번 핀) | "sod123" (SMD, 원점 가운데)
            if "x" in d:              # 명시한 다이오드 중심·각도·면
                dr, (cx, cy) = d.get("rot", r), (d["x"], d["y"])
            else:
                ox_, oy_ = rotate(*doff, r)
                dr, (cx, cy) = r, (x + ox_, y + oy_)
            if dfp == "sod123":
                fpd, dat = ("kicad", "Diode_SMD", "D_SOD-123"), (cx, cy)
            else:
                ox, oy = rotate(-DIODE_PITCH / 2, 0, dr)
                fpd, dat = ("kicad", "Diode_THT", "D_DO-35_SOD27_P7.62mm_Horizontal"), (cx + ox, cy + oy)
            part(ref=f"D{k + 1}", kind="diode", fp=fpd, at=dat, rot=dr, back=d.get("back", False), value="1N4148",
                 nets={"1": f"ROW{key['row']}", "2": f"/K{k}"}, ref_hidden=True, sym=("Device", "D"))

    if rgb:                   # 키마다 SK6812MINI-E, 행마다 방향을 바꾸는 뱀 모양 순서로 DOUT → 다음 DIN
        # LED 창: MX 는 아래 5.08 (Cherry MX LED 구멍), Choc 는 소켓 반대편 위쪽 4.7 (확인 필요 — 설정 rgb.offset 으로 바꿈)
        loff = cfg["rgb"].get("offset", [0.0, 5.08] if sw_fp.startswith("mx") else [0.0, -4.7])
        rkey = (lambda k: keys[k]["row"]) if all(k.get("row") is not None for k in keys) else (lambda k: round(keys[k]["y"] / 9.5))
        rows_ = sorted({rkey(k) for k in range(len(keys))})
        order = []
        for i, rr in enumerate(rows_):       # 행 = 매트릭스 행 (없으면 y 반 칸 단위)
            ks = sorted((k for k in range(len(keys)) if rkey(k) == rr), key=lambda k: keys[k]["x"])
            order += ks if i % 2 == 0 else ks[::-1]
        for i, k in enumerate(order):
            key = keys[k]
            dx, dy = rotate(*loff, key["rot"])
            part(ref=f"LED{i + 1}", kind="led", fp=("custom", "sk6812mini_e"), at=(key["x"] + dx, key["y"] + dy),
                 rot=key["rot"], value="SK6812MINI-E",
                 nets={"3": "RGB" if i == 0 else f"LD{i}", "1": f"LD{i + 1}" if i + 1 < len(order) else None,
                       "2": "GND", "4": "VCC"}, ref_hidden=True, sym=("LED", "SK6812MINI"))

    if stab_skipped:
        print(f"경고: Choc 스위치는 스태빌라이저 구멍을 만들지 않음 (로우 프로파일 스탭 PCB 구멍 표준 없음) — "
              f"2u 이상 키 {', '.join(stab_skipped[:8])}{' …' if len(stab_skipped) > 8 else ''}: 플레이트 마운트 스탭을 쓰거나 직접 추가")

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
    if "battery" in pt:           # footprint = "jst_ph" (기본) | "pads" (선 납땜 패드 2개, pitch = 간격)
        bc = pt["battery"]
        bfp = (("custom", "battery_pads") if bc.get("footprint") == "pads"
               else ("kicad", "Connector_JST", "JST_PH_B2B-PH-K_1x02_P2.00mm_Vertical"))
        part(ref="BT1", kind="battery", fp=bfp, pitch=bc.get("pitch", 2.54),
             **opt("battery"), value="BATT", nets={"1": bat_net, "2": "GND"}, ref_offset=bc.get("ref_offset"),
             sym=("Connector_Generic", "Conn_01x02"))
    if "power" in pt:
        if "battery" not in pt:
            raise ValueError("parts.power 는 battery 와 함께")
        pfp = (("kicad", "Button_Switch_SMD", "SW_SPDT_Shouhan_MSK12C02") if pt["power"].get("footprint") == "msk12c02"
               else ("custom", "slide_spdt"))         # footprint = "slide_tht" (기본) | "msk12c02" (SMD)
        part(ref="SW_PWR", kind="power", fp=pfp, **opt("power"), value="POWER",
             nets={"2": "B+", "1": "BAT", "3": None}, ref_offset=pt["power"].get("ref_offset", (0, -2.9)),
             sym=("Switch", "SW_SPDT"))
    for i, e in enumerate(encoders(pt)):
        enets = {"A": f"ENC{i}_A", "B": f"ENC{i}_B", "C": "GND"}
        if "matrix" in e and mode == "matrix":
            r, c = e["matrix"]
            enets.update({"S1": f"COL{c}", "S2": f"KE{i}"})
            if "diode_at" in e:      # 다이오드 중심을 직접 (가져온 보드: 원본 다이오드 자리)
                dr = e.get("diode_rot", 0.0)
                cx, cy = e["diode_at"]
            else:                    # 엔코더 기준 오프셋 (기본: 엔코더 위쪽 12 mm)
                dr = e.get("rot", 0.0)
                dx, dy = rotate(*e.get("diode", [0.0, -12.0]), dr)
                cx, cy = e["at"][0] + dx, e["at"][1] + dy
            if e.get("diode_fp", wiring.get("diode_footprint", "tht")) == "sod123":
                dfpe, dat = ("kicad", "Diode_SMD", "D_SOD-123"), (cx, cy)
            else:
                ox, oy = rotate(-DIODE_PITCH / 2, 0, dr)
                dfpe, dat = ("kicad", "Diode_THT", "D_DO-35_SOD27_P7.62mm_Horizontal"), (cx + ox, cy + oy)
            part(ref=f"DE{i + 1}", kind="diode", fp=dfpe, back=e.get("diode_back", False),
                 at=dat, rot=dr, value="1N4148",
                 nets={"1": f"ROW{r}", "2": f"KE{i}"}, ref_hidden=True, sym=("Device", "D"))
        else:
            enets.update({"S1": f"ENC{i}_S", "S2": "GND"})
        part(ref=f"ENC{i + 1}", kind="encoder",
             fp=("custom", "ec11_small") if e.get("footprint") == "ec11_small" else      # MCU 위에 겹쳐 올리는 작은 고정 패드
             ("kicad", "Rotary_Encoder", "RotaryEncoder_Alps_EC11E-Switch_Vertical_H20mm"),
             at=tuple(e["at"]), rot=e.get("rot", 0.0), back=e.get("back", False), value="EC11", nets=enets,
             ref_offset=e.get("ref_offset"), sym=("Device", "RotaryEncoder_Switch"))
    if "oled" in pt:              # 핀 순서 GND, VCC, SCL, SDA (Corne·Sofle·Lily58 OLED 모듈)
        part(ref="J2", kind="oled", fp=("kicad", "Connector_PinHeader_2.54mm", "PinHeader_1x04_P2.54mm_Vertical"),
             **opt("oled"), value="OLED", nets={"1": "GND", "2": "VCC", "3": "SCL", "4": "SDA"},
             ref_offset=pt["oled"].get("ref_offset"), sym=("Connector_Generic", "Conn_01x04"))
    if "trrs" in pt:              # footprint = "pj320a" (기본, PJ-320A) | "mj4pp9" (MJ-4PP-9)
        if pt["trrs"].get("footprint", "pj320a") == "mj4pp9":
            part(ref="J1", kind="trrs", fp=("custom", "mj4pp9"), **opt("trrs"), value="TRRS_MJ-4PP-9",
                 nets={"1": "VCC", "2": "GND", "3": "DATA", "4": None}, ref_offset=pt["trrs"].get("ref_offset"),
                 sym=("Connector_Generic", "Conn_01x04"))
        else:
            part(ref="J1", kind="trrs", fp=("custom", "trrs"), **opt("trrs"), value="TRRS",
                 nets={"S": "VCC", "T": "DATA", "R2": "GND", "R1": None}, ref_offset=pt["trrs"].get("ref_offset"),
                 sym=("Connector_Audio", "AudioJack4"))
    holes = brd.get("holes", [])
    if isinstance(holes, str):       # "auto" = holes.py 가 좌표로 바꿔 넣는다 (바꾸기 전 모델은 구멍 없이)
        if holes != "auto":
            raise ValueError(f'board.holes = {holes!r}: "auto" 또는 [[x, y], ...]')
        holes = []
    for k, h in enumerate(holes):     # [x, y] = M2 (KiCad 풋프린트), [x, y, 지름] = 그 지름의 NPTH 구멍
        if len(h) > 2:
            part(ref=f"H{k + 1}", kind="hole", fp=("custom", "hole"), hole_d=float(h[2]), at=tuple(h[:2]),
                 value=f"Hole_{h[2]}mm", nets={}, sym=("Mechanical", "MountingHole"))
        else:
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
                silk=cfg.get("silk", []), parts_cfg=pt, roles=sorted(roles), switch=sw_fp, route=route)
