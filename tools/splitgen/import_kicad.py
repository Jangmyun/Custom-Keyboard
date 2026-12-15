"""기존 KiCad 키보드 PCB → splitgen 설정(TOML). 테스트 데이터(testdata/repos.toml)를 splitgen 입력으로 바꾼다.

가져오는 것: 키 위치·각도(스위치 가운데 구멍), 스위치 종류(MX/Choc), 매트릭스 행·열(다이오드 넷을 따라감) 또는 직결,
MCU 종류·위치·방향(1번 패드로 맞춤)·면, 리셋·TRRS·배터리·전원 스위치 위치, M2 구멍, Edge.Cuts 외곽.
가져오지 않는 것: LED, OLED, 엔코더, 로고 등. 결과는 단면(리버서블 아님) 설정.
같은 파일에 양손이 있으면(패널) MCU 가 가장 왼쪽인 쪽 외곽만 쓴다.

실행: "C:/Program Files/KiCad/10.0/bin/python.exe" import_kicad.py 보드.kicad_pcb -o 설정.toml [--name 이름]
KiCad 5 형식은 KiCad 10 파이썬이 읽다 죽으므로, 먼저 사본을 kicad-cli pcb upgrade 로 올려 둔다 (prepare()).
"""
import tomlw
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
SKIP_NAME = re.compile(r"hole|mount|led|logo|spacer|lego|puck|mouse|SPDT|MSK1|SS12|slide|EC11|encoder|rotary", re.I)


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
        hotswap = any(p.GetAttribute() == pcbnew.PAD_ATTRIB_NPTH and 2.9 <= MM(p.GetDrillSizeX()) <= 3.1 for p in f.Pads())             or any(p.GetAttribute() == pcbnew.PAD_ATTRIB_SMD and max(MM(p.GetSizeX()), MM(p.GetSizeY())) >= 2.0 for p in f.Pads()) or "hotswap" in fname(f).lower()
        # ↑ 소켓 SMD 패드는 2 mm 이상 (Cantor MX+Choc v2 납땜 겸용처럼 1.5 mm 보조 SMD 패드만 있으면 납땜식)
        smd_layers = {("F" if p.IsOnLayer(pcbnew.F_Cu) else "B") for p in f.Pads() if p.GetAttribute() == pcbnew.PAD_ATTRIB_SMD}
        rev = len(smd_layers) == 2 or "revers" in fname(f).lower()       # 소켓 패드가 양면 → 리버서블 소켓
        # 식별자 = 참조번호@UUID: 참조번호가 겹치는 보드가 있다 (chocofi: 키 SW2 와 전원 스위치 SW2)
        out.append((f"{f.GetReference()}@{f.m_Uuid.AsString()}", x, y, norm90(f.GetOrientationDegrees()),
                    kind + ("" if hotswap else "_solder") + ("_rev" if rev and hotswap else "")))
    return out


# 우리 스위치 풋프린트의 소켓 SMD 패드 (풋프린트 기준, 0°) — 원본 소켓 패드와 맞춰 키 각도의 180°·90° 를 고른다
SOCKET_PINS = {    # 소켓 SMD 패드 번호별 위치 (어느 핀이 다이오드 쪽인지 원본과 맞추려고)
    "mx_hotswap_reversible": [("2", -7.085, -2.54), ("1", 5.95, -5.08), ("1", 7.085, -2.54), ("2", -5.95, -5.08)],
    "mx_hotswap": [("2", -7.085, -2.54), ("1", 5.842, -5.08)],
    "choc_hotswap_reversible": [("1", -3.275, 5.95), ("1", 3.275, 5.95), ("2", 8.275, 3.75), ("2", -8.275, 3.75)],
    "choc_hotswap": [("1", 3.275, 5.95), ("2", -8.275, 3.75)],
}
SOCKET_PADS = {     # 맞춤용 위치만: 소켓 SMD 패드 (SOCKET_PINS 에서) + 납땜 핀
    **{k: [(x, y) for _, x, y in v] for k, v in SOCKET_PINS.items()},
    "mx_solder_reversible": [(-3.81, -2.54), (2.54, -5.08), (3.81, -2.54), (-2.54, -5.08)],     # 납땜 핀 (THT)
    "choc_solder_reversible": [(0, -5.9), (5.0, -3.8), (-5.0, -3.8)],
}


