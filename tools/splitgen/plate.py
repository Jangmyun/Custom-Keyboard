"""스위치 플레이트(상판): 키 둘레 외곽 + 키마다 스위치 컷아웃 + 판 안에 드는 PCB 고정 구멍. KiCad 파이썬 필요.

- 외곽: 키 1u 사각형(+여백)의 합집합을 둥글게 (MCU·리셋 자리는 덮지 않음 — 키 높이 부품과 부딪히지 않게)
- 컷아웃: MX 14.0 mm, Choc 13.8 mm 정사각 (키와 함께 회전), 모서리 0.5 mm 둥글게 (레이저·밀링 공구 반경)
- 2u 이상 MX 키: Cherry 규격 스탭 컷아웃 (swillkb kb_builder 의 "cherry spec" 모양)을 스위치 컷아웃과 이어서
- 구멍: board.holes 중 판 안쪽(가장자리에서 1 mm 이상)인 것만, 같은 지름
출력: <name>_plate.kicad_pcb, <name>_plate.dxf (레이저·CNC), --gerber 면 <name>_plate_gerber.zip (FR4 판 주문)
"""
import math

import pcbnew

from kicad_pcb import MM, OX, OY, V, poly_rect
from model import stab_of

CUT = {"mx": 14.0, "choc": 13.8}


def cut_poly(x, y, rot, size, r=0.5):
    """둥근 모서리 정사각 컷아웃 다각형 (키 각도로 회전)."""
    s = pcbnew.SHAPE_POLY_SET()
    h = size / 2 - r
    s.NewOutline()
    pts = []
    for cx, cy, a0 in ((h, -h, -90), (h, h, 0), (-h, h, 90), (-h, -h, 180)):
        for k in range(5):
            a = math.radians(a0 + k * 22.5)
            pts.append((cx + r * math.cos(a), cy + r * math.sin(a)))
    a = math.radians(rot)
    for px, py in pts:
        qx = px * math.cos(a) + py * math.sin(a)
        qy = -px * math.sin(a) + py * math.cos(a)
        s.Append(MM(x + qx + OX), MM(y + qy + OY))
    return s


def _rects(rs, x, y, rot):
    """[(x0, y0, x1, y1)] 로컬 사각형들 → 키 위치·각도로 옮긴 합집합 SHAPE_POLY_SET."""
    a = math.radians(rot)
    s = pcbnew.SHAPE_POLY_SET()
    for x0, y0, x1, y1 in rs:
        r = pcbnew.SHAPE_POLY_SET()
        r.NewOutline()
        for px, py in ((x0, y0), (x1, y0), (x1, y1), (x0, y1)):
            r.Append(MM(x + px * math.cos(a) + py * math.sin(a) + OX), MM(y - px * math.sin(a) + py * math.cos(a) + OY))
        s.BooleanAdd(r)
    return s


def stab_rects(st):
    """Cherry 규격 스탭 컷아웃 (스위치 중심 기준, y 아래 +, swillkb kb_builder cherry spec 과 같은 치수):
    스탭마다 6.65 × 12.3 (y -5.53 ~ 6.77) + 바깥쪽 옆 홈 0.875 × 2.8 (y -2.3 ~ 0.5) + 아래 와이어 홈 3.3 × 1.2 (~ 7.97),
    스위치 컷아웃(±7)과 잇는 통로: 2~2.75u 는 y -4.73 ~ 5.97, 3u 이상은 y -2.3 ~ 2.3.
    세로 스탭은 90° 돌리고, 리버서블이면 뒤집은 판(x 거울)에서도 맞도록 거울 모양을 겹친다 (스탭 둘레 1.24 mm 여유)."""
    s = st["spacing"]
    rs = []
    for sx in (-1, 1):
        for x0, y0, x1, y1 in ((s - 3.325, -5.53, s + 3.325, 6.77), (s + 3.2, -2.3, s + 4.2, 0.5), (s - 1.65, 6.6, s + 1.65, 7.97),
                               ((6.9, -4.73, s - 3.2, 5.97) if s < 15 else (6.9, -2.3, s - 3.2, 2.3))):
            rs.append((min(sx * x0, sx * x1), y0, max(sx * x0, sx * x1), y1))
    if st["vertical"]:
        if st["reversible"]:
            rs += [(x0, -y1, x1, -y0) for x0, y0, x1, y1 in rs]
        rs = [(y0, -x1, y1, -x0) for x0, y0, x1, y1 in rs]          # model.rotate(x, y, 90): (x, y) → (y, -x)
    return rs


