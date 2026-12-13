"""duo34 — 34키 무선 스플릿 (nice!nano 호환 SuperMini nRF52840) 리버서블 PCB 생성기.

한 장의 PCB를 좌/우 공용으로 쓴다 (JLCPCB 100 × 100 mm 이하 최저가 구간, 5장 주문 = 양손 + 여분).
- 왼손: 부품면(F)이 위. 스위치·MCU를 F 쪽에서 꽂는다.
- 오른손: 같은 PCB를 뒤집어 B 쪽에서 꽂는다.
- 키 매트릭스 없음(직결): 스위치 한쪽은 GND, 다른 쪽은 MCU GPIO. 다이오드 불필요.
- MX 핫스왑(Kailh 소켓): 스위치를 꽂는 면의 반대 면에 소켓. 3D 모델은 3d/ (스위치·소켓·키캡).
- MCU가 뒤집히면 0·2번 핀 쌍의 기능이 서로 바뀌므로(P0.06↔B+, GND↔RST) 솔더 점퍼로 고른다.
  MCU가 놓이는 면의 점퍼 4개만 납땜한다.

실행: "C:/Program Files/KiCad/10.0/bin/python.exe" gen_pcb.py
출력: duo34.kicad_pcb, duo34.pretty/, pinmap.json
"""
import heapq
import json
import math
import uuid
from pathlib import Path

import numpy as np
import pcbnew

HERE = Path(__file__).parent
VERSION = "v2.0"
KICAD_FP = Path(r"C:/Program Files/KiCad/10.0/share/kicad/footprints")

MM = pcbnew.FromMM
OX, OY = 110.0, 70.0          # 시트 위 배치 오프셋


def V(x, y):
    return pcbnew.VECTOR2I(MM(float(x) + OX), MM(float(y) + OY))


# ---------------------------------------------------------------- 레이아웃 (왼손 기준, mm, y 아래)
U = 19.05
COL_OFF = [7.0, 2.0, 0.0, 3.0, 5.5]         # 새끼 → 검지 안쪽, 열 스태거
KEYS = [(c * U, r * U + COL_OFF[c]) for r in range(3) for c in range(5)]
KEYS += [(56.0, 61.5), (75.6, 63.5)]         # 엄지 2키
MCU_C = (6.0, 64.5)                          # 가로 배치, USB가 바깥(-x) 가장자리
MCU_LEN, MCU_W = 33.0, 18.0
RST_AT = (25.0, 58.0)                        # SW_PUSH_6mm 1번 패드
JST_AT = (36.5, 60.0)                        # JST PH 2핀 1번 패드
PWR_AT = (31.0, 70.6)                        # 슬라이드 스위치 중심
HOLES = [(9.525, 12.0), (8.9, 38.0), (47.625, 12.0), (48.2, 36.0), (65.8, 62.5)]  # M2

# SuperMini nRF52840 (= nice!nano v2 핀배열). 부품면에서 볼 때 USB 위, 왼열/오른열 위→아래
PINS_L = ["P0.06", "P0.08", "GND", "GND", "P0.17", "P0.20", "P0.22", "P0.24", "P1.00", "P0.11", "P1.04", "P1.06"]
PINS_R = ["B+", "GND", "RST", "3V3", "P0.31", "P0.29", "P0.02", "P1.15", "P1.13", "P1.11", "P0.10", "P0.09"]

TRACK_W, CLR = 0.25, 0.2
VIA_D, VIA_DRILL = 0.6, 0.3


# ---------------------------------------------------------------- 풋프린트
def add_pad(fp, num, x, y, size, drill=None, shape="circle", npth=False, smd_layer=None):
    p = pcbnew.PAD(fp)
    p.SetNumber(num)
    p.SetShape(pcbnew.PAD_SHAPE_CIRCLE if shape == "circle" else pcbnew.PAD_SHAPE_RECT)
    sx, sy = size if isinstance(size, tuple) else (size, size)
    p.SetSize(pcbnew.VECTOR2I(MM(sx), MM(sy)))
    if npth:
        p.SetAttribute(pcbnew.PAD_ATTRIB_NPTH)
        p.SetDrillSize(pcbnew.VECTOR2I(MM(drill), MM(drill)))
        p.SetLayerSet(p.UnplatedHoleMask())
    elif drill:
        p.SetAttribute(pcbnew.PAD_ATTRIB_PTH)
        p.SetDrillSize(pcbnew.VECTOR2I(MM(drill), MM(drill)))
        p.SetLayerSet(p.PTHMask())
    else:
        p.SetAttribute(pcbnew.PAD_ATTRIB_SMD)
        p.SetLayerSet(p.SMDMask())
    p.SetFPRelativePosition(pcbnew.VECTOR2I(MM(x), MM(y)))
    fp.Add(p)
    return p


def add_line(fp, layer, pts, w=0.12):
    for (x0, y0), (x1, y1) in zip(pts, pts[1:]):
        s = pcbnew.PCB_SHAPE(fp, pcbnew.SHAPE_T_SEGMENT)
        s.SetLayer(layer)
        s.SetWidth(MM(w))
        s.SetStart(pcbnew.VECTOR2I(MM(x0), MM(y0)))
        s.SetEnd(pcbnew.VECTOR2I(MM(x1), MM(y1)))
        s.Move(pcbnew.VECTOR2I(0, 0))
        fp.Add(s)


