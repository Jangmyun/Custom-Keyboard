"""모델 → <name>.kicad_pcb (부품 배치·넷·외곽선·실크, 배선 없음) + <name>.pretty/ + fp-lib-table. KiCad 파이썬 필요."""
import json
import math
import re
import zlib
from pathlib import Path

import pcbnew

KICAD_FP = Path(r"C:/Program Files/KiCad/10.0/share/kicad/footprints")
MM = pcbnew.FromMM
OX, OY = 110.0, 70.0          # 시트 위 배치 오프셋
MODEL_DIR = "${KIPRJMOD}/3d"
CHAMFER_BL, CHAMFER_BR = 4, 8            # KiCad RECT_CHAMFER_BOTTOM_LEFT / _BOTTOM_RIGHT


def V(x, y):
    return pcbnew.VECTOR2I(MM(float(x) + OX), MM(float(y) + OY))


# ---------------------------------------------------------------- 풋프린트
def add_pad(fp, num, x, y, size, drill=None, shape="circle", npth=False):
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
        fp.Add(s)


def rect_pts(x0, y0, x1, y1):
    return [(x0, y0), (x1, y0), (x1, y1), (x0, y1), (x0, y0)]


def add_model(fp, name):
    m = pcbnew.FP_3DMODEL()
    m.m_Filename = f"{MODEL_DIR}/{name}"
    fp.Add3DModel(m)


