"""스위치 플레이트(상판): 키 둘레 외곽 + 키마다 스위치 컷아웃 + 판 안에 드는 PCB 고정 구멍. KiCad 파이썬 필요.

- 외곽: 키 1u 사각형(+여백)의 합집합을 둥글게 (MCU·리셋 자리는 덮지 않음 — 키 높이 부품과 부딪히지 않게)
- 컷아웃: MX 14.0 mm, Choc 13.8 mm 정사각 (키와 함께 회전), 모서리 0.5 mm 둥글게 (레이저·밀링 공구 반경)
- 구멍: board.holes 중 판 안쪽(가장자리에서 1 mm 이상)인 것만, 같은 지름
출력: <name>_plate.kicad_pcb, <name>_plate.dxf (레이저·CNC), --gerber 면 <name>_plate_gerber.zip (FR4 판 주문)
"""
import math

import pcbnew

from kicad_pcb import MM, OX, OY, V, poly_rect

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


def plate_outline(m, margin=0.5):
    """판 외곽 (섬 포함, 안쪽 구멍 없음). 구멍 자동 배치(holes.py)도 같은 모양으로 판 안쪽인지 본다."""
    u = m["layout"].get("unit", 19.05)
    ux, uy = (u, u) if isinstance(u, (int, float)) else u
    outline = pcbnew.SHAPE_POLY_SET()
    for k in m["keys"]:
        sq = poly_rect(k["x"] - ux / 2 - margin, k["y"] - uy / 2 - margin, k["x"] + ux / 2 + margin, k["y"] + uy / 2 + margin)
        if k["rot"]:
            sq.Rotate(pcbnew.EDA_ANGLE(k["rot"], pcbnew.DEGREES_T), V(k["x"], k["y"]))
        outline.BooleanAdd(sq)
    outline.Inflate(MM(3.0), pcbnew.CORNER_STRATEGY_ROUND_ALL_CORNERS, MM(0.02))
    outline.Inflate(MM(-3.0), pcbnew.CORNER_STRATEGY_ROUND_ALL_CORNERS, MM(0.02))
    outline.Simplify()
    plate = pcbnew.SHAPE_POLY_SET()
    for i in range(outline.OutlineCount()):       # 섬(떨어진 엄지 무리 등)도 모두, 안쪽 구멍은 버림
        plate.AddOutline(outline.Outline(i))
    return plate


def hole_ok(m, x, y, d):
    """구멍이 스위치 컷아웃과 겹치지 않는지 (키 사이 좁은 곳은 뺀다)."""
    kind = "choc" if m["switch"].startswith("choc") else "mx"
    return not any(math.hypot(x - k["x"], y - k["y"]) < CUT[kind] / 2 + d / 2 + 0.5 for k in m["keys"])


def write(m, out_dir, margin=0.5, holes_d=2.2):
    """반환: (판 파일 경로, 판 크기 (w, h), 컷아웃 수, 판에 넣은 구멍 수)."""
    name = m["name"]
    kind = "choc" if m["switch"].startswith("choc") else "mx"
    board = pcbnew.NewBoard(str(out_dir / f"{name}_plate.kicad_pcb"))
    plate = plate_outline(m, margin)
    edge = pcbnew.PCB_SHAPE(board, pcbnew.SHAPE_T_POLY)
    edge.SetPolyShape(plate)
    edge.SetLayer(pcbnew.Edge_Cuts)
    edge.SetWidth(MM(0.1))
    edge.SetFilled(False)
    board.Add(edge)
    for k in m["keys"]:
        c = pcbnew.PCB_SHAPE(board, pcbnew.SHAPE_T_POLY)
        c.SetPolyShape(cut_poly(k["x"], k["y"], k["rot"], CUT[kind]))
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
        if not hole_ok(m, h[0], h[1], d):         # 컷아웃과 겹치는 구멍은 뺀다 (키 사이 좁은 곳)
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
    return path, (pcbnew.ToMM(bb.GetWidth()), pcbnew.ToMM(bb.GetHeight())), len(m["keys"]), nh