def rect_pts(x0, y0, x1, y1):
    return [(x0, y0), (x1, y0), (x1, y1), (x0, y1), (x0, y0)]


MODEL_DIR = "${KIPRJMOD}/3d"
CHAMFER_BL, CHAMFER_BR = 4, 8            # KiCad RECT_CHAMFER_BOTTOM_LEFT / _BOTTOM_RIGHT


def add_model(fp, name):
    m = pcbnew.FP_3DMODEL()
    m.m_Filename = f"{MODEL_DIR}/{name}"
    fp.Add3DModel(m)


def fp_mx_hotswap_reversible(board):
    """Cherry MX + Kailh MX 핫스왑 소켓, 양면 장착. 1 = GND, 2 = 신호.

    스위치를 F에 꽂으면 소켓은 B (패드 위치는 kiswitch SW_Hotswap_Kailh_MX 와 같음),
    뒤집어 B에 꽂으면 소켓은 F (x 거울상). 소켓 구멍 Ø3.05 두 자리(앞/뒤 장착)는 2.84 mm 떨어져 겹치므로
    같은 넷끼리 장공 하나로 합친다. 장공에 가까운 -5.08 줄 패드는 모서리를 깎아 구멍 여유 0.25 mm 확보.
    풋프린트를 좌우로 뒤집어도 구리 모양이 같다 (오른손 3D 렌더는 이를 이용해 풋프린트만 뒤집는다).
    """
    fp = pcbnew.FOOTPRINT(board)
    fp.SetFPID(pcbnew.LIB_ID("duo34", "SW_MX_Hotswap_Reversible"))
    add_pad(fp, "", 0, 0, 4.0, 4.0, npth=True)
    add_pad(fp, "", -5.08, 0, 1.75, 1.75, npth=True)
    add_pad(fp, "", 5.08, 0, 1.75, 1.75, npth=True)
    slot_len = math.hypot(1.27, 2.54) + 3.05
    for cx, ang in ((-3.175, 63.435), (3.175, -63.435)):    # 신호 (-3.81,-2.54)+(-2.54,-5.08) / GND 거울상
        p = add_pad(fp, "", cx, -3.81, (slot_len, 3.05), 3.05, npth=True)
        p.SetShape(pcbnew.PAD_SHAPE_OVAL)
        p.SetDrillShape(pcbnew.PAD_DRILL_SHAPE_OBLONG)
        p.SetDrillSize(pcbnew.VECTOR2I(MM(slot_len), MM(3.05)))
        p.SetFPRelativeOrientation(pcbnew.EDA_ANGLE(ang, pcbnew.DEGREES_T))
    pads = [  # (번호, x, y, 층, 깎을 모서리)
        ("2", -7.085, -2.54, pcbnew.B_Cu, 0),            # 앞면 장착 → 소켓 B
        ("1", 5.95, -5.08, pcbnew.B_Cu, CHAMFER_BL),      # 5.842 → 5.95: 장공과 0.3 mm
        ("1", 7.085, -2.54, pcbnew.F_Cu, 0),             # 뒷면 장착 → 소켓 F
        ("2", -5.95, -5.08, pcbnew.F_Cu, CHAMFER_BR),
    ]
    for num, x, y, layer, ch in pads:
        p = add_pad(fp, num, x, y, (2.55, 2.5), shape="rect")
        lset = pcbnew.LSET()
        for l in ((pcbnew.F_Cu, pcbnew.F_Mask, pcbnew.F_Paste) if layer == pcbnew.F_Cu
                  else (pcbnew.B_Cu, pcbnew.B_Mask, pcbnew.B_Paste)):
            lset.AddLayer(l)
        p.SetLayerSet(lset)
        if ch:
            p.SetShape(pcbnew.PAD_SHAPE_CHAMFERED_RECT)
            p.SetChamferRectRatio(0.5)
            p.SetChamferPositions(ch)
    # 소켓 몸통 윤곽 (kiswitch B.Fab 윤곽을 단순화) — 앞면 장착용 B, 뒷면 장착용 F(거울상)
    body = [(-6.0, -0.8), (-2.3, -0.8), (-0.3, -2.8), (4.8, -2.8), (4.8, -6.8), (-4.0, -6.8), (-6.0, -4.8), (-6.0, -0.8)]
    add_line(fp, pcbnew.B_Fab, body, 0.1)
    add_line(fp, pcbnew.F_Fab, [(-x, y) for x, y in body], 0.1)
    for lay in (pcbnew.F_SilkS, pcbnew.B_SilkS):
        for sx in (-1, 1):                                     # 14 mm 몸통 모서리 표시 (위쪽은 소켓 패드를 피해 가로만)
            add_line(fp, lay, [(sx * 7, 5.5), (sx * 7, 7), (sx * 5.5, 7)])
            add_line(fp, lay, [(sx * 7, -7), (sx * 5.5, -7)])
    add_line(fp, pcbnew.F_Fab, rect_pts(-9.525, -9.525, 9.525, 9.525), 0.1)
    for name in ("SW_Cherry_MX_PCB.wrl", "SW_Hotswap_Kailh_MX.wrl", "Keycap_1u.wrl"):
        add_model(fp, name)
    return fp