def fp_mx_hotswap_reversible(board, lib):
    """Cherry MX + Kailh MX 핫스왑 소켓, 양면 장착. 스위치 핀 1/2 = 소켓 패드 1/2.

    스위치를 F에 꽂으면 소켓은 B (패드 위치는 kiswitch SW_Hotswap_Kailh_MX 와 같음),
    뒤집어 B에 꽂으면 소켓은 F (x 거울상). 소켓 구멍 Ø3.05 두 자리(앞/뒤 장착)는 2.84 mm 떨어져 겹치므로
    같은 넷끼리 장공 하나로 합친다. 장공에 가까운 -5.08 줄 패드는 모서리를 깎아 구멍 여유 0.25 mm 확보.
    """
    fp = pcbnew.FOOTPRINT(board)
    fp.SetFPID(pcbnew.LIB_ID(lib, "SW_MX_Hotswap_Reversible"))
    add_pad(fp, "", 0, 0, 4.0, 4.0, npth=True)
    add_pad(fp, "", -5.08, 0, 1.75, 1.75, npth=True)
    add_pad(fp, "", 5.08, 0, 1.75, 1.75, npth=True)
    slot_len = math.hypot(1.27, 2.54) + 3.05
    for cx, ang in ((-3.175, 63.435), (3.175, -63.435)):
        p = add_pad(fp, "", cx, -3.81, (slot_len, 3.05), 3.05, npth=True)
        p.SetShape(pcbnew.PAD_SHAPE_OVAL)
        p.SetDrillShape(pcbnew.PAD_DRILL_SHAPE_OBLONG)
        p.SetDrillSize(pcbnew.VECTOR2I(MM(slot_len), MM(3.05)))
        p.SetFPRelativeOrientation(pcbnew.EDA_ANGLE(ang, pcbnew.DEGREES_T))
    pads = [  # (번호, x, y, 층, 깎을 모서리)
        ("2", -7.085, -2.54, pcbnew.B_Cu, 0),
        ("1", 5.95, -5.08, pcbnew.B_Cu, CHAMFER_BL),
        ("1", 7.085, -2.54, pcbnew.F_Cu, 0),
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
    body = [(-6.0, -0.8), (-2.3, -0.8), (-0.3, -2.8), (4.8, -2.8), (4.8, -6.8), (-4.0, -6.8), (-6.0, -4.8), (-6.0, -0.8)]
    add_line(fp, pcbnew.B_Fab, body, 0.1)
    add_line(fp, pcbnew.F_Fab, [(-x, y) for x, y in body], 0.1)
    for lay in (pcbnew.F_SilkS, pcbnew.B_SilkS):
        for sx in (-1, 1):
            add_line(fp, lay, [(sx * 7, 5.5), (sx * 7, 7), (sx * 5.5, 7)])
            add_line(fp, lay, [(sx * 7, -7), (sx * 5.5, -7)])
    add_line(fp, pcbnew.F_Fab, rect_pts(-9.525, -9.525, 9.525, 9.525), 0.1)
    for name in ("SW_Cherry_MX_PCB.wrl", "SW_Hotswap_Kailh_MX.wrl", "Keycap_1u.wrl"):
        add_model(fp, name)
    return fp


def _smd(fp, num, x, y, size, layer):
    p = add_pad(fp, num, x, y, size, shape="rect")
    lset = pcbnew.LSET()
    for l in ((pcbnew.F_Cu, pcbnew.F_Mask, pcbnew.F_Paste) if layer == pcbnew.F_Cu else (pcbnew.B_Cu, pcbnew.B_Mask, pcbnew.B_Paste)):
        lset.AddLayer(l)
    p.SetLayerSet(lset)
    return p


def fp_hotswap_single(board, lib, kind):
    """단면 핫스왑 (스위치 F 면, 소켓 B 면). 리버서블이 아닌 보드용 — 반대 면 패드·장공이 없어 원본 배치와 덜 부딪힌다.
    MX = kiswitch SW_Hotswap_Kailh_MX 패드, Choc = PG1350 (리버서블 판의 B 면 쪽과 같음)."""
    fp = pcbnew.FOOTPRINT(board)
    if kind == "mx":
        fp.SetFPID(pcbnew.LIB_ID(lib, "SW_MX_Hotswap"))
        add_pad(fp, "", 0, 0, 4.0, 4.0, npth=True)
        for sx in (-1, 1):
            add_pad(fp, "", sx * 5.08, 0, 1.75, 1.75, npth=True)
        add_pad(fp, "", -3.81, -2.54, 3.0, 3.0, npth=True)
        add_pad(fp, "", 2.54, -5.08, 3.0, 3.0, npth=True)
        _smd(fp, "2", -7.085, -2.54, (2.55, 2.5), pcbnew.B_Cu)
        _smd(fp, "1", 5.842, -5.08, (2.55, 2.5), pcbnew.B_Cu)
        body = [(-6.0, -0.8), (-2.3, -0.8), (-0.3, -2.8), (4.8, -2.8), (4.8, -6.8), (-4.0, -6.8), (-6.0, -4.8), (-6.0, -0.8)]
        add_line(fp, pcbnew.B_Fab, body, 0.1)
        for name in ("SW_Cherry_MX_PCB.wrl", "SW_Hotswap_Kailh_MX.wrl", "Keycap_1u.wrl"):
            add_model(fp, name)
        half = 7
    else:
        fp.SetFPID(pcbnew.LIB_ID(lib, "SW_Choc_Hotswap"))
        add_pad(fp, "", 0, 0, 3.43, 3.43, npth=True)
        for sx in (-1, 1):
            add_pad(fp, "", sx * 5.5, 0, 1.7, 1.7, npth=True)
        add_pad(fp, "", 0, 5.95, 3.0, 3.0, npth=True)
        add_pad(fp, "", -5.0, 3.75, 3.0, 3.0, npth=True)
        _smd(fp, "1", 3.275, 5.95, (2.6, 2.6), pcbnew.B_Cu)
        _smd(fp, "2", -8.275, 3.75, (2.6, 2.6), pcbnew.B_Cu)
        half = 7
    for lay in (pcbnew.F_SilkS,):
        for sx in (-1, 1):
            add_line(fp, lay, [(sx * half, -half), (sx * 5.5, -half)])
            add_line(fp, lay, [(sx * half, half), (sx * 5.5, half)])
    return fp


def fp_mcu(board, lib, p, fpads):
    """MCU 모듈 핀 (프리셋 패드 + 리버서블 거울 패드). 가장 바깥 두 열 = 헤더 1.7/1.0, 안쪽 패드는 프리셋 inner_pad."""
    fp = pcbnew.FOOTPRINT(board)
    fp.SetFPID(pcbnew.LIB_ID(lib, p["footprint"] + ("_Reversible" if any(fB for *_, fB in fpads) and
                                                    not p["footprint"].endswith("_Reversible") else "")))
    hx = max(abs(x) for _, x, *_ in fpads)
    isz, idr = p.get("inner_pad", (1.7, 1.0))
    for num, x, y, *_ in fpads:
        outer = abs(abs(x) - hx) < 0.01 or abs(abs(y) - max(abs(q[2]) for q in fpads)) < 0.01
        add_pad(fp, num, x, y, 1.7 if outer else isz, 1.0 if outer else idr, shape="rect" if num == "1" else "circle")
    for lay in (pcbnew.F_SilkS, pcbnew.B_SilkS):
        add_line(fp, lay, rect_pts(*p["silk"]))
    return fp


def fp_choc_hotswap_reversible(board, lib):
    """Kailh Choc v1 + PG1350 핫스왑 소켓, 양면 장착 (패드 배치는 chocofi Kailh_socket_PG1350_reversible 와 같음).

    소켓 구멍 Ø3.0: 공통 (0, 5.95), 앞/뒤 장착별 (±5, 3.75). 1번 패드는 반대쪽 장착 구멍 쪽 모서리를 깎아 간격 확보.
    """
    fp = pcbnew.FOOTPRINT(board)
    fp.SetFPID(pcbnew.LIB_ID(lib, "SW_Choc_Hotswap_Reversible"))
    add_pad(fp, "", 0, 0, 3.43, 3.43, npth=True)
    for sx in (-1, 1):
        add_pad(fp, "", sx * 5.5, 0, 1.7, 1.7, npth=True)
        add_pad(fp, "", sx * 5.0, 3.75, 3.0, 3.0, npth=True)
    add_pad(fp, "", 0, 5.95, 3.0, 3.0, npth=True)
    pads = [("1", -3.275, 5.95, (2.6, 2.6), pcbnew.F_Cu, 1), ("1", 3.275, 5.95, (2.6, 2.6), pcbnew.B_Cu, 2),
            ("2", 8.275, 3.75, (2.6, 2.6), pcbnew.F_Cu, 0), ("2", -8.275, 3.75, (2.6, 2.6), pcbnew.B_Cu, 0)]
    for num, x, y, size, layer, ch in pads:       # 깎을 모서리: 1 = 위 왼쪽, 2 = 위 오른쪽
        p = add_pad(fp, num, x, y, size, shape="rect")
        lset = pcbnew.LSET()
        for l in ((pcbnew.F_Cu, pcbnew.F_Mask, pcbnew.F_Paste) if layer == pcbnew.F_Cu
                  else (pcbnew.B_Cu, pcbnew.B_Mask, pcbnew.B_Paste)):
            lset.AddLayer(l)
        p.SetLayerSet(lset)
        if ch:
            p.SetShape(pcbnew.PAD_SHAPE_CHAMFERED_RECT)
            p.SetChamferRectRatio(0.5)
            p.SetChamferPositions(ch)
    for lay in (pcbnew.F_SilkS, pcbnew.B_SilkS):
        for sx in (-1, 1):
            add_line(fp, lay, [(sx * 7, -7), (sx * 7, -5.5)])
            add_line(fp, lay, [(sx * 7, -7), (sx * 5.5, -7)])
    add_line(fp, pcbnew.F_Fab, rect_pts(-9, -8.5, 9, 8.5), 0.1)
    return fp


def fp_switch_solder_reversible(board, lib, kind):
    """납땜식 MX / Choc v1, 양면 장착: 앞면 핀 + 거울 위치 핀. 같은 번호끼리 같은 넷이라 어느 면에 꽂아도 같다."""
    fp = pcbnew.FOOTPRINT(board)
    if kind == "mx":
        fp.SetFPID(pcbnew.LIB_ID(lib, "SW_MX_Solder_Reversible"))
        add_pad(fp, "", 0, 0, 4.0, 4.0, npth=True)
        for sx in (-1, 1):
            add_pad(fp, "", sx * 5.08, 0, 1.75, 1.75, npth=True)
        pins = [("2", -3.81, -2.54), ("1", 2.54, -5.08), ("1", 3.81, -2.54), ("2", -2.54, -5.08)]
        size, drill, half = 2.2, 1.5, 7
    else:
        fp.SetFPID(pcbnew.LIB_ID(lib, "SW_Choc_Solder_Reversible"))
        add_pad(fp, "", 0, 0, 3.43, 3.43, npth=True)
        for sx in (-1, 1):
            add_pad(fp, "", sx * 5.5, 0, 1.7, 1.7, npth=True)
        pins = [("1", 0, -5.9), ("2", 5.0, -3.8), ("2", -5.0, -3.8)]
        size, drill, half = 2.0, 1.2, 7
    for num, x, y in pins:
        add_pad(fp, num, x, y, size, drill)
    for lay in (pcbnew.F_SilkS, pcbnew.B_SilkS):
        for sx in (-1, 1):
            add_line(fp, lay, [(sx * half, 5.5), (sx * half, half), (sx * 5.5, half)])
            add_line(fp, lay, [(sx * half, -half), (sx * 5.5, -half)])
    return fp


def fp_trrs(board, lib):
    """PJ-320A TRRS 잭, 양면 (redox TRRS-PJ-320A-dual 과 같은 방식): T·R1·R2 핀 열을 가운데(x=0)에 두고
    잭을 앞면은 -2.3, 뒷면은 +2.3 에 놓아 고정 다리 구멍·슬리브 패드만 양쪽에 둔다. 잭 입구는 +y."""
    fp = pcbnew.FOOTPRINT(board)
    fp.SetFPID(pcbnew.LIB_ID(lib, "TRRS_PJ-320A_Reversible"))
    for sx in (-1, 1):
        for y in (1.6, 8.6):
            add_pad(fp, "", sx * 2.3, y, 1.5, 1.5, npth=True)
    for num, x, y in (("R2", 0, 3.2), ("R1", 0, 6.2), ("T", 0, 10.2), ("S", -4.6, 11.3), ("S", 4.6, 11.3)):
        p = add_pad(fp, num, x, y, (1.6, 2.2), 0.9)
        p.SetShape(pcbnew.PAD_SHAPE_OVAL)
    for lay in (pcbnew.F_SilkS, pcbnew.B_SilkS):
        add_line(fp, lay, rect_pts(-6.0, -1.0, 6.0, 13.0))
    return fp


def fp_mj4pp9(board, lib):
    """MJ-4PP-9 TRRS 잭, 양면 (Sofle MJ-4PP-9 와 같은 배치를 가운데 기준으로): 앞·뒷면 장착 핀이 x 거울이고
    같은 번호끼리 같은 넷. 패드는 1.5×2.2 (원본 1.7×2.5 는 4번·1번 사이가 0.05 mm 라 간격 규칙 위반). 잭 입구는 +y."""
    fp = pcbnew.FOOTPRINT(board)
    fp.SetFPID(pcbnew.LIB_ID(lib, "TRRS_MJ-4PP-9_Reversible"))
    for sx in (-1, 1):
        for y in (1.5, 8.5):
            add_pad(fp, "", sx * 0.875, y, 1.2, 1.2, npth=True)
    for num, x, y in (("1", 2.975, 10.3), ("2", 2.975, 6.3), ("3", 2.975, 3.3), ("4", 1.225, 11.8)):
        for sx in (-1, 1):
            p = add_pad(fp, num, sx * x, y, (1.5, 2.2), 1.0)
            p.SetShape(pcbnew.PAD_SHAPE_OVAL)
    for lay in (pcbnew.F_SilkS, pcbnew.B_SilkS):
        add_line(fp, lay, rect_pts(-4.4, -0.8, 4.4, 13.4))
    return fp


def fp_ec11_small(board, lib):
    """EC11E 작은 고정 패드판 (Lotus58 의 Encoder_Alps_EC11E_Small): KiCad EC11E 와 같은 핀 자리, 고정 패드(MP)만
    2.6×1.4 / 슬롯 2.2×1.0 으로 작고 안쪽 (7.5, -2.8)·(7.5, 7.8). MCU 바로 위에 엔코더를 겹쳐 올릴 때."""
    fp = fp_load("Rotary_Encoder", "RotaryEncoder_Alps_EC11E-Switch_Vertical_H20mm", board)
    fp.SetFPID(pcbnew.LIB_ID(lib, "RotaryEncoder_EC11E_Small"))
    for p, y in zip([p for p in fp.Pads() if p.GetNumber() == "MP"], (-2.8, 7.8)):
        p.SetFPRelativePosition(pcbnew.VECTOR2I(MM(7.5), MM(y)))
        p.SetSize(pcbnew.VECTOR2I(MM(2.6), MM(1.4)))
        p.SetDrillShape(pcbnew.PAD_DRILL_SHAPE_OBLONG)
        p.SetDrillSize(pcbnew.VECTOR2I(MM(2.2), MM(1.0)))
    return fp


def fp_battery_pads(board, lib, pitch):
    """배터리 선을 바로 납땜하는 패드 2개 (1 = +, 2 = -), 간격 pitch mm. 스루홀이라 어느 면에서나 납땜."""
    fp = pcbnew.FOOTPRINT(board)
    fp.SetFPID(pcbnew.LIB_ID(lib, f"Battery_Pads_P{pitch:.2f}mm"))
    add_pad(fp, "1", 0, 0, (1.8, 1.8), 0.9, shape="rect")
    add_pad(fp, "2", pitch, 0, 1.8, 0.9)
    for lay in (pcbnew.F_SilkS, pcbnew.B_SilkS):
        add_line(fp, lay, [(-0.4, -1.6), (0.4, -1.6)])          # + 표시
        add_line(fp, lay, [(0, -2.0), (0, -1.2)])
    return fp


def fp_hole(board, lib, d):
    """원본과 같은 지름의 고정용 구멍 (NPTH). KiCad M2/M3 풋프린트보다 둘레 여유가 작아 원본 배치에 그대로 들어간다."""
    fp = pcbnew.FOOTPRINT(board)
    fp.SetFPID(pcbnew.LIB_ID(lib, f"Hole_NPTH_{d:.2f}mm"))
    add_pad(fp, "", 0, 0, d, d, npth=True)
    fp.SetExcludedFromBOM(True)
    return fp


def fp_sk6812mini_e(board, lib):
    """역실장 SK6812MINI-E (스위치 LED 창 아래, 빛이 기판 구멍으로), 양면: 앞·뒷면 패드가 위아래 거울.
    패드 배치·구멍은 Lotus58 MX_SK6812MINI-E_REVERSIBLE 과 같음. 번호 = KiCad LED:SK6812MINI 심볼 (1 DOUT, 2 VSS, 3 DIN, 4 VDD)."""
    fp = pcbnew.FOOTPRINT(board)
    fp.SetFPID(pcbnew.LIB_ID(lib, "LED_SK6812MINI-E_Reversible"))
    for num, x, yf in (("1", -2.64, -0.75), ("4", -2.64, 0.75), ("2", 2.64, -0.75), ("3", 2.64, 0.75)):
        for layer, y in ((pcbnew.F_Cu, yf), (pcbnew.B_Cu, -yf)):     # 뒷면은 위아래가 바뀐 자리
            p = add_pad(fp, num, x, y, (1.52, 0.82), shape="rect")
            lset = pcbnew.LSET()
            for l in ((pcbnew.F_Cu, pcbnew.F_Mask, pcbnew.F_Paste) if layer == pcbnew.F_Cu
                      else (pcbnew.B_Cu, pcbnew.B_Mask, pcbnew.B_Paste)):
                lset.AddLayer(l)
            p.SetLayerSet(lset)
    hole = [(-1.75, -0.92), (-1.05, -1.57), (1.05, -1.57), (1.75, -0.92), (1.75, 0.92), (1.05, 1.57), (-1.05, 1.57),
            (-1.75, 0.92), (-1.75, -0.92)]
    add_line(fp, pcbnew.Edge_Cuts, hole, 0.1)                       # LED 몸통이 들어가는 구멍
    return fp


def fp_slide_switch(board, lib):
    """SPDT 미니 슬라이드(SS12D00G3 등). 핀 간격 2.54 / 3.0 mm 두 종류라 양 끝 핀은 장공으로 둘 다 받는다."""
    fp = pcbnew.FOOTPRINT(board)
    fp.SetFPID(pcbnew.LIB_ID(lib, "SW_Slide_SPDT_P2.54-3.0mm"))
    add_pad(fp, "2", 0, 0, 1.7, 0.9)                     # 공통 (KiCad Switch:SW_SPDT 핀 번호와 같게)
    for num, x in (("1", -2.77), ("3", 2.77)):
        p = add_pad(fp, num, x, 0, (2.5, 1.7), 0.9)
        p.SetShape(pcbnew.PAD_SHAPE_OVAL)
        p.SetDrillShape(pcbnew.PAD_DRILL_SHAPE_OBLONG)
        p.SetDrillSize(pcbnew.VECTOR2I(MM(1.5), MM(0.9)))
    for lay in (pcbnew.F_SilkS, pcbnew.B_SilkS):
        add_line(fp, lay, rect_pts(-4.4, -2.0, 4.4, 2.0))
    return fp


# Cherry MX PCB 마운트 스태빌라이저 구멍 (스위치 중심 기준, y 아래 +): 와이어 반대쪽 위 Ø3.048 (0.120") 은 y = -6.985 (0.275"),
# 와이어 쪽 아래 Ø3.988 (0.157") 은 y = +8.255 (0.325"), 좌우 x = ±간격 (model.STAB_SPACING). Cherry MX 데이터시트 치수
# (KiCad SW_Cherry_MX_2.00u_PCB 는 Ø3.05 / Ø4.0 를 -7.0 / +8.24 에 — 0.02 mm 안에서 같음).
STAB_SMALL, STAB_LARGE = (3.048, -6.985), (3.988, 8.255)


def add_stab(fp, st):
    """스위치 풋프린트에 스탭 NPTH 구멍 4개 (+ F.Fab 표시)를 넣고 이름에 _Stab<길이>u(V) 를 붙인다.
    가로 스탭은 좌우 대칭이라 리버서블(뒤집어 x 거울) 그대로 맞는다. 세로 스탭(키 90° 회전 = 작은 구멍이 왼쪽)은 거울이면
    작은·큰 구멍 x 가 바뀌므로 리버서블 보드에선 두 자리(-6.985 ~ -8.255)를 잇는 Ø3.988 장공으로 양쪽을 다 받는다."""
    s = st["spacing"]
    rot = (lambda x, y: (y, -x)) if st["vertical"] else (lambda x, y: (x, y))      # model.rotate(x, y, 90)
    if st["vertical"] and st["reversible"]:
        y0, y1 = STAB_SMALL[1], STAB_LARGE[1]
        for sx in (-1, 1):
            for sy in (-1, 1):       # 회전 후 x = sy·(6.985~8.255) 장공, y = ∓간격
                cx, cy = rot(sx * s, sy * (abs(y0) + y1) / 2)
                ln = STAB_LARGE[0] + (y1 - abs(y0))
                p = add_pad(fp, "", cx, cy, (ln, STAB_LARGE[0]), STAB_LARGE[0], npth=True)
                p.SetShape(pcbnew.PAD_SHAPE_OVAL)
                p.SetDrillShape(pcbnew.PAD_DRILL_SHAPE_OBLONG)
                p.SetDrillSize(pcbnew.VECTOR2I(MM(ln), MM(STAB_LARGE[0])))
    else:
        for sx in (-1, 1):
            for d, y in (STAB_SMALL, STAB_LARGE):
                add_pad(fp, "", *rot(sx * s, y), d, d, npth=True)
    for sx in (-1, 1):            # 스탭 몸통 자리 (Cherry 6.65 × 12.3, 플레이트 컷아웃과 같은 크기)
        add_line(fp, pcbnew.F_Fab, [rot(sx * s + x, y) for x, y in rect_pts(-3.325, -5.53, 3.325, 6.77)], 0.1)
    name = fp.GetFPID().GetLibItemName().wx_str()
    tag = f"_Stab{st['label']}" + ("V" if st["vertical"] else "") + ("R" if st["vertical"] and st["reversible"] else "")
    fp.SetFPID(pcbnew.LIB_ID(fp.GetFPID().GetLibNickname().wx_str(), name + tag))
    return fp


def fp_load(lib, name, board):
    fp = pcbnew.FootprintLoad(str(KICAD_FP / f"{lib}.pretty"), name)
    assert fp is not None, name
    fp.SetFPID(pcbnew.LIB_ID(lib, name))     # 라이브러리 별칭 유지 (회로도 Footprint 필드와 맞춤)
    return fp


def fp_jumper(board, lib):
    """KiCad 솔더 점퍼에서 실크를 뺀 것 (MCU 아래 좁은 자리)."""
    fp = fp_load("Jumper", "SolderJumper-2_P1.3mm_Open_Pad1.0x1.5mm", board)
    for g in list(fp.GraphicalItems()):
        if g.GetLayer() in (pcbnew.F_SilkS, pcbnew.B_SilkS):
            fp.Remove(g)
    fp.SetFPID(pcbnew.LIB_ID(lib, "SolderJumper-2_P1.3mm_Open_NoSilk"))
    return fp


def make_fp(q, board, m):
    lib = m["name"]
    if q["fp"][0] == "kicad":
        return fp_load(q["fp"][1], q["fp"][2], board)
    if q.get("stab"):             # 2u 이상 MX 키: 스위치 + 스탭 구멍 변형
        return add_stab(make_fp(dict(q, stab=None), board, m), q["stab"])
    return {"mx_hotswap_reversible": lambda: fp_mx_hotswap_reversible(board, lib),
            "choc_hotswap_reversible": lambda: fp_choc_hotswap_reversible(board, lib),
            "mx_hotswap": lambda: fp_hotswap_single(board, lib, "mx"),
            "choc_hotswap": lambda: fp_hotswap_single(board, lib, "choc"),
            "mx_solder_reversible": lambda: fp_switch_solder_reversible(board, lib, "mx"),
            "choc_solder_reversible": lambda: fp_switch_solder_reversible(board, lib, "choc"),
            "trrs": lambda: fp_trrs(board, lib),
            "mj4pp9": lambda: fp_mj4pp9(board, lib),
            "battery_pads": lambda: fp_battery_pads(board, lib, q.get("pitch", 2.54)),
            "hole": lambda: fp_hole(board, lib, q.get("hole_d", 2.2)),
            "sk6812mini_e": lambda: fp_sk6812mini_e(board, lib),
            "mcu": lambda: fp_mcu(board, lib, m["mcu"], m["fpads"]),
            "slide_spdt": lambda: fp_slide_switch(board, lib),
            "jumper": lambda: fp_jumper(board, lib),
            "ec11_small": lambda: fp_ec11_small(board, lib)}[q["fp"][1]]()


# ---------------------------------------------------------------- 보드
def poly_rect(x0, y0, x1, y1):
    s = pcbnew.SHAPE_POLY_SET()
    s.NewOutline()
    for x, y in ((x0, y0), (x1, y0), (x1, y1), (x0, y1)):
        s.Append(MM(x + OX), MM(y + OY))
    return s


def key_poly(k, ux, uy, margin=0.0):
    """키캡 사각형 (w × h 키 단위 + 여백, 키 중심 기준 키 각도로 회전). 보드 외곽·플레이트가 같이 쓴다."""
    hw, hh = k.get("w", 1.0) * ux / 2 + margin, k.get("h", 1.0) * uy / 2 + margin
    sq = poly_rect(k["x"] - hw, k["y"] - hh, k["x"] + hw, k["y"] + hh)
    if k["rot"]:
        sq.Rotate(pcbnew.EDA_ANGLE(k["rot"], pcbnew.DEGREES_T), V(k["x"], k["y"]))
    return sq


def outline_of(m):
    """board.outline(점 목록)이 있으면 그대로. 없으면 키캡 사각형(w × h) + 추가 상자의 합집합을 부풀렸다 줄여 모서리를 둥글게."""
    out = pcbnew.SHAPE_POLY_SET()
    if m["board"].get("outline"):
        out.NewOutline()
        for x, y in m["board"]["outline"]:
            out.Append(MM(x + OX), MM(y + OY))
        return out
    u = m["layout"].get("unit", 19.05)
    ux, uy = (u, u) if isinstance(u, (int, float)) else u
    for k in m["keys"]:
        out.BooleanAdd(key_poly(k, ux, uy))
    for box in m["board"].get("outline_boxes", []):
        out.BooleanAdd(poly_rect(*box))
    grow, shrink = m["board"].get("outline_round", [4.0, 3.0])
    out.Inflate(MM(grow), pcbnew.CORNER_STRATEGY_ROUND_ALL_CORNERS, MM(0.02))
    out.Inflate(MM(-shrink), pcbnew.CORNER_STRATEGY_ROUND_ALL_CORNERS, MM(0.02))
    out.Simplify()
    if out.OutlineCount() != 1:
        raise ValueError(f"키 외곽이 {out.OutlineCount()}조각으로 떨어짐 — board.outline_boxes 로 이어 주세요")
    return out


def nudge_diodes(board, outline, clr=0.2):
    """다이오드 패드가 다른 넷 패드·구멍에 붙으면 조금씩(0.4~2 mm, 8 방향) 옮겨 처음으로 비는 자리에 둔다.
    가져온 보드에서 원본 소켓보다 우리 소켓 패드가 커서 생기는 단락을 없앤다. 반환: 옮긴 다이오드 수."""
    inner = pcbnew.SHAPE_POLY_SET(outline)
    inner.Inflate(MM(-0.3), pcbnew.CORNER_STRATEGY_ROUND_ALL_CORNERS, MM(0.02))
    others = {}
    for f in board.GetFootprints():
        for p in f.Pads():
            for L in (pcbnew.F_Cu, pcbnew.B_Cu):
                if p.IsOnLayer(L) or p.GetAttribute() == pcbnew.PAD_ATTRIB_NPTH:
                    others.setdefault(L, []).append((f, p))

    def court(f):
        f.BuildCourtyardCaches()
        return [(L, f.GetCourtyard(L)) for L in (pcbnew.F_CrtYd, pcbnew.B_CrtYd) if f.GetCourtyard(L).OutlineCount()]

    def bad(fp, strict=True):
        if strict and fp.GetReference().startswith("J"):     # MCU 점퍼는 다른 부품 마당(courtyard)과도 안 겹치게 (원본 전원 스위치 자리 등)
            mine = court(fp)
            for f2 in board.GetFootprints():
                if f2 is fp or re.match(r"^(J[LRP]\w*[FB]|U\d+)$", f2.GetReference()) or                         not f2.GetBoundingBox().Intersects(fp.GetBoundingBox()):     # 점퍼끼리·MCU 와는 원래 붙어 있음
                    continue
                for L, c2 in court(f2):
                    for L1, c1 in mine:
                        if L1 == L and c1.Collide(c2.Outline(0), 0):
                            return True
        for p in fp.Pads():
            if not inner.Contains(p.GetPosition()):
                return True
            for L in (pcbnew.F_Cu, pcbnew.B_Cu):
                if not p.IsOnLayer(L):
                    continue
                sh = p.GetEffectiveShape(L)
                bb = p.GetBoundingBox()
                bb.Inflate(MM(clr))
                for f2, q in others.get(L, []):
                    if f2 is fp or (q.GetNetname() and q.GetNetname() == p.GetNetname()) or not q.GetBoundingBox().Intersects(bb):
                        continue
                    if sh.Collide(q.GetEffectiveShape(L), MM(clr)):
                        return True
        return False

    moved = 0
    for fp in board.GetFootprints():
        if not re.match(r"^(D\d+|DE\d+|J[LRP]\w*[FB])$", fp.GetReference()) or not bad(fp):     # 다이오드·MCU 점퍼
            continue
        home = fp.GetPosition()
        rs = (0.4, 0.8, 1.2, 1.6, 2.0) + ((2.5, 3.0, 3.5) if fp.GetReference().startswith("J") else ())
        spots = [home + pcbnew.VECTOR2I(MM(r * math.cos(math.radians(a))), MM(r * math.sin(math.radians(a))))
                 for r in rs for a in range(0, 360, 45)]
        for strict in (True, False):      # 마당까지 비는 자리 → 없으면 패드만 비는 자리 (단락이 먼저)
            if not strict and not bad(fp.SetPosition(home) or fp, False):
                break
            hit = next((q for q in spots if not bad(fp.SetPosition(q) or fp, strict)), None)
            if hit is not None:
                fp.SetPosition(hit)
                moved += 1
                break
        else:
            fp.SetPosition(home)
    return moved


def silk_cleanup(board, outline, edge=0.3, clr=0.15):
    """실크 정리: 외곽 가장자리에 걸치거나, 다른 부품 패드 위에 있거나, 다른 부품 실크와 겹치는 실크를 뺀다
    (선·사각형은 지우고 참조번호 글자는 숨김). 실크는 표시용이라 빼도 동작과 무관.
    반환: (정리한 개수, 선을 지운 풋프린트 참조번호 집합 — 라이브러리와 달라지므로 따로 저장해야 함)."""
    inner = pcbnew.SHAPE_POLY_SET(outline)
    inner.Inflate(MM(-edge), pcbnew.CORNER_STRATEGY_ROUND_ALL_CORNERS, MM(0.02))
    holes = []                # 안쪽 구멍(LED 창 등) 테두리 상자 + 여유 — 글자 상자가 걸치면 정리
    for i in range(outline.OutlineCount()):
        for j in range(outline.HoleCount(i)):
            hb = outline.Hole(i, j).BBox()
            hb.Inflate(MM(edge))
            holes.append(hb)
    copper = {pcbnew.F_SilkS: pcbnew.F_Cu, pcbnew.B_SilkS: pcbnew.B_Cu}
    pads = {L: [(f, p, p.GetEffectiveShape(c), p.GetBoundingBox()) for f in board.GetFootprints() for p in f.Pads()
                if p.IsOnLayer(c) or p.GetAttribute() == pcbnew.PAD_ATTRIB_NPTH] for L, c in copper.items()}
    items = []
    for f in board.GetFootprints():
        for g in f.GraphicalItems():
            if g.GetLayer() in copper and g.Type() == pcbnew.PCB_SHAPE_T:
                items.append((f, g, "shape"))
            elif g.GetLayer() in copper and g.Type() == pcbnew.PCB_TEXT_T:      # 풋프린트 안 글자 (다이오드 "K" 등)
                items.append((f, g, "ftext"))
        if f.Reference().IsVisible() and f.Reference().GetLayer() in copper:
            items.append((f, f.Reference(), "text"))
    for t in board.GetDrawings():
        if t.GetLayer() in copper and t.Type() == pcbnew.PCB_TEXT_T:
            items.append((None, t, "board_text"))
    removed, kept, changed = 0, [], set()
    for f, g, kind in items:
        L = g.GetLayer()
        sh = g.GetEffectiveShape(L)
        bb = g.GetBoundingBox()
        corners = [pcbnew.VECTOR2I(x, y) for x in (bb.GetLeft(), bb.GetRight()) for y in (bb.GetTop(), bb.GetBottom())]
        pts = [g.GetStart(), g.GetEnd()] if kind == "shape" and g.GetShape() == pcbnew.SHAPE_T_SEGMENT else corners
        bad = not all(inner.Contains(q) for q in pts) or any(hb.Intersects(bb) for hb in holes)
        if not bad:
            for pf, pd, ps, pb in pads[L]:
                if pf is not f and pb.Intersects(bb) and sh.Collide(ps, MM(clr)):
                    bad = True
                    break
        if not bad:
            for f2, g2, sh2, bb2 in kept:
                if f2 is not f and f2 is not None and f is not None and g2.GetLayer() == L and bb2.Intersects(bb)                         and sh.Collide(sh2, MM(clr)):
                    bad = True
                    break
        if not bad:
            kept.append((f, g, sh, bb))
            continue
        removed += 1
        if kind == "text":
            g.SetVisible(False)
        elif kind in ("shape", "ftext"):
            f.Remove(g)
            changed.add(f.GetReference())
        else:
            board.Remove(g)
    return removed, changed


def add_keepouts(board, keepouts):
    """route.keepout → KiCad 규칙 영역 (트랙·비아·면 금지). KiCad DRC 가 검사하고 라우터는 장애물로 읽는다."""
    for i, k in enumerate(keepouts):
        z = pcbnew.ZONE(board)
        z.SetIsRuleArea(True)
        z.SetZoneName(f"keepout_{i + 1}")
        z.SetDoNotAllowTracks(k["tracks"])
        z.SetDoNotAllowVias(k["vias"])
        z.SetDoNotAllowZoneFills(k["pour"])
        z.SetDoNotAllowPads(False)
        z.SetDoNotAllowFootprints(False)
        ls = pcbnew.LSET()
        for s in ("F", "B") if k["layers"] == "both" else (k["layers"],):
            ls.AddLayer(pcbnew.F_Cu if s == "F" else pcbnew.B_Cu)
        z.SetLayerSet(ls)
        o = z.Outline()
        o.NewOutline()
        for x, y in k["poly"]:
            o.Append(MM(x + OX), MM(y + OY))
        board.Add(z)


def write(m, out_dir, sym_pins):
    """반환 fpids = {참조번호: ('lib:이름', BOM 포함)}. sym_pins: {참조번호: {번호: 핀 이름}} — 연결 없는 패드 넷 이름을 회로도와 같게 만든다."""
    name = m["name"]
    pcb_path = out_dir / f"{name}.kicad_pcb"
    pcbnew.KIID.SeedGenerator(zlib.crc32(name.encode()))     # UUID 고정: 같은 설정이면 같은 파일 (KiCad 는 UUID 순으로 저장)
    board = pcbnew.NewBoard(str(pcb_path))
    ds = board.GetDesignSettings()
    ds.SetCopperLayerCount(2)
    ds.m_TrackMinWidth = MM(0.2)
    ds.m_MinClearance = MM(0.2)
    ds.m_ViasMinSize = MM(0.5)
    ds.m_MinThroughDrill = MM(0.3)
    ds.m_HoleClearance = MM(0.25)
    ds.m_CopperEdgeClearance = MM(0.3)
    nc = ds.m_NetSettings.GetDefaultNetclass()
    nc.SetClearance(MM(0.2))
    nc.SetTrackWidth(MM(0.25))
    nc.SetViaDiameter(MM(0.6))
    nc.SetViaDrill(MM(0.3))
    # 전원 넷은 굵게: "Power" 넷클래스 (트랙 폭만 다름) + 이름 패턴으로 묶음 → .kicad_pro 의 net_settings 에 저장,
    # 라우터가 이 폭으로 깔고 KiCad 대화식 배선도 같은 폭을 쓴다
    from router import POWER_NETS, POWER_W
    pw = float(m.get("route", {}).get("power_width", POWER_W))
    if pw > 0.25:
        pnc = pcbnew.NETCLASS("Power")
        pnc.SetDescription("전원 넷 (splitgen)")
        pnc.SetClearance(MM(0.2))
        pnc.SetTrackWidth(MM(pw))
        pnc.SetViaDiameter(MM(0.6))
        pnc.SetViaDrill(MM(0.3))
        ds.m_NetSettings.SetNetclass("Power", pnc)
        for n in POWER_NETS:
            ds.m_NetSettings.SetNetclassPatternAssignment(n, "Power")

    nets = {}

    def net(n):
        if n not in nets:
            ni = pcbnew.NETINFO_ITEM(board, n)
            board.Add(ni)
            nets[n] = ni
        return nets[n]

    from kicad_sch import sym_uuid
    fpids = {}
    for q in m["parts"]:
        fp = make_fp(q, board, m)
        ref = q["ref"]
        fp.SetReference(ref)
        fp.SetPath(pcbnew.KIID_PATH(f"/{sym_uuid(ref)}"))
        fp.SetSheetname("/")
        fp.SetSheetfile(f"{name}.kicad_sch")
        fp.SetValue(q["value"])
        fp.Value().SetVisible(False)
        fp.Reference().SetTextSize(pcbnew.VECTOR2I(MM(1.0), MM(1.0)))
        fp.Reference().SetTextThickness(MM(0.16))          # JLCPCB 실크 최소 선폭 0.153 mm
        board.Add(fp)
        x, y = q["at"]
        fp.SetPosition(V(x, y))
        if q["back"]:
            fp.Flip(V(x, y), pcbnew.FLIP_DIRECTION_LEFT_RIGHT)
        fp.SetOrientationDegrees(q["rot"])
        if q["ref_offset"]:
            fp.Reference().SetPosition(V(x + q["ref_offset"][0], y + q["ref_offset"][1]))
        if q["ref_hidden"]:
            fp.Reference().SetVisible(False)
        if q["kind"] == "hole":
            fp.SetExcludedFromBOM(True)
        for p in fp.Pads():
            num = p.GetNumber()
            if not num or (num not in q["nets"] and num not in sym_pins[ref]):
                continue          # 심볼에 없는 고정용 패드 (MSK12C02 의 SH 등): 넷 없음
            n = q["nets"].get(num)
            if n is None:
                pin = sym_pins[ref][num].replace("/", "{slash}")
                n = f"unconnected-({ref}-{pin}-Pad{num})" if pin else f"unconnected-({ref}-Pad{num})"
            p.SetNet(net(n))
        fpid = fp.GetFPID()
        fpids[ref] = (f"{fpid.GetLibNickname().wx_str()}:{fpid.GetLibItemName().wx_str()}", not fp.IsExcludedFromBOM())

    outline = outline_of(m)
    if not m["board"].get("outline"):      # 자동 외곽: 회전한 키 모서리 밖으로 나간 패드도 덮도록 패드 + 0.8 mm 를 더한다
        extra = pcbnew.SHAPE_POLY_SET()
        for fp in board.GetFootprints():
            for p in fp.Pads():
                if p.GetAttribute() == pcbnew.PAD_ATTRIB_NPTH and fp.GetReference().startswith("H"):
                    continue
                p.TransformShapeToPolygon(extra, pcbnew.F_Cu if p.IsOnLayer(pcbnew.F_Cu) else pcbnew.B_Cu, MM(0.8), MM(0.02),
                                          pcbnew.ERROR_OUTSIDE)
        merged = pcbnew.SHAPE_POLY_SET(outline)
        merged.BooleanAdd(extra)
        merged.Simplify()
        # 바깥 윤곽만 (합칠 때 생기는 안쪽 구멍은 버린다 — Edge.Cuts 자기 교차 방지). 떨어진 패드 섬은 버리고 알린다
        anchor = outline.Outline(0).CPoint(0)
        main = [i for i in range(merged.OutlineCount()) if merged.Outline(i).PointInside(anchor) or
                merged.Outline(i).PointOnEdge(anchor)]
        i0 = main[0] if main else max(range(merged.OutlineCount()), key=lambda i: merged.Outline(i).Area())
        if merged.OutlineCount() > 1:
            far = sorted({fp.GetReference() for fp in board.GetFootprints() for p in fp.Pads()
                          if not merged.Outline(i0).PointInside(p.GetPosition())})
            print(f"경고: 키 외곽에서 떨어진 패드 — 기판 밖에 남음: {', '.join(far[:8])} (board.outline_boxes 로 덮어 주세요)")
        outline = pcbnew.SHAPE_POLY_SET()
        outline.AddOutline(merged.Outline(i0))
    bb = outline.BBox()
    bw, bh = pcbnew.ToMM(bb.GetWidth()), pcbnew.ToMM(bb.GetHeight())
    edge = pcbnew.PCB_SHAPE(board, pcbnew.SHAPE_T_POLY)
    edge.SetPolyShape(outline)
    edge.SetLayer(pcbnew.Edge_Cuts)
    edge.SetWidth(MM(0.1))
    edge.SetFilled(False)
    board.Add(edge)
    add_keepouts(board, m.get("route", {}).get("keepout", []))
    hints = out_dir / f"{name}.route.json"        # 넷별 층 선호 → 라우터 (router.py 는 PCB 만 읽으므로 옆 파일로)
    prefer = m.get("route", {}).get("prefer", {})
    if prefer:
        hints.write_text(json.dumps({"prefer": prefer}, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    elif hints.exists():
        hints.unlink()

    # 실크 글자: {name} {version} {side}(LEFT/RIGHT) 치환, side = both | F | B
    for t in m["silk"]:
        sides = {"both": ("F", "B"), "F": ("F",), "B": ("B",)}[t.get("side", "both" if m["reversible"] else "F")]
        for s in sides:
            lay = pcbnew.F_SilkS if s == "F" else pcbnew.B_SilkS
            txt = pcbnew.PCB_TEXT(board)
            txt.SetText(t["text"].replace("{name}", name).replace("{version}", m["version"])     # { 가 든 글자도 안전
                        .replace("{side}", "LEFT" if s == "F" else "RIGHT"))
            txt.SetLayer(lay)
            size = t.get("size", 1.0)
            txt.SetTextSize(pcbnew.VECTOR2I(MM(size), MM(size)))
            txt.SetTextThickness(MM(max(0.16, size * 0.15)))
            txt.SetPosition(V(*t["at"]))
            if s == "B":
                txt.SetMirrored(True)
            board.Add(txt)

    m["diodes_nudged"] = nudge_diodes(board, outline)
    full = pcbnew.SHAPE_POLY_SET()        # 안쪽 구멍(LED 창 등)까지 포함한 기판 모양으로 실크 정리
    board.GetBoardPolygonOutlines(full, True)
    m["silk_removed"], changed = silk_cleanup(board, full if full.OutlineCount() else outline)
    variants = []          # 실크를 깎은 풋프린트 → 프로젝트 라이브러리에 '<이름>_<참조>' 로 (라이브러리 불일치 방지)
    for fp in board.GetFootprints():
        ref = fp.GetReference()
        if ref in changed:
            vname = f"{fp.GetFPID().GetLibItemName().wx_str()}_{ref}"
            fp.SetFPID(pcbnew.LIB_ID(name, vname))
            fpids[ref] = (f"{name}:{vname}", fpids[ref][1])
            v = pcbnew.FOOTPRINT(fp)
            if v.IsFlipped():
                v.Flip(v.GetPosition(), pcbnew.FLIP_DIRECTION_LEFT_RIGHT)
            v.SetOrientationDegrees(0)
            v.SetPosition(pcbnew.VECTOR2I(0, 0))
            variants.append(v)
    pcbnew.SaveBoard(str(pcb_path), board)

    # 사용자 풋프린트 라이브러리
    lib = out_dir / f"{name}.pretty"
    lib.mkdir(exist_ok=True)
    io = pcbnew.PCB_IO_MGR.FindPlugin(pcbnew.PCB_IO_MGR.KICAD_SEXP)
    done = set()
    for q in m["parts"]:          # 같은 종류라도 크기 다른 변형(구멍 지름·패드 간격)은 이름이 달라 따로 저장
        if q["fp"][0] == "custom":
            fp = make_fp(q, board, m)
            nm = fp.GetFPID().GetLibItemName().wx_str()
            if nm not in done:
                done.add(nm)
                io.FootprintSave(str(lib), fp)
    for v in variants:
        io.FootprintSave(str(lib), v)
    (out_dir / "fp-lib-table").write_text(
        f'(fp_lib_table\n  (version 7)\n  (lib (name "{name}")(type "KiCad")(uri "${{KIPRJMOD}}/{name}.pretty")(options "")(descr "{name}"))\n)\n',
        encoding="utf-8")

    pts = outline.Outline(0)
    poly = [[round(pcbnew.ToMM(pts.CPoint(i).x) - OX, 3), round(pcbnew.ToMM(pts.CPoint(i).y) - OY, 3)]
            for i in range(pts.PointCount())]
    return fpids, (bw, bh), poly
