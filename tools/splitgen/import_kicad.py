"""기존 KiCad 키보드 PCB → splitgen 설정(TOML). 테스트 데이터(testdata/repos.toml)를 splitgen 입력으로 바꾼다.

가져오는 것: 키 위치·각도(스위치 가운데 구멍), 스위치 종류(MX/Choc), 매트릭스 행·열(다이오드 넷을 따라감) 또는 직결,
MCU 종류·위치·방향(1번 패드로 맞춤)·면, 리셋·TRRS·배터리·전원 스위치 위치, M2 구멍, Edge.Cuts 외곽.
가져오지 않는 것: LED, OLED, 엔코더, 로고 등. 결과는 단면(리버서블 아님) 설정.
같은 파일에 양손이 있으면(패널) MCU 가 가장 왼쪽인 쪽 외곽만 쓴다.

실행: "C:/Program Files/KiCad/10.0/bin/python.exe" import_kicad.py 보드.kicad_pcb -o 설정.toml [--name 이름]
KiCad 5 형식은 KiCad 10 파이썬이 읽다 죽으므로, 먼저 사본을 kicad-cli pcb upgrade 로 올려 둔다 (prepare()).
"""
import argparse
import math
import re
import shutil
import subprocess
import sys
from pathlib import Path

import pcbnew

HERE = Path(__file__).parent
sys.path.insert(0, str(HERE))
from mcu import PRESETS  # noqa: E402
from model import rotate  # noqa: E402

KCLI = r"C:/Program Files/KiCad/10.0/bin/kicad-cli.exe"
FACE_RE = re.compile(r'\(face "[^"]*"\)\s*')
MM = pcbnew.ToMM


def prepare(src, work_dir):
    """사본을 만들어 최신 형식으로 올린다. 반환: 사본 경로.
    글자의 트루타입 글꼴 지정(face "Futura" 등)은 지운다 — 없는 글꼴이면 KiCad가 열 때마다 경고 창을 띄우고,
    가져오기에는 글자 모양이 필요 없다 (KiCad 기본 선 글꼴로 대체)."""
    work_dir.mkdir(parents=True, exist_ok=True)
    dst = work_dir / "board.kicad_pcb"
    dst.write_text(FACE_RE.sub("", src.read_text(encoding="utf-8", errors="replace")), encoding="utf-8")
    subprocess.run([KCLI, "pcb", "upgrade", "--force", str(dst)], capture_output=True)
    dst.write_text(FACE_RE.sub("", dst.read_text(encoding="utf-8")), encoding="utf-8")
    return dst


def xy(v):
    return (MM(v.x), MM(v.y))


def fname(f):
    return f.GetFPID().GetLibItemName().wx_str()


def pads_bbox_center(f, numbered=True):
    ps = [xy(p.GetPosition()) for p in f.Pads() if (p.GetNumber() or not numbered)]
    if not ps:
        return xy(f.GetPosition())
    xs, ys = [p[0] for p in ps], [p[1] for p in ps]
    return ((min(xs) + max(xs)) / 2, (min(ys) + max(ys)) / 2)


def norm90(a):
    """정사각 키 각도: 90° 단위는 같은 모양이므로 [-45, 45) 로."""
    return round(((a + 45) % 90) - 45, 3)


# ---------------------------------------------------------------- 찾기
SKIP_REF = re.compile(r"^(L|LED|H|TH|REF|G|MB|BT|Logo|J)\d*", re.I)
SKIP_NAME = re.compile(r"hole|mount|led|logo|spacer|lego|puck|mouse", re.I)


def find_switches(board):
    """[(참조, x, y, 각도, 'mx'|'choc')] — 가운데 NPTH Ø3.3~5.1 이 있는 풋프린트."""
    out = []
    for f in board.GetFootprints():
        if SKIP_NAME.search(fname(f)) or re.match(r"^(LED|L)\d", f.GetReference()):
            continue
        holes = [p for p in f.Pads() if p.GetAttribute() == pcbnew.PAD_ATTRIB_NPTH and 3.3 <= MM(p.GetDrillSizeX()) <= 5.1]
        if not holes or not 1 <= len([p for p in f.Pads() if p.GetNumber()]) <= 14:
            continue
        h = min(holes, key=lambda p: (p.GetPosition() - f.GetPosition()).EuclideanNorm())
        d = MM(h.GetDrillSizeX())
        kind = "choc" if d < 3.7 or "choc" in fname(f).lower() and d < 4.5 else "mx"
        x, y = xy(h.GetPosition())
        if any(abs(x - o[1]) < 1 and abs(y - o[2]) < 1 for o in out):   # 같은 자리 겹친 풋프린트(엔코더 겸용 등)
            continue
        hotswap = any(p.GetAttribute() == pcbnew.PAD_ATTRIB_NPTH and 2.9 <= MM(p.GetDrillSizeX()) <= 3.1 for p in f.Pads())             or any(p.GetAttribute() == pcbnew.PAD_ATTRIB_SMD for p in f.Pads()) or "hotswap" in fname(f).lower()
        out.append((f.GetReference(), x, y, norm90(f.GetOrientationDegrees()), kind + ("" if hotswap else "_solder")))
    return out