def fp_mcu(board):
    """SuperMini nRF52840 / nice!nano, Pro Micro 배열 24핀. 부품면 기준 USB 위."""
    fp = pcbnew.FOOTPRINT(board)
    fp.SetFPID(pcbnew.LIB_ID("duo34", "SuperMini_nRF52840_Reversible"))
    for i in range(12):
        y = -13.97 + 2.54 * i
        add_pad(fp, str(i + 1), -7.62, y, 1.7, 1.0, shape="rect" if i == 0 else "circle")
        add_pad(fp, str(24 - i), 7.62, y, 1.7, 1.0)
    for lay in (pcbnew.F_SilkS, pcbnew.B_SilkS):
        add_line(fp, lay, rect_pts(-9, -16.2, 9, 16.5))
    return fp


def fp_slide_switch(board):
    """SPDT 미니 슬라이드(SS12D00G3 등). 핀 간격이 2.54 / 3.0 mm 두 종류라 양 끝 핀은 장공으로 둘 다 받는다."""
    fp = pcbnew.FOOTPRINT(board)
    fp.SetFPID(pcbnew.LIB_ID("duo34", "SW_Slide_SPDT_P2.54-3.0mm"))
    add_pad(fp, "2", 0, 0, 1.7, 0.9)                     # 공통 (KiCad Switch:SW_SPDT 핀 번호와 같게)
    for num, x in (("1", -2.77), ("3", 2.77)):
        p = add_pad(fp, num, x, 0, (2.5, 1.7), 0.9)
        p.SetShape(pcbnew.PAD_SHAPE_OVAL)
        p.SetDrillShape(pcbnew.PAD_DRILL_SHAPE_OBLONG)
        p.SetDrillSize(pcbnew.VECTOR2I(MM(1.5), MM(0.9)))
    for lay in (pcbnew.F_SilkS, pcbnew.B_SilkS):
        add_line(fp, lay, rect_pts(-4.4, -2.0, 4.4, 2.0))
    return fp


def fp_load(lib, name, board):
    fp = pcbnew.FootprintLoad(str(KICAD_FP / f"{lib}.pretty"), name)
    assert fp is not None, name
    fp.SetFPID(pcbnew.LIB_ID(lib, name))     # 라이브러리 별칭 유지 (회로도 Footprint 필드와 맞춤)
    return fp


# ---------------------------------------------------------------- 보드
board = pcbnew.BOARD()
ds = board.GetDesignSettings()
ds.SetCopperLayerCount(2)
ds.m_TrackMinWidth = MM(0.2)
ds.m_MinClearance = MM(CLR)
ds.m_ViasMinSize = MM(0.5)
ds.m_MinThroughDrill = MM(0.3)
ds.m_HoleClearance = MM(0.25)
ds.m_CopperEdgeClearance = MM(0.3)
nc = ds.m_NetSettings.GetDefaultNetclass()
nc.SetClearance(MM(CLR))
nc.SetTrackWidth(MM(TRACK_W))
nc.SetViaDiameter(MM(VIA_D))
nc.SetViaDrill(MM(VIA_DRILL))

nets = {}


def net(name):
    if name not in nets:
        n = pcbnew.NETINFO_ITEM(board, name)
        board.Add(n)
        nets[name] = n
    return nets[name]


SCH_NS = uuid.UUID("6c0a3a52-4f0e-4d8e-9a57-6d756f333400")   # gen_sch.py 와 같은 네임스페이스


def sym_uuid(ref):
    return str(uuid.uuid5(SCH_NS, ref))


def place(fp, ref, x, y, rot=0.0, back=False, value=""):
    fp.SetReference(ref)
    fp.SetPath(pcbnew.KIID_PATH(f"/{sym_uuid(ref)}"))
    fp.SetSheetname("/")
    fp.SetSheetfile("duo34.kicad_sch")
    fp.SetValue(value or fp.GetFPID().GetLibItemName().wx_str())
    fp.Value().SetVisible(False)
    fp.Reference().SetTextSize(pcbnew.VECTOR2I(MM(1.0), MM(1.0)))
    fp.Reference().SetTextThickness(MM(0.16))           # JLCPCB 실크 최소 선폭 0.153 mm
    board.Add(fp)
    fp.SetPosition(V(x, y))
    if back:
        fp.Flip(V(x, y), pcbnew.FLIP_DIRECTION_LEFT_RIGHT)
    fp.SetOrientationDegrees(rot)
    return fp


def setnet(fp, num, name):
    for p in fp.Pads():
        if p.GetNumber() == num:
            p.SetNet(net(name))


# 스위치
sws = []
for k, (x, y) in enumerate(KEYS):
    fp = place(fp_mx_hotswap_reversible(board), f"SW{k + 1}", x, y, value="MX")
    fp.Reference().SetTextSize(pcbnew.VECTOR2I(MM(1.0), MM(1.0)))
    fp.Reference().SetTextThickness(MM(0.16))
    fp.Reference().SetPosition(V(x, y + 3.0))
    setnet(fp, "1", "GND")
    setnet(fp, "2", f"K{k}")
    sws.append(fp)