def socket_rotation(f, cx, cy, r, sw):
    """원본 소켓 SMD 패드에 우리 소켓 패드가 가장 잘 겹치는 각도 (r + 0/90/180/270). 소켓이 없으면 r 그대로.
    반환 (각도, 평균 오차 mm)."""
    if "_solder" in sw and sw in SOCKET_PADS:     # 납땜식: r + 0/180/90/270° 중 원본 핀 구멍에 가장 잘 맞는 쪽 (차이 0.05 mm 미만이면 앞 후보)
        holes = [xy(p.GetPosition()) for p in f.Pads() if p.GetAttribute() == pcbnew.PAD_ATTRIB_PTH and p.GetNumber()]
        if not holes:
            return r, None
        best = None
        for rot in (((r + 90 * k + 180) % 360) - 180 for k in (0, 2, 1, 3)):   # 180° 돌린 키·세로 1.5u 키 (각도는 90° 단위로 정규화돼 있음)
            ours = [(cx + dx, cy + dy) for dx, dy in (rotate(x, y, rot) for x, y in SOCKET_PADS[sw])]
            e = min(sum(min(math.dist(o, q) for q in holes) for o in ours) / len(ours),     # 우리 핀 → 원본 구멍 (겸용 원본)
                    sum(min(math.dist(o, q) for q in ours) for o in holes) / len(holes))   # 원본 핀 → 우리 핀 (단면 원본)
            if best is None or e < best[1] - 0.05:
                best = (round(rot, 3), e)
        return best
    # 패드 모양 중심 (사용자 정의 모양 패드는 기준점이 모서리에 있기도 함: Sofle v2 CherryMX_Hotswap)
    orig = [xy(p.GetBoundingBox().Centre()) for p in f.Pads() if p.GetAttribute() == pcbnew.PAD_ATTRIB_SMD and p.GetNumber()]
    if not orig or sw not in SOCKET_PADS:
        return r, None
    best = None
    for k in range(4):
        rot = ((r + 90 * k + 180) % 360) - 180
        ours = [(cx + dx, cy + dy) for dx, dy in (rotate(x, y, rot) for x, y in SOCKET_PADS[sw])]
        err = sum(min(math.dist(o, q) for q in ours) for o in orig) / len(orig)
        if best is None or err < best[1]:
            best = (round(rot, 3), err)
    return best


CHIP_RE = re.compile(r"^(QFN|LQFP|TQFP|QFP|BGA|UFQFPN|aQFN)", re.I)    # 칩 직접 실장 → 모듈 아님
MCU_RE = re.compile(r"pro.?micro|promicro|nice.?nano|xiao|pico|rp2040|blackpill|elite|helios|supermini", re.I)


def find_mcus(board):
    return [f for f in board.GetFootprints()
            if MCU_RE.search(fname(f) + " " + f.GetValue()) and len([p for p in f.Pads() if p.GetNumber()]) >= 14
            and not CHIP_RE.search(fname(f))]


def has_battery(board):
    return any((re.search(r"bat|battery", fname(f) + f.GetReference(), re.I) or re.match(r"^(B\+|BT\d|BAT)", f.GetReference()))
               and not re.search(r"led", fname(f), re.I) for f in board.GetFootprints())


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


def fit_mcu(f, preset, backs=(False, True)):
    """모듈 위치·각도·앞뒤 맞추기. 반환 (x, y, rot, back, 핀 오차 mm).

    각도·앞뒤 후보마다 패드 bbox 중심에서 시작해, 프리셋 헤더 핀 → 가장 가까운 원본 구멍 짝짓기로 평행 이동을
    고친다 (ICP, 원본 풋프린트에 SWD 핀·이중 열 등 다른 패드가 있어도 중심이 쏠리지 않게).
    구멍 위치가 같게 맞는 후보가 여럿이면(2열 헤더는 180° 돌려도 겹침) 핀 번호가 맞는 쪽을 고른다."""
    p = PRESETS[preset]
    pads = {}
    for q in f.Pads():
        if q.GetNumber():
            pads.setdefault(q.GetNumber(), []).append(xy(q.GetPosition()))
    holes = [xy(q.GetPosition()) for q in f.Pads() if q.GetDrillSizeX() > 0] or [xy(q.GetPosition()) for q in f.Pads()]
    hx = max(abs(x) for _, x, _, _ in p["pads"])
    header = [(num, x, y) for num, x, y, _ in p["pads"] if abs(abs(x) - hx) < 0.01]
    cx0, cy0 = pads_bbox_center(f)
    best = None
    fo = f.GetOrientationDegrees()        # 비스듬히 놓인 모듈(Reviung 80° 등)도 원본 각도 + 90° 단위로 후보에
    rots = sorted({round(((r + 180) % 360) - 180, 3) for r in [0, 90, 180, -90] + [fo + k * 90 for k in range(4)]})
    for rot in rots:
        for back in backs:
            loc = [(num, *rotate(-x if back else x, y, rot)) for num, x, y in header]
            cx, cy = cx0, cy0
            for _ in range(6):
                d = [min(((ax - cx - dx, ay - cy - dy) for ax, ay in holes), key=lambda v: v[0] ** 2 + v[1] ** 2)
                     for _, dx, dy in loc]
                cx += sum(v[0] for v in d) / len(d)
                cy += sum(v[1] for v in d) / len(d)
            geo = sum(min(math.hypot(cx + dx - ax, cy + dy - ay) for ax, ay in holes) for _, dx, dy in loc) / len(loc)
            num = [min(math.hypot(cx + dx - ax, cy + dy - ay) for ax, ay in pads[n]) for n, dx, dy in loc if n in pads]
            nerr = sum(num) / len(num) if num else 99.0
            key = (round(geo, 1), nerr)
            if best is None or key < best[0]:
                best = (key, (cx, cy, float(rot), back, geo))
    return best[1]