def write(m, out_dir, margin=0.5, holes_d=2.2):
    """반환: (판 파일 경로, 판 크기 (w, h), 컷아웃 수, 판에 넣은 구멍 수)."""
    name = m["name"]
    u = m["layout"].get("unit", 19.05)
    ux, uy = (u, u) if isinstance(u, (int, float)) else u
    kind = "choc" if m["switch"].startswith("choc") else "mx"
    board = pcbnew.NewBoard(str(out_dir / f"{name}_plate.kicad_pcb"))
    outline = pcbnew.SHAPE_POLY_SET()
    for k in m["keys"]:
        hw, hh = ux * k.get("w", 1.0) / 2, uy * k.get("h", 1.0) / 2      # 넓은 키(2u 이상 등)는 키 크기만큼
        sq = poly_rect(k["x"] - hw - margin, k["y"] - hh - margin, k["x"] + hw + margin, k["y"] + hh + margin)
        if k["rot"]:
            sq.Rotate(pcbnew.EDA_ANGLE(k["rot"], pcbnew.DEGREES_T), V(k["x"], k["y"]))
        outline.BooleanAdd(sq)
    outline.Inflate(MM(3.0), pcbnew.CORNER_STRATEGY_ROUND_ALL_CORNERS, MM(0.02))
    outline.Inflate(MM(-3.0), pcbnew.CORNER_STRATEGY_ROUND_ALL_CORNERS, MM(0.02))
    outline.Simplify()
    plate = pcbnew.SHAPE_POLY_SET()
    for i in range(outline.OutlineCount()):       # 섬(떨어진 엄지 무리 등)도 모두, 안쪽 구멍은 버림
        plate.AddOutline(outline.Outline(i))
    edge = pcbnew.PCB_SHAPE(board, pcbnew.SHAPE_T_POLY)
    edge.SetPolyShape(plate)
    edge.SetLayer(pcbnew.Edge_Cuts)
    edge.SetWidth(MM(0.1))
    edge.SetFilled(False)
    board.Add(edge)
    cuts, nstab = [], 0
    for k in m["keys"]:
        cp = cut_poly(k["x"], k["y"], k["rot"], CUT[kind])
        st = stab_of(k, m["switch"])
        if st:
            cp.BooleanAdd(_rects(stab_rects(dict(st, reversible=m["reversible"])), k["x"], k["y"], k["rot"]))
            cp.Simplify()
            nstab += 1
        cuts.append(cp)
        c = pcbnew.PCB_SHAPE(board, pcbnew.SHAPE_T_POLY)
        c.SetPolyShape(cp)
        c.SetLayer(pcbnew.Edge_Cuts)
        c.SetWidth(MM(0.1))
        c.SetFilled(False)
        board.Add(c)
    inner = pcbnew.SHAPE_POLY_SET(plate)
    inner.Inflate(MM(-1.0), pcbnew.CORNER_STRATEGY_ROUND_ALL_CORNERS, MM(0.02))
    nh = 0
    for h in m["board"].get("holes", []):
        d = h[2] if len(h) > 2 else holes_d
        p = V(h[0], h[1])
        if not inner.Contains(p):
            continue
        # 컷아웃과 겹치는 구멍은 뺀다 (키 사이 좁은 곳)
        if any(math.hypot(h[0] - k["x"], h[1] - k["y"]) < CUT[kind] / 2 + d / 2 + 0.5 for k in m["keys"]) or \
                any(cp.Collide(p, MM(d / 2 + 0.5)) for cp in cuts):
            continue
        c = pcbnew.PCB_SHAPE(board, pcbnew.SHAPE_T_CIRCLE)
        c.SetCenter(p)
        c.SetEnd(V(h[0] + d / 2, h[1]))
        c.SetLayer(pcbnew.Edge_Cuts)
        c.SetWidth(MM(0.1))
        board.Add(c)
        nh += 1
    path = out_dir / f"{name}_plate.kicad_pcb"
    pcbnew.SaveBoard(str(path), board)
    bb = plate.BBox()
    m["plate_stabs"] = nstab
    return path, (pcbnew.ToMM(bb.GetWidth()), pcbnew.ToMM(bb.GetHeight())), len(m["keys"]), nh