# MCU: 반시계 90° → USB가 -x, 부품면 왼열(L)이 +y 쪽
mcu = place(fp_mcu(board), "U1", *MCU_C, rot=90, value="SuperMini_nRF52840")
mcu.Reference().SetVisible(False)


def mcu_xy(col, i):
    return (MCU_C[0] - 13.97 + 2.54 * i, MCU_C[1] + (7.62 if col == "L" else -7.62))


def mcu_pad(col, i):
    num = str(i + 1) if col == "L" else str(24 - i)
    return next(p for p in mcu.Pads() if p.GetNumber() == num)


# 0·2번 핀 쌍 점퍼 (F = 왼손용, B = 오른손용)
JUMPERS = [  # (이름, 열, 인덱스, F 쪽 대상, B 쪽 대상)
    ("L0", "L", 0, "K16", "B+"),
    ("R0", "R", 0, "B+", "K16"),
    ("L2", "L", 2, "GND", "RST"),
    ("R2", "R", 2, "RST", "GND"),
]
for name, col, i, tf, tb in JUMPERS:
    hx, hy = mcu_xy(col, i)
    mid = name
    mcu_pad(col, i).SetNet(net(f"J_{mid}"))
    jy = hy - 3.0 if col == "L" else hy + 3.0
    for side, tgt in (("F", tf), ("B", tb)):
        fp = fp_load("Jumper", "SolderJumper-2_P1.3mm_Open_Pad1.0x1.5mm", board)
        back = side == "B"
        rot = (90 if col == "L" else -90)
        fp = place(fp, f"J{name}{side}", hx, jy, rot=rot, back=back, value=f"{name}->{tgt}")
        fp.Reference().SetVisible(False)
        for g in list(fp.GraphicalItems()):
            if g.GetLayer() in (pcbnew.F_SilkS, pcbnew.B_SilkS):
                fp.Remove(g)
        fp.SetFPID(pcbnew.LIB_ID("duo34", "SolderJumper-2_P1.3mm_Open_NoSilk"))
        setnet(fp, "1", f"J_{mid}")
        setnet(fp, "2", tgt)

# 직결 GPIO 16개: 4~11번 핀 쌍 (뒤집혀도 둘 다 GPIO)
gpio_holes = [(c, i) for i in range(4, 12) for c in ("L", "R")]
# 리셋·배터리·전원
rst = place(fp_load("Button_Switch_THT", "SW_PUSH_6mm", board), "SW_RST", *RST_AT, value="RESET")
setnet(rst, "1", "RST")
setnet(rst, "2", "GND")
jst = place(fp_load("Connector_JST", "JST_PH_B2B-PH-K_1x02_P2.00mm_Vertical", board), "BT1", *JST_AT,
            value="BATT")
setnet(jst, "1", "BAT")
setnet(jst, "2", "GND")
pwr = place(fp_slide_switch(board), "SW_PWR", *PWR_AT, value="POWER")
pwr.Reference().SetPosition(V(PWR_AT[0], PWR_AT[1] - 2.9))
setnet(pwr, "2", "B+")
setnet(pwr, "1", "BAT")
# 연결 없는 핀: KiCad가 회로도에서 만드는 이름과 같게 (회로도 패리티)
for p in mcu.Pads():
    if not p.GetNetname():
        n = int(p.GetNumber())
        i, a, b = (n - 1, PINS_L, PINS_R) if n <= 12 else (24 - n, PINS_R, PINS_L)
        p.SetNet(net(f"unconnected-(U1-{a[i]}{{slash}}{b[i]}-Pad{n})"))
setnet(pwr, "3", "unconnected-(SW_PWR-C-Pad3)")
for k, (x, y) in enumerate(HOLES):
    place(fp_load("MountingHole", "MountingHole_2.2mm_M2", board), f"H{k + 1}", x, y)

# ---------------------------------------------------------------- 외곽
def poly_rect(x0, y0, x1, y1):
    s = pcbnew.SHAPE_POLY_SET()
    s.NewOutline()
    for x, y in ((x0, y0), (x1, y0), (x1, y1), (x0, y1)):
        s.Append(MM(x + OX), MM(y + OY))
    return s


outline = pcbnew.SHAPE_POLY_SET()
for x, y in KEYS:
    outline.BooleanAdd(poly_rect(x - U / 2, y - U / 2, x + U / 2, y + U / 2))
outline.BooleanAdd(poly_rect(MCU_C[0] - MCU_LEN / 2, 54.0, 47.0, 73.5))
outline.Inflate(MM(4.0), pcbnew.CORNER_STRATEGY_ROUND_ALL_CORNERS, MM(0.02))
outline.Inflate(MM(-3.0), pcbnew.CORNER_STRATEGY_ROUND_ALL_CORNERS, MM(0.02))
outline.Simplify()
bb = outline.BBox()
BW, BH = pcbnew.ToMM(bb.GetWidth()), pcbnew.ToMM(bb.GetHeight())
assert BW <= 100 and BH <= 100, (BW, BH)
edge = pcbnew.PCB_SHAPE(board, pcbnew.SHAPE_T_POLY)
edge.SetPolyShape(outline)
edge.SetLayer(pcbnew.Edge_Cuts)
edge.SetWidth(MM(0.1))
edge.SetFilled(False)
board.Add(edge)