TRRS_PINS = {"pj320a": [(0, 3.2), (0, 6.2), (0, 10.2), (-4.6, 11.3), (4.6, 11.3)],       # kicad_pcb.fp_trrs (양면)
             "mj4pp9": [(sx * x, y) for x, y in ((2.975, 10.3), (2.975, 6.3), (2.975, 3.3), (1.225, 11.8)) for sx in (-1, 1)]}


def fit_trrs(f, kind="pj320a"):
    """우리 양면 PJ-320A 핀이 원본 잭의 도금 구멍과 겹치도록 위치·각도를 맞춘다 (원본 구멍 → 가장 가까운 우리 핀, ICP).
    반환 (x, y, rot, 평균 오차 mm)."""
    holes = [xy(p.GetPosition()) for p in f.Pads() if p.GetDrillSizeX() > 0 and p.GetAttribute() != pcbnew.PAD_ATTRIB_NPTH]
    if not holes:
        c = pads_bbox_center(f)
        return c[0], c[1], float(round(f.GetOrientationDegrees())), 99.0
    hc = (sum(h[0] for h in holes) / len(holes), sum(h[1] for h in holes) / len(holes))
    fo = f.GetOrientationDegrees()
    best = None
    for rot in sorted({round(((r + 180) % 360) - 180, 3) for r in [0, 90, 180, -90] + [fo + k * 90 for k in range(4)]}):
        loc = [rotate(x, y, rot) for x, y in TRRS_PINS[kind]]
        mx = sum(v[0] for v in loc) / len(loc)
        my = sum(v[1] for v in loc) / len(loc)
        cx, cy = hc[0] - mx, hc[1] - my
        for _ in range(8):
            d = [min(((hx - cx - lx, hy - cy - ly) for lx, ly in loc), key=lambda v: v[0] ** 2 + v[1] ** 2) for hx, hy in holes]
            cx += sum(v[0] for v in d) / len(d)
            cy += sum(v[1] for v in d) / len(d)
        err = sum(min(math.hypot(hx - cx - lx, hy - cy - ly) for lx, ly in loc) for hx, hy in holes) / len(holes)
        if best is None or err < best[3]:
            best = (cx, cy, float(rot), err)
    return best


EC11_PINS = {"A": (0, 0), "B": (0, 5), "C": (0, 2.5), "S1": (14.5, 5), "S2": (14.5, 0)}   # KiCad EC11E 풋프린트
HEADER4 = [(0, 0), (0, 2.54), (0, 5.08), (0, 7.62)]                                         # PinHeader_1x04 세로


MSK12C02_PINS = {"1": (-2.25, -1.95), "2": (0.75, -1.95), "3": (2.25, -1.95)}       # KiCad SW_SPDT_Shouhan_MSK12C02


def fit_named(f, pins, back=None):
    """핀 이름으로 맞추기 (엔코더): 각도 후보·앞뒤마다 이름 같은 핀끼리 평균 이동, 남은 오차가 가장 작은 것.
    반환 (x, y, rot, back, 오차 mm) — 이름 맞는 핀이 3개 미만이면 None."""
    pos = {}
    for q in f.Pads():
        if q.GetNumber() in pins:
            pos.setdefault(q.GetNumber(), xy(q.GetPosition()))
    if len(pos) < 3:
        return None
    fo = f.GetOrientationDegrees()
    best = None
    for rot in sorted({round(((r + 180) % 360) - 180, 3) for r in [0, 90, 180, -90] + [fo + k * 90 for k in range(4)]}):
        for bk in ((False, True) if back is None else (back,)):
            loc = {n: rotate(-x if bk else x, y, rot) for n, (x, y) in pins.items()}
            dx = sum(pos[n][0] - loc[n][0] for n in pos) / len(pos)
            dy = sum(pos[n][1] - loc[n][1] for n in pos) / len(pos)
            err = sum(math.hypot(pos[n][0] - loc[n][0] - dx, pos[n][1] - loc[n][1] - dy) for n in pos) / len(pos)
            if best is None or err < best[4]:
                best = (dx, dy, float(rot), bk, err)
    return best


def fit_pins(f, local):
    """핀 이름 없이 구멍 위치로 맞추기 (OLED 헤더): 원본 도금 구멍 → 가장 가까운 우리 핀 ICP. 반환 (x, y, rot, 오차)."""
    holes = [xy(p.GetPosition()) for p in f.Pads() if p.GetDrillSizeX() > 0 and p.GetAttribute() != pcbnew.PAD_ATTRIB_NPTH]
    if not holes:
        holes = [xy(p.GetPosition()) for p in f.Pads() if p.GetNumber()]
    hc = (sum(h[0] for h in holes) / len(holes), sum(h[1] for h in holes) / len(holes))
    fo = f.GetOrientationDegrees()
    best = None
    for rot in sorted({round(((r + 180) % 360) - 180, 3) for r in [0, 90, 180, -90] + [fo + k * 90 for k in range(4)]}):
        loc = [rotate(x, y, rot) for x, y in local]
        cx = hc[0] - sum(v[0] for v in loc) / len(loc)
        cy = hc[1] - sum(v[1] for v in loc) / len(loc)
        for _ in range(8):
            d = [min(((hx - cx - lx, hy - cy - ly) for lx, ly in loc), key=lambda v: v[0] ** 2 + v[1] ** 2) for hx, hy in holes]
            cx += sum(v[0] for v in d) / len(d)
            cy += sum(v[1] for v in d) / len(d)
        err = sum(min(math.hypot(lx + cx - hx, ly + cy - hy) for hx, hy in holes) for lx, ly in loc) / len(loc)
        if best is None or err < best[3]:
            best = (cx, cy, float(rot), err)
    return best


