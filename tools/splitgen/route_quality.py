"""배선 품질 보기: 배선된 .kicad_pcb → 그림(PNG) + 지표 (KiCad 파이썬 필요).

실행: "C:/Program Files/KiCad/10.0/bin/python.exe" route_quality.py <보드.kicad_pcb> [-o 출력폴더] [--px 8]
그림: <이름>_route_both.png (앞면 빨강·뒷면 파랑), _route_F.png, _route_B.png
      비아: 초록 = 신호, 회색 = GND (트랙이 닿지 않는 GND 비아는 면끼리 잇는 스티칭)
지표: 트랙 길이·개수(층별), 비아(신호·GND 연결·GND 스티칭), 45° 배수가 아닌 조각, 예각 꺾임, 0.3 mm 미만 짧은 조각,
      넷별 우회율(트랙 길이 / 패드 최소 신장 트리 길이)
"""
import argparse
import json
import math
from pathlib import Path

import pcbnew
from PIL import Image, ImageDraw

MM = pcbnew.ToMM


def mst_len(pts):
    """점들의 최소 신장 트리 길이 (Prim, 점 수가 적어 O(n²))."""
    if len(pts) < 2:
        return 0.0
    used, d = {0}, {i: math.dist(pts[0], pts[i]) for i in range(1, len(pts))}
    total = 0.0
    while d:
        j = min(d, key=d.get)
        total += d.pop(j)
        used.add(j)
        for k in d:
            d[k] = min(d[k], math.dist(pts[j], pts[k]))
    return total