CHIP_RE = re.compile(r"^(QFN|LQFP|TQFP|QFP|BGA|UFQFPN|aQFN)", re.I)    # 칩 직접 실장 → 모듈 아님
MCU_RE = re.compile(r"pro.?micro|promicro|nice.?nano|xiao|pico|rp2040|blackpill|elite|helios|supermini", re.I)


def find_mcus(board):
    return [f for f in board.GetFootprints()
            if MCU_RE.search(fname(f) + " " + f.GetValue()) and len([p for p in f.Pads() if p.GetNumber()]) >= 14
            and not CHIP_RE.search(fname(f))]


def has_battery(board):
    return any(re.search(r"bat|battery", fname(f) + f.GetReference(), re.I) and not re.search(r"led", fname(f), re.I)
               for f in board.GetFootprints())


def pick_preset(f, battery):
    n = (fname(f) + " " + f.GetValue()).lower()
    if "xiao" in n:
        return "xiao_ble" if battery or "ble" in n or "nrf" in n else "xiao_rp2040"
    if "blackpill" in n:
        return "blackpill"
    if "zero" in n:
        return "rp2040_zero"
    if "pico" in n:
        return "pico"
    if "rp2040" in n or "elite" in n or "helios" in n:
        return "rp2040_pro_micro"
    return "supermini_nrf52840" if battery or "nice" in n or "nrf" in n else "pro_micro"


def fit_mcu(f, preset):
    """프리셋 1번·마지막 패드 위치로 중심·각도·앞뒤를 맞춘다. 반환 (x, y, rot, back, 오차 mm)."""
    p = PRESETS[preset]
    pads = {}
    for q in f.Pads():
        if q.GetNumber():
            pads.setdefault(q.GetNumber(), []).append(xy(q.GetPosition()))
    cx, cy = pads_bbox_center(f)
    best = None
    ref = [(num, x, y) for num, x, y, _ in p["pads"] if num in pads][:6]
    if not ref:
        return (cx, cy, 0.0, False, 99.0)
    for rot in (0, 90, 180, -90):
        for back in (False, True):
            err = 0.0
            for num, x, y in ref:
                dx, dy = rotate(-x if back else x, y, rot)
                err += min(math.hypot(cx + dx - ax, cy + dy - ay) for ax, ay in pads[num])
            err /= len(ref)
            if best is None or err < best[4]:
                best = (cx, cy, float(rot), back, err)
    return best


def find_part(board, name_re, ref_re=None):
    for f in board.GetFootprints():
        if re.search(name_re, fname(f), re.I) or (ref_re and re.match(ref_re, f.GetReference(), re.I)):
            return f
    return None


def outline_polys(board):
    ps = pcbnew.SHAPE_POLY_SET()
    board.GetBoardPolygonOutlines(ps, True)
    out = []
    for i in range(ps.OutlineCount()):
        ch = ps.Outline(i)
        out.append([(MM(ch.CPoint(k).x), MM(ch.CPoint(k).y)) for k in range(ch.PointCount())])
    return out


def inside(pt, poly):
    x, y = pt
    c = False
    for (xa, ya), (xb, yb) in zip(poly, poly[1:] + poly[:1]):
        if (ya > y) != (yb > y) and x < xa + (y - ya) * (xb - xa) / (yb - ya):
            c = not c
    return c


# ---------------------------------------------------------------- 매트릭스
def net_union(board):
    """점퍼(JP*, Jumper/SolderJumper)로 이어지는 넷을 하나로 본다 (리버서블 MCU 점퍼, 이중 풋프린트)."""
    parent = {}

    def find(a):
        parent.setdefault(a, a)
        while parent[a] != a:
            parent[a] = parent[parent[a]]
            a = parent[a]
        return a

    for f in board.GetFootprints():
        if (re.match(r"^JP", f.GetReference()) or re.search(r"jumper", fname(f), re.I)) and                 len([p for p in f.Pads() if p.GetNumber()]) <= 3 and not MCU_RE.search(fname(f)):
            ns = {p.GetNetname() for p in f.Pads() if p.GetNetname() and not p.GetNetname().startswith("unconnected")}
            ns = sorted(ns)
            for a in ns[1:]:
                parent[find(a)] = find(ns[0])
    return find