def diode_nets(board, find):
    """다이오드마다 양쪽 넷 집합 (점퍼로 합친 넷 기준)."""
    out = []
    for d in board.GetFootprints():
        if re.match(r"^D\w*\d", d.GetReference()) and not re.search(r"led", fname(d), re.I):
            ns = {find(p.GetNetname()) for p in d.Pads() if p.GetNetname() and not p.GetNetname().startswith("unconnected")}
            if len(ns) == 2:
                out.append(ns)
    return out


def diode_spec(d, T, row=None, find=None):
    """원본 다이오드 → {x, y, rot, back, fp}: 1번(K)·2번(A) 패드 묶음 중심으로 중심·방향, SMD 패드가 있으면 SOD-123.
    각도: 1번 → 2번 방향 (dx, dy) 일 때 KiCad 각도 = atan2(-dy, dx) — 뒷면이어도 같다 (x 거울 + 180° = y 거울)."""
    # 우리 1번(K) = 행 넷 쪽. 원본이 반대 방향(K 가 스위치 쪽, ROW2COL)이면 번호를 바꿔 '행 쪽 패드' 자리에 우리 1번을 둔다
    n1, n2 = "1", "2"
    if row is not None and find is not None:
        row_pads = {p.GetNumber() for p in d.Pads() if p.GetNetname() and find(p.GetNetname()) == row}
        if row_pads == {"2"}:
            n1, n2 = "2", "1"
    p1 = [xy(p.GetPosition()) for p in d.Pads() if p.GetNumber() == n1]
    p2 = [xy(p.GetPosition()) for p in d.Pads() if p.GetNumber() == n2]
    smd = [p for p in d.Pads() if p.GetAttribute() == pcbnew.PAD_ATTRIB_SMD and p.GetNumber() in ("1", "2")]
    if not p1 or not p2:
        c = pads_bbox_center(d)
        return {"x": T(*c)[0], "y": T(*c)[1], "rot": float(round(d.GetOrientationDegrees())), "fp": "tht"}
    if smd:                   # SMD 패드만으로 (하이브리드 풋프린트의 스루홀 쪽은 버림)
        p1 = [xy(p.GetPosition()) for p in smd if p.GetNumber() == n1] or p1
        p2 = [xy(p.GetPosition()) for p in smd if p.GetNumber() == n2] or p2
    a = (sum(v[0] for v in p1) / len(p1), sum(v[1] for v in p1) / len(p1))
    b = (sum(v[0] for v in p2) / len(p2), sum(v[1] for v in p2) / len(p2))
    cx, cy = T((a[0] + b[0]) / 2, (a[1] + b[1]) / 2)
    rot = round(math.degrees(math.atan2(-(b[1] - a[1]), b[0] - a[0])), 2)
    back = bool(smd) and all(p.IsOnLayer(pcbnew.B_Cu) and not p.IsOnLayer(pcbnew.F_Cu) for p in smd)
    # 원본 핀 간격이 DO-35(7.62 mm) 만큼 넓을 때만 스루홀, 아니면 SOD-123 (좁은 자리에 긴 다이오드를 넣으면 이웃 핀과 겹침)
    span = math.dist(a, b)
    return {"x": cx, "y": cy, "rot": rot, "back": back, "fp": "tht" if span >= 6.0 and not smd else "sod123"}


def find_part(board, name_re, ref_re=None, near=None):
    """이름·참조번호가 맞는 풋프린트. near(x, y) 를 주면 그 점에서 가장 가까운 것 (패널에 양손이 다 있을 때 MCU 쪽 손)."""
    c = [f for f in board.GetFootprints()
         if re.search(name_re, fname(f), re.I) or (ref_re and re.match(ref_re, f.GetReference(), re.I))]
    if not c:
        return None
    if near is None:
        return c[0]
    return min(c, key=lambda f: math.dist(pads_bbox_center(f), near))


def battery_pads(board, near):
    """B+ / B- 를 따로 둔 1핀 배터리 패드(Sweep 등) → (B+ 중심, B- 중심) 가장 가까운 쌍, 없으면 None."""
    plus = [f for f in board.GetFootprints() if re.match(r"^(B|BAT|BATT)\+\w*$", f.GetReference(), re.I)]       # BAT+1 등 번호 붙음
    minus = [f for f in board.GetFootprints() if re.match(r"^((B|BAT|BATT)-|BATGND)\w*$", f.GetReference(), re.I)]
    if not plus or not minus:
        return None
    bp = min(plus, key=lambda f: math.dist(pads_bbox_center(f), near))
    bm = min(minus, key=lambda f: math.dist(pads_bbox_center(f), pads_bbox_center(bp)))
    return pads_bbox_center(bp), pads_bbox_center(bm)