def analyse(path):
    b = pcbnew.LoadBoard(str(path))
    tracks = [t for t in b.GetTracks() if t.Type() == pcbnew.PCB_TRACE_T]
    vias = [t for t in b.GetTracks() if t.Type() == pcbnew.PCB_VIA_T]
    ends = {}
    for t in tracks:
        for p in (t.GetStart(), t.GetEnd()):
            ends.setdefault((p.x, p.y, t.GetNetname()), []).append(t)
    st = dict(tracks=len(tracks), length_mm={}, vias_signal=0, vias_gnd_track=0, vias_gnd_stitch=0,
              off45=0, acute=0, short=0)
    for t in tracks:
        L = "F" if t.GetLayer() == pcbnew.F_Cu else "B"
        ln = MM(t.GetLength())
        st["length_mm"][L] = st["length_mm"].get(L, 0) + ln
        a = math.degrees(math.atan2(t.GetEnd().y - t.GetStart().y, t.GetEnd().x - t.GetStart().x)) % 45
        if 0.5 < a < 44.5:
            st["off45"] += 1
        if ln < 0.3:
            st["short"] += 1
    # 같은 층·같은 넷 끝점에서 두 조각이 만나는 각도 < 90° (예각)
    for (x, y, n), ts in ends.items():
        for i in range(len(ts)):
            for j in range(i + 1, len(ts)):
                if ts[i].GetLayer() != ts[j].GetLayer():
                    continue
                v = []
                for t in (ts[i], ts[j]):
                    o = t.GetEnd() if (t.GetStart().x, t.GetStart().y) == (x, y) else t.GetStart()
                    v.append((o.x - x, o.y - y))
                n1, n2 = math.hypot(*v[0]), math.hypot(*v[1])
                if n1 and n2 and (v[0][0] * v[1][0] + v[0][1] * v[1][1]) / (n1 * n2) > 1e-6:
                    st["acute"] += 1
    for v in vias:
        p = v.GetPosition()
        touched = (p.x, p.y, v.GetNetname()) in ends     # 트랙 끝점이 닿는 비아
        if v.GetNetname() != "GND":
            st["vias_signal"] += 1
        elif touched:
            st["vias_gnd_track"] += 1
        else:
            st["vias_gnd_stitch"] += 1
    # 넷별 우회율
    pads = {}
    for f in b.GetFootprints():
        for p in f.Pads():
            if p.GetNetname() and p.GetNetname() != "GND" and not p.GetNetname().startswith("unconnected"):
                pads.setdefault(p.GetNetname(), []).append((MM(p.GetPosition().x), MM(p.GetPosition().y)))
    tl = {}
    for t in tracks:
        tl[t.GetNetname()] = tl.get(t.GetNetname(), 0) + MM(t.GetLength())
    det = sorted(((tl[n] / m, n) for n, ps in pads.items() if n in tl and (m := mst_len(ps)) > 1), reverse=True)
    st["detour_median"] = round(det[len(det) // 2][0], 2) if det else None
    st["detour_worst"] = [(n, round(r, 2)) for r, n in det[:5]]
    st["length_mm"] = {k: round(v, 1) for k, v in st["length_mm"].items()}
    st["vias_total"] = len(vias)
    return b, tracks, vias, ends, st


def draw(b, tracks, vias, ends, out, name, px):
    bb = b.GetBoardEdgesBoundingBox()
    x0, y0 = MM(bb.GetX()) - 2, MM(bb.GetY()) - 2
    W, H = int((MM(bb.GetWidth()) + 4) * px), int((MM(bb.GetHeight()) + 4) * px)
    T = lambda p: ((MM(p.x) - x0) * px, (MM(p.y) - y0) * px)
    files = []
    for mode in ("both", "F", "B"):
        im = Image.new("RGB", (W, H), (250, 250, 247))
        d = ImageDraw.Draw(im)
        for s in b.GetDrawings():         # 외곽
            if s.GetLayer() == pcbnew.Edge_Cuts and s.Type() == pcbnew.PCB_SHAPE_T:
                if s.GetShape() == pcbnew.SHAPE_T_POLY:
                    poly = s.GetPolyShape()
                    for i in range(poly.OutlineCount()):
                        o = poly.Outline(i)
                        pts = [T(o.CPoint(k)) for k in range(o.PointCount())]
                        d.line(pts + pts[:1], fill=(60, 60, 60), width=2)
                elif s.GetShape() == pcbnew.SHAPE_T_SEGMENT:
                    d.line([T(s.GetStart()), T(s.GetEnd())], fill=(60, 60, 60), width=2)
        for f in b.GetFootprints():       # 패드 (회색 상자)
            for p in f.Pads():
                if mode != "both" and not p.IsOnLayer(pcbnew.F_Cu if mode == "F" else pcbnew.B_Cu):
                    continue
                r = p.GetBoundingBox()
                d.rectangle([T(r.GetOrigin()), T(r.GetEnd())], outline=(150, 150, 150),
                            fill=(215, 215, 210) if p.GetAttribute() != pcbnew.PAD_ATTRIB_NPTH else None)
        order = [pcbnew.B_Cu, pcbnew.F_Cu] if mode == "both" else [pcbnew.F_Cu if mode == "F" else pcbnew.B_Cu]
        for L in order:
            col = (215, 40, 40) if L == pcbnew.F_Cu else (40, 90, 220)
            for t in tracks:
                if t.GetLayer() == L:
                    d.line([T(t.GetStart()), T(t.GetEnd())], fill=col, width=max(1, int(MM(t.GetWidth()) * px)))
        for v in vias:
            c = T(v.GetPosition())
            r = MM(v.GetWidth(pcbnew.F_Cu)) * px / 2
            p = v.GetPosition()
            col = (30, 160, 60) if v.GetNetname() != "GND" else \
                ((120, 120, 120) if (p.x, p.y, "GND") in ends else (185, 185, 185))
            d.ellipse([c[0] - r, c[1] - r, c[0] + r, c[1] + r], fill=col)
        f = out / f"{name}_route_{mode}.png"
        im.save(f)
        files.append(f)
    return files


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("pcb")
    ap.add_argument("-o", "--out")
    ap.add_argument("--px", type=float, default=8.0, help="mm 당 픽셀")
    a = ap.parse_args()
    path = Path(a.pcb).resolve()
    out = Path(a.out).resolve() if a.out else path.parent
    out.mkdir(parents=True, exist_ok=True)
    b, tracks, vias, ends, st = analyse(path)
    files = draw(b, tracks, vias, ends, out, path.stem, a.px)
    print(json.dumps(st, ensure_ascii=False))
    print("그림:", ", ".join(f.name for f in files))


if __name__ == "__main__":
    main()