# ---------------------------------------------------------------- 라우터 (2층 격자 A*)
G = 0.127
X0, Y0 = pcbnew.ToMM(bb.GetX()) - OX - 0.5, pcbnew.ToMM(bb.GetY()) - OY - 0.5
W = int((BW + 1) / G) + 1
H = int((BH + 1) / G) + 1
FREE, BLOCK = -1, -2
cop = np.full((2, H, W), FREE, dtype=np.int32)       # 0 = F.Cu, 1 = B.Cu
net_ids = {}


def nid(name):
    return net_ids.setdefault(name, len(net_ids))


ys, xs = np.mgrid[0:H, 0:W]
CX = X0 + xs * G
CY = Y0 + ys * G

# 외곽 밖 + 가장자리 여유 → 막힘
inner = pcbnew.SHAPE_POLY_SET(outline)
inner.Inflate(MM(-(0.3 + TRACK_W / 2 + 0.1)), pcbnew.CORNER_STRATEGY_ROUND_ALL_CORNERS, MM(0.02))
ol = inner.Outline(0)
pts = np.array([(pcbnew.ToMM(ol.CPoint(i).x) - OX, pcbnew.ToMM(ol.CPoint(i).y) - OY) for i in range(ol.PointCount())])
inside = np.zeros((H, W), bool)
for (xa, ya), (xb, yb) in zip(pts, np.roll(pts, -1, axis=0)):
    cond = (ya > CY) != (yb > CY)
    xint = xa + (CY - ya) * (xb - xa) / ((yb - ya) if yb != ya else 1e-12)
    inside ^= cond & (CX < xint)
EDGE_BLOCK = ~inside


def cells_box(x0, y0, x1, y1):
    i0, i1 = max(0, int((y0 - Y0) / G)), min(H, int((y1 - Y0) / G) + 2)
    j0, j1 = max(0, int((x0 - X0) / G)), min(W, int((x1 - X0) / G) + 2)
    return slice(i0, i1), slice(j0, j1)


def mark_disk(layers, x, y, r, val, write=True):
    si, sj = cells_box(x - r, y - r, x + r, y + r)
    m = (CX[si, sj] - x) ** 2 + (CY[si, sj] - y) ** 2 <= r * r
    if write:
        for L in layers:
            sub = cop[L, si, sj]
            sub[m] = val
    return [(L, si.start + a, sj.start + b) for L in layers for a, b in np.argwhere(m)]


def mark_rect(layers, x0, y0, x1, y1, val, write=True):
    si, sj = cells_box(x0, y0, x1, y1)
    m = (CX[si, sj] >= x0) & (CX[si, sj] <= x1) & (CY[si, sj] >= y0) & (CY[si, sj] <= y1)
    if write:
        for L in layers:
            sub = cop[L, si, sj]
            sub[m] = val
    return [(L, si.start + a, sj.start + b) for L in layers for a, b in np.argwhere(m)]


def mark_pad(p, layers, val, margin, write=True):
    """패드 셀. margin > 0 → 장애물용(넉넉히), margin < 0 → 연결 지점용(확실히 패드 안)."""
    pos = p.GetPosition()
    x, y = pcbnew.ToMM(pos.x) - OX, pcbnew.ToMM(pos.y) - OY
    if p.GetShape() == pcbnew.PAD_SHAPE_CIRCLE:
        return mark_disk(layers, x, y, pcbnew.ToMM(p.GetSizeX()) / 2 + margin, val, write)
    if p.GetShape() == pcbnew.PAD_SHAPE_CHAMFERED_RECT and margin < 0:     # 깎인 모서리를 피해 가운데 원
        return mark_disk(layers, x, y, 0.8, val, write)
    if p.GetShape() == pcbnew.PAD_SHAPE_OVAL and margin < 0:     # 연결 지점은 장공 가운데 원 안으로
        return mark_disk(layers, x, y, min(pcbnew.ToMM(p.GetSizeX()), pcbnew.ToMM(p.GetSizeY())) / 2 + margin, val, write)
    b = p.GetBoundingBox()
    return mark_rect(layers, pcbnew.ToMM(b.GetLeft()) - OX - margin, pcbnew.ToMM(b.GetTop()) - OY - margin,
                     pcbnew.ToMM(b.GetRight()) - OX + margin, pcbnew.ToMM(b.GetBottom()) - OY + margin, val, write)


pad_cells = {}     # net → [(layer, iy, ix)]
for fp in board.GetFootprints():
    for p in fp.Pads():
        pos = p.GetPosition()
        x, y = pcbnew.ToMM(pos.x) - OX, pcbnew.ToMM(pos.y) - OY
        if p.GetAttribute() == pcbnew.PAD_ATTRIB_NPTH:
            dl, dw = pcbnew.ToMM(p.GetDrillSizeX()), pcbnew.ToMM(p.GetDrillSizeY())
            a = math.radians(p.GetOrientation().AsDegrees())
            half = (dl - dw) / 2          # 장공: 긴 축을 따라 원을 이어 찍는다 (원형이면 0)
            for s in np.linspace(-half, half, max(1, int(half / 0.1) + 1)):
                mark_disk((0, 1), x + s * math.cos(a), y - s * math.sin(a), dw / 2 + 0.05, BLOCK)
            continue
        layers = [L for L, lid in ((0, pcbnew.F_Cu), (1, pcbnew.B_Cu)) if p.IsOnLayer(lid)]
        name = p.GetNetname()
        val = nid(name) if name else BLOCK
        mark_pad(p, layers, val, G * 0.5)
        if name == "GND" and fp.GetReference().startswith("SW") and fp.GetReference()[2:].isdigit():
            continue      # 핫스왑 소켓 GND 패드는 각 면 GND 면이 잇는다 (배선하면 신호 길을 막음)
        if name:
            pad_cells.setdefault(name, []).append(mark_pad(p, layers, 0, -G * 0.6, write=False))