def outline_polys(board):
    ps = pcbnew.SHAPE_POLY_SET()
    board.GetBoardPolygonOutlines(ps, True)
    out = []
    for i in range(ps.OutlineCount()):
        ch = ps.Outline(i)
        out.append([(MM(ch.CPoint(k).x), MM(ch.CPoint(k).y)) for k in range(ch.PointCount())])
    return out


def clip_rect(poly, box, keep_pts=()):
    """다각형을 직사각형 (x0, y0, x1, y1) 과 겹친 부분으로 (KiCad 다각형 불리언 — 오목·홈이 있어도 자기 교차 없음).
    조각이 여럿이면 keep_pts 가 가장 많이 든 조각."""
    U = pcbnew.FromMM
    a, r = pcbnew.SHAPE_POLY_SET(), pcbnew.SHAPE_POLY_SET()
    a.NewOutline()
    for x, y in poly:
        a.Append(U(x), U(y))
    r.NewOutline()
    for x, y in ((box[0], box[1]), (box[2], box[1]), (box[2], box[3]), (box[0], box[3])):
        r.Append(U(x), U(y))
    a.BooleanIntersection(r)
    a.Simplify()
    outs = [[(MM(o.CPoint(k).x), MM(o.CPoint(k).y)) for k in range(o.PointCount())]
            for o in (a.Outline(i) for i in range(a.OutlineCount()))]
    if not outs:
        return poly
    best = max(outs, key=lambda p: sum(inside(q, p) for q in keep_pts))
    return [(round(x, 4), round(y, 4)) for x, y in best]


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


def wiring_of(board, switches, mcu, find, dmap=None):
    """키별 (row, col) 또는 직결. 반환 (mode, {참조: (row, col)}, 메모)."""
    fps = {f"{f.GetReference()}@{f.m_Uuid.AsString()}": f for f in board.GetFootprints()}
    mcu_nets = {find(p.GetNetname()) for p in mcu.Pads() if p.GetNetname()}
    diodes = [f for f in board.GetFootprints() if re.match(r"^D\w*\d", f.GetReference()) and
              not re.search(r"led", fname(f), re.I)]
    dnets, dfps = [], []
    for d in diodes:
        ns = {find(p.GetNetname()) for p in d.Pads() if p.GetNetname() and not p.GetNetname().startswith("unconnected")}
        if len(ns) == 2:
            dnets.append(ns)
            dfps.append(d)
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
            for dn, dfp in zip(dnets, dfps):
                if o in dn:
                    other = next(iter(dn - {o}))
                    if other in mcu_nets:
                        row = other
                        if dmap is not None:          # 이 키의 다이오드 (자리·각도·면을 가져오려고)
                            dmap[ref] = dfp
        if row and to_mcu:
            rc[ref] = (row, to_mcu[0])
        else:
            miss.append(ref)
    mode = "direct" if direct > len(rc) / 2 else "matrix"
    return mode, rc, miss


# ---------------------------------------------------------------- 설정
toml_value = tomlw.value


def looks_reversible(board, mcu, mcus, rev_sockets):
    """원본이 한 PCB 를 뒤집어 양손에 쓰는 설계인지: 소켓이 양면이고, MCU 풋프린트에 점퍼가 들었거나(이름)
    MCU 근처 솔더 점퍼가 4개 이상이거나, 같은 자리에 MCU 풋프린트가 앞·뒤 두 개."""
    if not rev_sockets:
        return False
    nm = fname(mcu).lower()
    if re.search(r"jumper|revers|_ds\b|double", nm):
        return True
    mc = pads_bbox_center(mcu)
    jp = [f for f in board.GetFootprints() if (re.match(r"^JP", f.GetReference()) or re.search(r"jumper", fname(f), re.I))
          and len([p for p in f.Pads() if p.GetNumber()]) <= 3 and math.dist(pads_bbox_center(f), mc) < 30]
    if len(jp) >= 4:
        return True
    return any(f is not mcu and math.dist(pads_bbox_center(f), mc) < 3 for f in mcus)