def wiring_of(board, switches, mcu, find):
    """키별 (row, col) 또는 직결. 반환 (mode, {참조: (row, col)}, 메모)."""
    fps = {f.GetReference(): f for f in board.GetFootprints()}
    mcu_nets = {find(p.GetNetname()) for p in mcu.Pads() if p.GetNetname()}
    diodes = [f for f in board.GetFootprints() if re.match(r"^D\w*\d", f.GetReference()) and
              not re.search(r"led", fname(f), re.I)]
    dnets = []
    for d in diodes:
        ns = {find(p.GetNetname()) for p in d.Pads() if p.GetNetname() and not p.GetNetname().startswith("unconnected")}
        if len(ns) == 2:
            dnets.append(ns)
    gnd = {find(n) for n in ("GND", "gnd", "/GND", "GNDA")}
    rc, direct, miss = {}, 0, []
    for ref, *_ in switches:
        ns = {find(p.GetNetname()) for p in fps[ref].Pads() if p.GetNumber() and p.GetNetname()
              and not p.GetNetname().startswith("unconnected")}
        to_mcu = [n for n in ns if n in mcu_nets and n not in gnd]
        others = [n for n in ns if n not in mcu_nets]
        if len(to_mcu) == 1 and ns & gnd:
            direct += 1
            rc[ref] = (None, to_mcu[0])
            continue
        row = None
        for o in others:
            for dn in dnets:
                if o in dn:
                    other = next(iter(dn - {o}))
                    if other in mcu_nets:
                        row = other
        if row and to_mcu:
            rc[ref] = (row, to_mcu[0])
        else:
            miss.append(ref)
    mode = "direct" if direct > len(rc) / 2 else "matrix"
    return mode, rc, miss


# ---------------------------------------------------------------- 설정
def toml_value(v):
    if isinstance(v, bool):
        return "true" if v else "false"
    if isinstance(v, str):
        return f'"{v}"'
    if isinstance(v, float):
        return f"{v:.3f}".rstrip("0").rstrip(".") if v != int(v) else f"{v:.1f}"
    if isinstance(v, (list, tuple)):
        return "[" + ", ".join(toml_value(x) for x in v) + "]"
    if isinstance(v, dict):
        return "{ " + ", ".join(f"{k} = {toml_value(x)}" for k, x in v.items()) + " }"
    return repr(v)