def kernel(r):
    n = int(math.ceil(r / G))
    return [(dy, dx) for dy in range(-n, n + 1) for dx in range(-n, n + 1) if math.hypot(dx, dy) * G <= r]


def dilate(mask, ker):
    out = np.zeros_like(mask)
    for dy, dx in ker:
        ys0, ys1 = max(0, dy), H + min(0, dy)
        xs0, xs1 = max(0, dx), W + min(0, dx)
        out[ys0:ys1, xs0:xs1] |= mask[ys0 - dy:ys1 - dy, xs0 - dx:xs1 - dx]
    return out


GUARD = G * 0.75
K_TRACK = kernel(CLR + TRACK_W / 2 + GUARD)
K_VIA = kernel(CLR + VIA_D / 2 + GUARD)
DIRS = [(0, 1, 1.0), (0, -1, 1.0), (1, 0, 1.0), (-1, 0, 1.0),
        (1, 1, 1.414), (1, -1, 1.414), (-1, 1, 1.414), (-1, -1, 1.414)]
VIA_COST = 30.0
LAYER_BIAS = (1.0, 1.15)    # 신호는 되도록 뒷면(B)이 아니라... 앞면 우선 약간


def blocked_maps(n):
    other = (cop != FREE) & (cop != n)
    hard = cop == BLOCK
    bt = np.stack([dilate(other[L], K_TRACK) | EDGE_BLOCK | hard[L] for L in (0, 1)])
    bv = dilate(other[0] | other[1], K_VIA) | EDGE_BLOCK | hard[0] | hard[1]
    return bt, bv


def astar(starts, goals, bt, bv):
    goal_set = set(goals)
    gy = np.array([g[1] for g in goals])
    gx = np.array([g[2] for g in goals])
    # 휴리스틱: 목표 집합 bbox 까지 거리
    gy0, gy1, gx0, gx1 = gy.min(), gy.max(), gx.min(), gx.max()

    def h(iy, ix):
        dy = max(gy0 - iy, 0, iy - gy1)
        dx = max(gx0 - ix, 0, ix - gx1)
        return max(dx, dy) + 0.414 * min(dx, dy)

    dist = {}
    prev = {}
    pq = []
    for s in starts:
        dist[s] = 0.0
        heapq.heappush(pq, (h(s[1], s[2]), 0.0, s))
    while pq:
        f, d, s = heapq.heappop(pq)
        if d > dist.get(s, 1e18):
            continue
        if s in goal_set:
            path = [s]
            while path[-1] in prev:
                path.append(prev[path[-1]])
            return path[::-1]
        L, iy, ix = s
        for dy, dx, c in DIRS:
            ny, nx = iy + dy, ix + dx
            if not (0 <= ny < H and 0 <= nx < W):
                continue
            t = (L, ny, nx)
            if bt[L, ny, nx] and t not in goal_set:
                continue
            nd = d + c * LAYER_BIAS[L]
            if nd < dist.get(t, 1e18):
                dist[t] = nd
                prev[t] = s
                heapq.heappush(pq, (nd + h(ny, nx), nd, t))
        if not bv[iy, ix]:
            t = (1 - L, iy, ix)
            nd = d + VIA_COST
            if nd < dist.get(t, 1e18):
                dist[t] = nd
                prev[t] = s
                heapq.heappush(pq, (nd + h(iy, ix), nd, t))
    return None


def xy(c):
    return (X0 + c[2] * G, Y0 + c[1] * G)


def los(a, b, L, bt):
    (xa, ya), (xb, yb) = xy(a), xy(b)
    n = int(math.hypot(xb - xa, yb - ya) / (G * 0.4)) + 1
    for k in range(n + 1):
        t = k / n
        iy = int(round((ya + (yb - ya) * t - Y0) / G))
        ix = int(round((xa + (xb - xa) * t - X0) / G))
        if bt[L, iy, ix] and cop[L, iy, ix] == FREE:
            return False
    return True


def smooth(run, L, bt):
    out = [run[0]]
    i = 0
    while i < len(run) - 1:
        j = len(run) - 1
        while j > i + 1 and not los(run[i], run[j], L, bt):
            j -= 1
        out.append(run[j])
        i = j
    return out


tracks, vias = [], []    # (net, layer, (x0,y0), (x1,y1)) / (net, (x,y))


