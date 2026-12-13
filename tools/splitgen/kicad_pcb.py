"""모델 → <name>.kicad_pcb (부품 배치·넷·외곽선·실크, 배선 없음) + <name>.pretty/ + fp-lib-table. KiCad 파이썬 필요."""
import math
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
        s.Move(pcbnew.VECTOR2I(0, 0))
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


def fp_mcu(board, lib, p):
    """Pro Micro 배열 2열 핀 헤더. 부품면 기준 USB 위."""
    fp = pcbnew.FOOTPRINT(board)
    fp.SetFPID(pcbnew.LIB_ID(lib, p["footprint"]))
    n = len(p["pins_left"])
    for i in range(n):
        y = -(n - 1) / 2 * p["pitch"] + p["pitch"] * i
        add_pad(fp, str(i + 1), -p["row_spacing"] / 2, y, 1.7, 1.0, shape="rect" if i == 0 else "circle")
        add_pad(fp, str(2 * n - i), p["row_spacing"] / 2, y, 1.7, 1.0)
    for lay in (pcbnew.F_SilkS, pcbnew.B_SilkS):
        add_line(fp, lay, rect_pts(*p["silk"]))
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
    return {"mx_hotswap_reversible": lambda: fp_mx_hotswap_reversible(board, lib),
            "mcu": lambda: fp_mcu(board, lib, m["mcu"]),
            "slide_spdt": lambda: fp_slide_switch(board, lib),
            "jumper": lambda: fp_jumper(board, lib)}[q["fp"][1]]()


# ---------------------------------------------------------------- 보드
def poly_rect(x0, y0, x1, y1):
    s = pcbnew.SHAPE_POLY_SET()
    s.NewOutline()
    for x, y in ((x0, y0), (x1, y0), (x1, y1), (x0, y1)):
        s.Append(MM(x + OX), MM(y + OY))
    return s


def outline_of(m):
    """키 1u 사각형 + 추가 상자의 합집합을 부풀렸다 줄여 모서리를 둥글게."""
    u = m["layout"].get("unit", 19.05)
    out = pcbnew.SHAPE_POLY_SET()
    for k in m["keys"]:
        sq = poly_rect(k["x"] - u / 2, k["y"] - u / 2, k["x"] + u / 2, k["y"] + u / 2)
        if k["rot"]:
            sq.Rotate(pcbnew.EDA_ANGLE(k["rot"], pcbnew.DEGREES_T), V(k["x"], k["y"]))
        out.BooleanAdd(sq)
    for box in m["board"].get("outline_boxes", []):
        out.BooleanAdd(poly_rect(*box))
    grow, shrink = m["board"].get("outline_round", [4.0, 3.0])
    out.Inflate(MM(grow), pcbnew.CORNER_STRATEGY_ROUND_ALL_CORNERS, MM(0.02))
    out.Inflate(MM(-shrink), pcbnew.CORNER_STRATEGY_ROUND_ALL_CORNERS, MM(0.02))
    out.Simplify()
    assert out.OutlineCount() == 1, "외곽이 여러 조각: outline_boxes 로 이어 주세요"
    return out


def write(m, out_dir, sym_pins):
    """반환 fpids = {참조번호: ('lib:이름', BOM 포함)}. sym_pins: {참조번호: {번호: 핀 이름}} — 연결 없는 패드 넷 이름을 회로도와 같게 만든다."""
    name = m["name"]
    pcb_path = out_dir / f"{name}.kicad_pcb"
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
            if not num:
                continue
            n = q["nets"].get(num)
            if n is None:
                pin = sym_pins[ref][num].replace("/", "{slash}")
                n = f"unconnected-({ref}-{pin}-Pad{num})"
            p.SetNet(net(n))
        fpid = fp.GetFPID()
        fpids[ref] = (f"{fpid.GetLibNickname().wx_str()}:{fpid.GetLibItemName().wx_str()}", not fp.IsExcludedFromBOM())

    outline = outline_of(m)
    bb = outline.BBox()
    bw, bh = pcbnew.ToMM(bb.GetWidth()), pcbnew.ToMM(bb.GetHeight())
    edge = pcbnew.PCB_SHAPE(board, pcbnew.SHAPE_T_POLY)
    edge.SetPolyShape(outline)
    edge.SetLayer(pcbnew.Edge_Cuts)
    edge.SetWidth(MM(0.1))
    edge.SetFilled(False)
    board.Add(edge)

    # 실크 글자: {name} {version} {side}(LEFT/RIGHT) 치환, side = both | F | B
    for t in m["silk"]:
        sides = {"both": ("F", "B"), "F": ("F",), "B": ("B",)}[t.get("side", "both" if m["reversible"] else "F")]
        for s in sides:
            lay = pcbnew.F_SilkS if s == "F" else pcbnew.B_SilkS
            txt = pcbnew.PCB_TEXT(board)
            txt.SetText(t["text"].format(name=name, version=m["version"], side="LEFT" if s == "F" else "RIGHT"))
            txt.SetLayer(lay)
            size = t.get("size", 1.0)
            txt.SetTextSize(pcbnew.VECTOR2I(MM(size), MM(size)))
            txt.SetTextThickness(MM(max(0.16, size * 0.15)))
            txt.SetPosition(V(*t["at"]))
            if s == "B":
                txt.SetMirrored(True)
            board.Add(txt)

    pcbnew.SaveBoard(str(pcb_path), board)

    # 사용자 풋프린트 라이브러리
    lib = out_dir / f"{name}.pretty"
    lib.mkdir(exist_ok=True)
    io = pcbnew.PCB_IO_MGR.FindPlugin(pcbnew.PCB_IO_MGR.KICAD_SEXP)
    done = set()
    for q in m["parts"]:
        if q["fp"][0] == "custom" and q["fp"][1] not in done:
            done.add(q["fp"][1])
            io.FootprintSave(str(lib), make_fp(q, board, m))
    (out_dir / "fp-lib-table").write_text(
        f'(fp_lib_table\n  (version 7)\n  (lib (name "{name}")(type "KiCad")(uri "${{KIPRJMOD}}/{name}.pretty")(options "")(descr "{name}"))\n)\n',
        encoding="utf-8")

    pts = outline.Outline(0)
    poly = [[round(pcbnew.ToMM(pts.CPoint(i).x) - OX, 3), round(pcbnew.ToMM(pts.CPoint(i).y) - OY, 3)]
            for i in range(pts.PointCount())]
    return fpids, (bw, bh), poly