def import_board(path, name):
    board = pcbnew.LoadBoard(str(path))
    notes = []
    switches = find_switches(board)
    mcus = find_mcus(board)
    if not mcus:
        raise ValueError("MCU 모듈 없음 (MCU가 기판에 직접 실린 설계는 대상 아님)")
    polys = [p for p in outline_polys(board) if len(p) > 2]
    # 패널(양손 한 파일): MCU 가 가장 왼쪽인 외곽 안의 키만
    mcu = min(mcus, key=lambda f: MM(f.GetPosition().x))
    poly = None
    if polys:
        mc = pads_bbox_center(mcu)
        cand = [p for p in polys if inside(mc, p)] or polys
        poly = max(cand, key=lambda p: sum(inside((s[1], s[2]), p) for s in switches))
        if len(polys) > 1:
            n0 = len(switches)
            switches = [s for s in switches if inside((s[1], s[2]), poly)]
            notes.append(f"외곽 {len(polys)}개 중 MCU 쪽 하나 (키 {n0} → {len(switches)})")
    others = [f for f in mcus if f is not mcu and inside(pads_bbox_center(f), poly or [])] if poly else []
    if others:
        notes.append(f"같은 외곽에 MCU 풋프린트 {len(others) + 1}개 (리버서블 이중 배치로 보고 하나만)")
    battery = has_battery(board)
    preset = pick_preset(mcu, battery)
    mx, my, mrot, mback, err = fit_mcu(mcu, preset)
    if err > 1.0:
        notes.append(f"MCU 핀 맞춤 오차 {err:.1f} mm (핀 번호 체계가 달라 방향은 추정)")
    find = net_union(board)
    mode, rc, miss = wiring_of(board, switches, mcu, find)
    if miss:
        notes.append(f"행·열을 못 찾은 키 {len(miss)}개 → 빼고 만듦: {', '.join(miss[:6])}")
    keys_src = [s for s in switches if s[0] in rc]
    if not keys_src:
        raise ValueError("키를 MCU 까지 따라가지 못함")

    ox = min(s[1] for s in keys_src)
    oy = min(s[2] for s in keys_src)
    T = lambda x, y: (round(x - ox, 3), round(y - oy, 3))
    rows = sorted({rc[s[0]][0] for s in keys_src if rc[s[0]][0]})
    cols = sorted({rc[s[0]][1] for s in keys_src})
    kinds = {s[4] for s in keys_src}
    base = "choc" if {k.split("_")[0] for k in kinds} == {"choc"} else "mx"
    solder = all(k.endswith("_solder") for k in kinds)
    sw = f"{base}_{'solder' if solder else 'hotswap'}_reversible"
    if len({k.split("_")[0] for k in kinds}) > 1:
        notes.append("MX·Choc 섞임 → MX")
    keys = []
    for ref, x, y, r, _ in sorted(keys_src, key=lambda s: (round(s[2] / 4), s[1])):
        row, col = rc[ref]
        k = {"x": T(x, y)[0], "y": T(x, y)[1], "rot": float(r)}
        if mode == "matrix":
            k["row"] = rows.index(row) if row in rows else 0
            k["col"] = cols.index(col)
        keys.append(k)

    def part_at(f, extra=None):
        c = pads_bbox_center(f)
        d = dict(at=list(T(*c)), rot=float(round(f.GetOrientationDegrees())))
        d.update(extra or {})
        return d

    parts = {}
    rst = find_part(board, r"reset|B3U|SKHL|TS-1088|SW_PUSH|ResetSW|TS-1187", r"^(RST|RSW|SW_?RST|RESET)")
    if rst and PRESETS[preset]["rst"] and inside(pads_bbox_center(rst), poly or [pads_bbox_center(rst)]):
        parts["reset"] = part_at(rst, {"footprint": "b3u"})
    if PRESETS[preset]["wireless"] and battery:
        bat = find_part(board, r"battery|JST|BatteryPad", r"^(BT|BAT|B\+)")
        if bat:
            parts["battery"] = part_at(bat)
        pwr = find_part(board, r"SPDT|MSK12|SS12|power", r"^(PWR|PSW|POWER|SW_?PWR)")
        if pwr and "battery" in parts:
            parts["power"] = part_at(pwr)
    elif not PRESETS[preset]["wireless"]:
        trrs = find_part(board, r"TRRS|PJ-?320|MJ-4PP|AudioJack", r"^(TRRS)")
        if trrs and inside(pads_bbox_center(trrs), poly or [pads_bbox_center(trrs)]):
            c = pads_bbox_center(trrs)
            r = float(round(trrs.GetOrientationDegrees()))
            dx, dy = rotate(0, 7.25, r)          # 우리 TRRS 풋프린트 핀 중심이 원점에서 +7.25
            parts["trrs"] = {"at": list(T(c[0] - dx, c[1] - dy)), "rot": r}
        else:
            notes.append("유선인데 TRRS 잭 없음 (RJ45 등) → 양손 연결 없이")

    holes = []
    for f in board.GetFootprints():
        if re.search(r"hole|M2|spacer|lego", fname(f), re.I) and len([p for p in f.Pads() if p.GetNumber()]) <= 1:
            hs = [p for p in f.Pads() if 2.0 <= MM(p.GetDrillSizeX()) <= 3.5]
            if hs:
                c = xy(hs[0].GetPosition())
                if not poly or inside(c, poly):
                    holes.append(list(T(*c)))

    lines = [f"# {path.name} 에서 import_kicad.py 로 가져옴", f'name = "{name}"', 'version = "import"', ""]
    lines += [f"# {n}" for n in notes] + ([""] if notes else [])
    lines += ["[layout]", "keys = ["] + [f"  {toml_value(k)}," for k in keys] + ["]", ""]
    lines += ["[switch]", f'footprint = "{sw}"', "", "[wiring]", f'mode = "{mode}"', ""]
    lines += ["[mcu]", f'preset = "{preset}"', f"at = {toml_value(list(T(mx, my)))}", f"rotation = {mrot:.1f}",
              f"back = {toml_value(mback)}", "", "[parts]"]
    lines += [f"{k} = {toml_value(v)}" for k, v in parts.items()] + [""]
    lines += ["[board]", "reversible = false", f"holes = {toml_value(holes)}"]
    if poly:
        pts = [list(T(x, y)) for x, y in poly]
        lines += ["outline = ["] + [f"  {toml_value(p)}," for p in pts] + ["]"]
    summary = dict(keys=len(keys), mode=mode, rows=len(rows), cols=len(cols), preset=preset, switch=sw.replace("_reversible", ""),
                   parts=sorted(parts), holes=len(holes), notes=notes, mcu_err=round(err, 2))
    return "\n".join(lines) + "\n", summary


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("pcb")
    ap.add_argument("-o", "--out", required=True)
    ap.add_argument("--name", default="imported")
    a = ap.parse_args()
    text, summary = import_board(Path(a.pcb), a.name)
    Path(a.out).write_text(text, encoding="utf-8")
    print(summary)


if __name__ == "__main__":
    main()