def commit_path(name, path, bt):
    n = nid(name)
    runs, cur = [], [path[0]]
    for a, b in zip(path, path[1:]):
        if a[0] != b[0]:
            runs.append(cur)
            vias.append((name, xy(a)))
            mark_disk((0, 1), *xy(a), VIA_D / 2 + G * 0.5, n)
            cur = [b]
        else:
            cur.append(b)
    runs.append(cur)
    added = []
    for run in runs:
        L = run[0][0]
        pts_ = smooth(run, L, bt) if len(run) > 1 else run
        for a, b in zip(pts_, pts_[1:]):
            tracks.append((name, L, xy(a), xy(b)))
            (xa, ya), (xb, yb) = xy(a), xy(b)
            m = int(math.hypot(xb - xa, yb - ya) / (G * 0.5)) + 1
            for k in range(m + 1):
                t = k / m
                px, py = xa + (xb - xa) * t, ya + (yb - ya) * t
                mark_disk((L,), px, py, TRACK_W / 2 + G * 0.5, n)
                added.append((L, int(round((py - Y0) / G)), int(round((px - X0) / G))))   # 실제 트랙 중심선만 다음 분기의 출발점
        added.append(run[0])
        added.append(run[-1])
    return added


def route_net(name):
    groups = [g for g in pad_cells[name]]
    # 같은 패드(겹친 셀 집합)끼리 묶기: 서로 셀을 공유하면 하나로
    merged = []
    for g in groups:
        gs = set(g)
        for m in merged:
            if m & gs:
                m |= gs
                break
        else:
            merged.append(gs)
    if len(merged) < 2:
        return True
    if name == "GND":   # GND는 면으로 잇는다. 한 면에만 있는 SMD 점퍼 패드만 THT GND 패드까지 배선
        smd = [m for m in merged if len({c[0] for c in m}) == 1]
        tree = set().union(*[m for m in merged if m not in smd])
        rest = smd
    else:
        tree = set(merged[0])
        rest = merged[1:]
    while rest:
        bt, bv = blocked_maps(nid(name))
        goals = set().union(*rest)
        path = astar(list(tree), list(goals), bt, bv)
        if path is None:
            return False
        end = path[-1]
        hit = next(r for r in rest if end in r)
        rest.remove(hit)
        tree |= hit
        tree |= set(commit_path(name, path, bt))
    return True


# 키 → GPIO 배정: 키를 MCU에서 먼 순서로, 각자 가장 가까운 빈 GPIO 핀 (탐욕)
def d2(a, b):
    return (a[0] - b[0]) ** 2 + (a[1] - b[1]) ** 2


free_holes = list(gpio_holes)
assign = {}
order = sorted(range(16), key=lambda k: -d2(KEYS[k], MCU_C))
for k in order:
    best = min(free_holes, key=lambda h: d2(KEYS[k], mcu_xy(*h)))
    free_holes.remove(best)
    assign[k] = best
for k, (col, i) in assign.items():
    mcu_pad(col, i).SetNet(net(f"K{k}"))
# 배정 후 MCU 패드 셀 다시 기록
for p in mcu.Pads():
    name = p.GetNetname()
    if name.startswith("K"):
        mark_pad(p, (0, 1), nid(name), G * 0.5)
        pad_cells.setdefault(name, []).append(mark_pad(p, (0, 1), 0, -G * 0.6, write=False))

ROUTE = ["GND", "B+", "BAT", "RST", "K16", "J_L0", "J_R0", "J_L2", "J_R2"] + [f"K{k}" for k in order]
failed = []
for name in ROUTE:
    ok = route_net(name)
    print(f"route {name}: {'ok' if ok else 'FAIL'}", flush=True)
    if not ok:
        failed.append(name)

# GND 스티칭 비아 (양면 GND 면 연결)
gnd = nid("GND")
bt, bv = blocked_maps(gnd)
for yy in np.arange(-8, 75, 5.0):
    for xx in np.arange(-9, 87, 5.0):
        iy, ix = int(round((yy - Y0) / G)), int(round((xx - X0) / G))
        if 0 <= iy < H and 0 <= ix < W and not bv[iy, ix]:
            si, sj = cells_box(xx - 1.2, yy - 1.2, xx + 1.2, yy + 1.2)
            if (cop[:, si, sj] != FREE).any() or EDGE_BLOCK[cells_box(xx - 0.9, yy - 0.9, xx + 0.9, yy + 0.9)].any():
                continue
            vias.append(("GND", (xx, yy)))
            mark_disk((0, 1), xx, yy, VIA_D / 2 + G * 0.5, gnd)

# ---------------------------------------------------------------- 보드에 쓰기
for name, L, (xa, ya), (xb, yb) in tracks:
    t = pcbnew.PCB_TRACK(board)
    t.SetStart(V(xa, ya))
    t.SetEnd(V(xb, yb))
    t.SetWidth(MM(TRACK_W))
    t.SetLayer(pcbnew.F_Cu if L == 0 else pcbnew.B_Cu)
    t.SetNet(net(name))
    board.Add(t)
for name, (x, y) in vias:
    v = pcbnew.PCB_VIA(board)
    v.SetPosition(V(x, y))
    v.SetWidth(MM(VIA_D))
    v.SetDrill(MM(VIA_DRILL))
    v.SetViaType(pcbnew.VIATYPE_THROUGH)
    v.SetNet(net(name))
    board.Add(v)