def import_board(path, name, reversible="auto", _notes=None):
    board = pcbnew.LoadBoard(str(path))
    notes = list(_notes or [])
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
    if mback:                 # 맞춘 각도 r 은 'x 거울 다음 r 회전' 기준. KiCad 뒷면 = 회전(x거울, 각도+180°) → 각도 = r+180°
        mrot = round(((mrot + 360) % 360) - 180, 3)
    if err > 1.0:
        notes.append(f"MCU 핀 맞춤 오차 {err:.1f} mm (핀 번호 체계가 달라 방향은 추정)")
    find = net_union(board)
    dmap = {}
    mode, rc, miss = wiring_of(board, switches, mcu, find, dmap)
    if miss:
        notes.append(f"행·열을 못 찾은 키 {len(miss)}개 → 빼고 만듦: {', '.join(m.split('@')[0] for m in miss[:6])}")
    keys_src = [s for s in switches if s[0] in rc]
    if not keys_src:
        raise ValueError("키를 MCU 까지 따라가지 못함")
    if poly:                  # 양손이 다리(탭)로 붙은 패널 외곽: 키·MCU 둘레만 남긴다 (반대쪽 빈 판까지 만들지 않게)
        mp = [xy(p.GetPosition()) for p in mcu.Pads()]
        xs = [s[1] for s in keys_src] + [x for x, _ in mp]
        ys = [s[2] for s in keys_src] + [y for _, y in mp]
        box = (min(xs) - 15, min(ys) - 15, max(xs) + 15, max(ys) + 15)
        pw = max(x for x, _ in poly) - min(x for x, _ in poly)
        if pw > 1.5 * (box[2] - box[0]):
            n0 = len(poly)
            poly = clip_rect(poly, box, [(k[1], k[2]) for k in keys_src])
            notes.append(f"외곽이 키·MCU 보다 훨씬 넓음 (패널) → 키·MCU 둘레 15 mm 로 자름 (점 {n0} → {len(poly)})")

    ox = min(s[1] for s in keys_src)
    oy = min(s[2] for s in keys_src)
    T = lambda x, y: (round(x - ox, 3), round(y - oy, 3))
    rows = sorted({rc[s[0]][0] for s in keys_src if rc[s[0]][0]})
    cols = sorted({rc[s[0]][1] for s in keys_src})
    kinds = {s[4] for s in keys_src}
    base = "choc" if {k.split("_")[0] for k in kinds} == {"choc"} else "mx"
    solder = all("_solder" in k for k in kinds)
    rev = any(k.endswith("_rev") for k in kinds)
    # 원본 소켓이 단면이면 단면 소켓 (반대 면 패드가 원본 부품·구멍과 부딪히지 않게). 납땜식은 늘 양면(THT)
    sw = f"{base}_solder_reversible" if solder else (f"{base}_hotswap_reversible" if rev else f"{base}_hotswap")
    want_rev = reversible == "on" or (reversible == "auto" and looks_reversible(board, mcu, mcus, rev or solder))
    if want_rev and mback:    # 리버서블은 왼손 = MCU 앞면 → 앞면 후보 중에서 다시 맞춤
        mx, my, mrot, mback, err = fit_mcu(mcu, preset, backs=(False,))
    if len({k.split("_")[0] for k in kinds}) > 1:
        notes.append("MX·Choc 섞임 → MX")
    keys = []
    fpid = {f"{f.GetReference()}@{f.m_Uuid.AsString()}": f for f in board.GetFootprints()}
    serr = []
    for ref, x, y, r, _ in sorted(keys_src, key=lambda s: (round(s[2] / 4), s[1])):
        row, col = rc[ref]
        r, e = socket_rotation(fpid[ref], x, y, r, sw)       # 소켓 방향까지 원본과 같게 (180° 돌린 키 등)
        if e is not None:
            serr.append(e)
        k = {"x": T(x, y)[0], "y": T(x, y)[1], "rot": float(r)}
        if mode == "matrix":
            k["row"] = rows.index(row) if row in rows else 0
            k["col"] = cols.index(col)
            if ref in dmap:
                k["diode"] = diode_spec(dmap[ref], T, row, find)
                # 원본에서 다이오드로 이어진 소켓 패드가 우리 소켓의 1번 자리면 스위치 핀 넷을 바꾼다 (1 = 다이오드 쪽)
                dn = {find(q.GetNetname()) for q in dmap[ref].Pads() if q.GetNetname()} - {row}
                spads = [xy(q.GetPosition()) for q in fpid[ref].Pads() if q.GetAttribute() == pcbnew.PAD_ATTRIB_SMD
                         and q.GetNetname() and find(q.GetNetname()) in dn]
                if spads and sw in SOCKET_PINS:
                    ours = [(num, x + dx, y + dy) for num, px, py in SOCKET_PINS[sw] for dx, dy in [rotate(px, py, r)]]
                    near = [min(ours, key=lambda o: math.dist((o[1], o[2]), s_))[0] for s_ in spads]
                    if near.count("1") > near.count("2"):
                        k["swap"] = True
        keys.append(k)
    if mode == "matrix":      # 같은 (행, 열) 키가 둘 = 듀플렉스 행렬 (다이오드 방향으로 구분, Cheapino 등) → 대상 아님
        dup = len(keys) - len({(k["row"], k["col"]) for k in keys})
        if dup:
            raise ValueError(f"듀플렉스 행렬 (같은 행·열 키 {dup}쌍, 다이오드 방향으로 구분) 은 대상 아님")

    def part_at(f, extra=None):
        c = pads_bbox_center(f)
        d = dict(at=list(T(*c)), rot=float(round(f.GetOrientationDegrees())))
        d.update(extra or {})
        return d

    parts = {}
    mcen = (mx, my)
    rst = find_part(board, r"reset|B3U|SKHL|TS-1088|SW_PUSH|ResetSW|TS-1187", r"^(RST|RSW|SW_?RST|RESET)", mcen)
    if rst and PRESETS[preset]["rst"] and (not poly or inside(pads_bbox_center(rst), poly)):
        parts["reset"] = part_at(rst, {"footprint": "b3u"})
    if PRESETS[preset]["wireless"] and battery:
        bp = battery_pads(board, mcen)
        bat = find_part(board, r"battery|JST|BatteryPad", r"^(BT|BAT|B\+)", mcen)
        if bp:                    # 선 납땜 패드 2개: 1번(+) 을 B+ 에, B- 쪽으로
            (px, py), (qx, qy) = bp
            parts["battery"] = {"at": list(T(px, py)), "rot": round(-math.degrees(math.atan2(qy - py, qx - px)), 1),
                                "footprint": "pads", "pitch": round(math.hypot(qx - px, qy - py), 2)}
        elif bat:
            parts["battery"] = part_at(bat)
        pwr = find_part(board, r"SPDT|MSK12|SS12|power", r"^(PWR|PSW|POWER|SW_?PWR)", mcen)
        if pwr and "battery" in parts:
            if any(p.GetAttribute() == pcbnew.PAD_ATTRIB_SMD for p in pwr.Pads() if p.GetNumber()):
                # SMD 미니 슬라이드(MSK12C02 류): KiCad 풋프린트의 1·2·3 핀을 원본 같은 번호 패드에 맞춘다
                # (원본 풋프린트마다 원점·핀 방향이 달라 자리·각도를 그대로 쓰면 어긋남). 면은 원본 그대로
                fit = fit_named(pwr, MSK12C02_PINS, back=pwr.IsFlipped())
                if fit:
                    px, py, pr, pb, perr = fit
                    if pb:
                        pr = round(((pr + 360) % 360) - 180, 3)          # 뒷면 = 맞춘 각도 + 180°
                    parts["power"] = {"at": list(T(px, py)), "rot": pr, "back": pb, "footprint": "msk12c02"}
                    if perr > 0.5:
                        notes.append(f"전원 스위치 핀 맞춤 오차 {perr:.1f} mm")
                else:
                    parts["power"] = {"at": list(T(*xy(pwr.GetPosition()))), "rot": float(round(pwr.GetOrientationDegrees())),
                                      "back": pwr.IsFlipped(), "footprint": "msk12c02"}
            else:
                parts["power"] = part_at(pwr)
    elif not PRESETS[preset]["wireless"]:
        trrs = find_part(board, r"TRRS|PJ-?320|MJ-4PP|AudioJack", r"^(TRRS)", mcen)
        if trrs and (not poly or inside(pads_bbox_center(trrs), poly)):
            kind = "mj4pp9" if re.search(r"MJ-?4PP", fname(trrs), re.I) else "pj320a"
            x, y, r, err = fit_trrs(trrs, kind)
            parts["trrs"] = {"at": list(T(x, y)), "rot": r, "footprint": kind}
            if err > 0.5:
                notes.append(f"TRRS 핀 맞춤 오차 {err:.1f} mm (다른 잭 모양)")
        else:
            notes.append("유선인데 TRRS 잭 없음 (RJ45 등) → 양손 연결 없이")

    # 로터리 엔코더 (이름 A·B·C·S1·S2 핀) — 누름 스위치 행·열은 키처럼 다이오드를 따라간다
    mcu_nets_all = {find(q.GetNetname()) for q in mcu.Pads() if q.GetNetname()}
    dnets_all = diode_nets(board, find)
    encs, enc_err = [], []
    for f in board.GetFootprints():
        if not re.search(r"EC11|encoder|rotary", fname(f), re.I):
            continue
        c = pads_bbox_center(f)
        if poly and not inside(c, poly):
            continue
        fit = fit_named(f, EC11_PINS)
        if not fit:
            continue
        if any(math.dist(T(*c), (k["x"], k["y"])) < 8 for k in keys):     # 키 자리와 겹침 = 키 또는 엔코더 중 하나 (키를 둔다)
            notes.append(f"엔코더 {f.GetReference()} 는 키 자리와 같은 곳 (둘 중 하나) → 키로 둠")
            continue
        ex, ey, er, eb, ee = fit
        if eb:                # KiCad 뒷면 풋프린트 각도 = r + 180° (MCU 와 같은 이유)
            er = round(((er + 360) % 360) - 180, 3)
        enc_err.append(ee)
        e = {"at": list(T(ex, ey)), "rot": er}
        if eb:
            e["back"] = True
        mp = [q for q in f.Pads() if q.GetNumber().startswith("MP")]
        if mp and max(MM(q.GetDrillSizeX()) for q in mp) < 2.5:     # 작은 고정 패드판 (MCU 위에 겹쳐 올리는 설계)
            e["footprint"] = "ec11_small"
        if mode == "matrix":
            sn = [find(q.GetNetname()) for q in f.Pads() if q.GetNumber() in ("S1", "S2") and q.GetNetname()]
            col = next((n for n in sn if n in mcu_nets_all), None)
            row = None
            for o in sn:
                for dn in dnets_all:
                    if o in dn and o != col:
                        other = next(iter(dn - {o}))
                        if other in mcu_nets_all:
                            row = other
            dfp = next((d for d in board.GetFootprints() if re.match(r"^D\w*\d", d.GetReference())
                        and {find(q.GetNetname()) for q in d.Pads() if q.GetNetname()} >= {row} and
                        set(sn) & {find(q.GetNetname()) for q in d.Pads() if q.GetNetname()}), None) if row else None
            if dfp:                   # 누름 다이오드 = 원본 다이오드 (자리·방향·면·크기, 키 다이오드와 같은 규칙)
                ds = diode_spec(dfp, T, row, find)
                e["diode_at"], e["diode_rot"] = [ds["x"], ds["y"]], ds["rot"]
                e["diode_fp"], e["diode_back"] = ds["fp"], ds.get("back", False)
            if row and col:
                if row not in rows:
                    rows.append(row)
                if col not in cols:
                    cols.append(col)
                e["matrix"] = [rows.index(row), cols.index(col)]
        encs.append(e)
    if encs:
        parts["encoder"] = encs if len(encs) > 1 else encs[0]
    oled = find_part(board, r"OLED|SSD1306", r"^(OLED)", mcen)
    oled_err = None
    if oled and (not poly or inside(pads_bbox_center(oled), poly)):
        ox_, oy_, orot, oled_err = fit_pins(oled, HEADER4)
        parts["oled"] = {"at": list(T(ox_, oy_)), "rot": orot}

    holes = []
    for f in board.GetFootprints():
        if re.search(r"hole|M2|spacer|lego", fname(f), re.I) and len([p for p in f.Pads() if p.GetNumber()]) <= 1:
            hs = [p for p in f.Pads() if 2.0 <= MM(p.GetDrillSizeX()) <= 4.5]
            if hs:
                c = xy(hs[0].GetPosition())
                if not poly or inside(c, poly):
                    holes.append(list(T(*c)) + [round(MM(hs[0].GetDrillSizeX()), 2)])

    if serr and max(serr) > 0.5:
        notes.append(f"소켓 패드 맞춤 오차 최대 {max(serr):.1f} mm (원본 소켓 모양이 우리 것과 다름)")
    name = re.sub(r"[^\w-]", "_", name)          # 파일·펌웨어 이름에 쓰므로 (model.build 이름 규칙)
    if not re.match(r"^[A-Za-z]", name):
        name = "kb_" + name
    head = [f"# {path.name} 에서 import_kicad.py 로 가져옴", f"name = {toml_value(name)}", 'version = "import"', ""]
    lines = ["[layout]", "keys = ["] + [f"  {toml_value(k)}," for k in keys] + ["]", ""]
    lines += ["[switch]", f"footprint = {toml_value(sw)}", "", "[wiring]", f"mode = {toml_value(mode)}", ""]
    lines += ["[mcu]", f"preset = {toml_value(preset)}", f"at = {toml_value(list(T(mx, my)))}", f"rotation = {mrot:.1f}",
              f"back = {toml_value(mback)}", "", "[parts]"]
    lines += [f"{k} = {toml_value(v)}" for k, v in parts.items()] + [""]
    # 리버서블이 아닌 스플릿 (TRRS 잭, 또는 무선 30키 이하 한쪽): 오른손 PCB 는 거울 → 펌웨어를 양손으로
    split_mirror = not want_rev and ("trrs" in parts or (battery and len(keys) <= 30))
    lines += ["[board]", f"reversible = {toml_value(want_rev)}"] + (['split = "mirror"'] if split_mirror else []) +         [f"holes = {toml_value(holes)}"]
    if poly:
        pts = [list(T(x, y)) for x, y in poly]
        lines += ["outline = ["] + [f"  {toml_value(p)}," for p in pts] + ["]"]
    text = "\n".join(head + lines) + "\n"
    if want_rev:              # 리버서블로 안 되면 (양손 같은 GPIO 자리 부족 등) 단면으로
        try:
            import tomllib
            from model import build
            build(tomllib.loads(text))
        except ValueError as e:
            return import_board(path, name, reversible="off",
                                _notes=[f"원본은 리버서블이지만 이 설정으로는 안 됨 → 단면 ({str(e).split(' — ')[0]})"])
    if want_rev:
        notes.append("원본이 리버서블 → 리버서블 설정 (한 PCB 를 뒤집어 양손)")
    elif split_mirror:
        notes.append("스플릿 한쪽 PCB → board.split = \"mirror\" (오른손은 거울 PCB, 같은 GPIO 로 펌웨어 양손)")
    lines = head + [f"# {n}" for n in notes] + ([""] if notes else []) + lines     # 메모를 모두 모은 뒤 머리에
    summary = dict(reversible=want_rev, socket_err=round(max(serr), 2) if serr else None, enc_err=round(max(enc_err), 2) if enc_err else None,
                   oled_err=round(oled_err, 2) if oled_err is not None else None, keys=len(keys), mode=mode, rows=len(rows), cols=len(cols), preset=preset, switch=sw.replace("_reversible", ""),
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