for lid in (pcbnew.F_Cu, pcbnew.B_Cu):
    z = pcbnew.ZONE(board)
    z.SetLayer(lid)
    z.SetNet(net("GND"))
    z.Outline().AddOutline(outline.Outline(0))
    z.SetLocalClearance(MM(0.3))
    z.SetMinThickness(MM(0.25))
    z.SetThermalReliefGap(MM(0.5))
    z.SetThermalReliefSpokeWidth(MM(0.5))
    z.SetPadConnection(pcbnew.ZONE_CONNECTION_THERMAL)
    z.SetIslandRemovalMode(pcbnew.ISLAND_REMOVAL_MODE_ALWAYS)
    board.Add(z)

# ---------------------------------------------------------------- 실크
def text(s, x, y, size=1.2, layer=pcbnew.F_SilkS):
    t = pcbnew.PCB_TEXT(board)
    t.SetText(s)
    t.SetLayer(layer)
    t.SetTextSize(pcbnew.VECTOR2I(MM(size), MM(size)))
    t.SetTextThickness(MM(max(0.16, size * 0.15)))     # JLCPCB 실크 최소 선폭 0.153 mm
    t.SetPosition(V(x, y))
    if layer == pcbnew.B_SilkS:
        t.SetMirrored(True)
    board.Add(t)


for lay, side in ((pcbnew.F_SilkS, "LEFT"), (pcbnew.B_SilkS, "RIGHT")):
    text(f"duo34 {VERSION}", 41.5, 72.4, 1.2, lay)
    text(f"{side}: MCU + switches on this side", 34.0, 54.6, 0.9, lay)
    text("bridge jumpers on MCU side only", MCU_C[0], MCU_C[1] + 0.5, 0.8, lay)
text("+", JST_AT[0] - 2.9, JST_AT[1], 1.0)
text("+", JST_AT[0] - 2.9, JST_AT[1], 1.0, pcbnew.B_SilkS)
for lay in (pcbnew.F_SilkS, pcbnew.B_SilkS):
    text("USB", MCU_C[0] - 14.5, MCU_C[1] - 0.2, 0.8, lay)

out = HERE / "duo34.kicad_pcb"
board.Save(str(out))
board = pcbnew.LoadBoard(str(out))    # 프로젝트와 함께 다시 열어야 존 채우기가 안정적
pcbnew.ZONE_FILLER(board).Fill(board.Zones())
# 채운 뒤 한 면이라도 GND 면에 닿지 않는 스티칭 비아는 빼고 다시 채운다
zones = {z.GetLayer(): z for z in board.Zones()}
dead = [v for v in board.GetTracks() if v.Type() == pcbnew.PCB_VIA_T and v.GetNetname() == "GND"
        and not all(zones[l].GetFilledPolysList(l).Contains(v.GetPosition()) for l in (pcbnew.F_Cu, pcbnew.B_Cu))]
for v in dead:
    board.Remove(v)
if dead:
    pcbnew.ZONE_FILLER(board).Fill(board.Zones())
print(f"dangling GND vias removed: {len(dead)}")
board.Save(str(out))

lib = HERE / "duo34.pretty"
lib.mkdir(exist_ok=True)
_jmp = fp_load("Jumper", "SolderJumper-2_P1.3mm_Open_Pad1.0x1.5mm", board)
for g in list(_jmp.GraphicalItems()):
    if g.GetLayer() in (pcbnew.F_SilkS, pcbnew.B_SilkS):
        _jmp.Remove(g)
_jmp.SetFPID(pcbnew.LIB_ID("duo34", "SolderJumper-2_P1.3mm_Open_NoSilk"))
for f in (fp_mx_hotswap_reversible(board), fp_mcu(board), fp_slide_switch(board), _jmp):
    pcbnew.PCB_IO_MGR.FindPlugin(pcbnew.PCB_IO_MGR.KICAD_SEXP).FootprintSave(str(lib), f)

# 핀맵 (펌웨어용): 키 번호 → (왼손 GPIO, 오른손 GPIO)
def func(col, i, side):
    if side == "left":
        return PINS_L[i] if col == "L" else PINS_R[i]
    return PINS_R[i] if col == "L" else PINS_L[i]


pinmap = {"board_mm": [round(BW, 2), round(BH, 2)], "keys": [],
          "outline": [[round(float(x), 3), round(float(y), 3)] for x, y in
                      ((pcbnew.ToMM(outline.Outline(0).CPoint(i).x) - OX, pcbnew.ToMM(outline.Outline(0).CPoint(i).y) - OY)
                       for i in range(outline.Outline(0).PointCount()))],
          "holes": HOLES, "mcu": [MCU_C[0], MCU_C[1], MCU_LEN, MCU_W], "rst": RST_AT, "jst": JST_AT, "pwr": PWR_AT}
for k in range(17):
    if k == 16:
        left, right = func("L", 0, "left"), func("R", 0, "right")
    else:
        col, i = assign[k]
        left, right = func(col, i, "left"), func(col, i, "right")
    pinmap["keys"].append({"key": k, "pos": [round(KEYS[k][0], 3), round(KEYS[k][1], 3)], "left": left, "right": right})
(HERE / "pinmap.json").write_text(json.dumps(pinmap, indent=1), encoding="utf-8")
print(f"board {BW:.1f} x {BH:.1f} mm, tracks {len(tracks)}, vias {len(vias)}, failed {failed}")
