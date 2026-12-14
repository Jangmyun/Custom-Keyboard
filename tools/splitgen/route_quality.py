"""배선 품질 보기: 배선된 .kicad_pcb → 그림(PNG) + 지표 (KiCad 파이썬 필요).

실행: "C:/Program Files/KiCad/10.0/bin/python.exe" route_quality.py <보드.kicad_pcb> [-o 출력폴더] [--px 8]
그림: <이름>_route_both.png (앞면 빨강·뒷면 파랑), _route_F.png, _route_B.png — 위에 범례와 지표 한 줄
      패드는 실제 모양, 비아: 초록 = 신호, 회색 = GND (옅은 회색 = 트랙이 닿지 않는 면끼리 잇는 스티칭)
지표: 트랙 길이·개수(층별), 비아(신호·GND 연결·GND 스티칭), 45° 배수가 아닌 조각, 예각 꺾임, 0.3 mm 미만 짧은 조각,
      넷별 우회율 = 트랙 길이 / 패드 최소 신장 트리 길이 (detour_total = 넷 합끼리 나눈 값, 긴 넷 위주).
      거리는 패드 중심끼리가 아니라 구리 윤곽 사이 빈틈: 트랙은 패드 가장자리에서 끝나므로 중심 거리로 재면
      큰 핫스왑 패드 넷이 1 아래로 내려간다. 빈틈 0.1 mm 이하(겹친 앞뒤 패드 등)는 한 단자.
      리버서블 앞뒤 짝 패드는 부품 안에서 이어져 있지 않아 배선기가 직접 이어야 하므로 따로 센다.
      남은 연결이 있는 넷, 최소 트리 2 mm 이하인 넷(점퍼 앞뒤 패드 등 잡음)은 뺀다. 스타이너 점이 없어 1 보다 조금 작을 수 있음
"""
import argparse
import json
import math
from pathlib import Path

import numpy as np
import pcbnew
from PIL import Image, ImageDraw, ImageFont

MM = pcbnew.ToMM
TOL = 1000          # 끝점 맞춤 허용 (nm)
HEAD = 40           # 그림 위 범례·지표 띠 높이 (px)
COL = dict(F=(215, 40, 40), B=(40, 90, 220), via=(30, 160, 60), gnd=(120, 120, 120), stitch=(185, 185, 185))


def _key(p, net):
    return (round(p.x / TOL), round(p.y / TOL), net)


def pad_outline(p):
    """패드 구리 윤곽 꼭짓점 (mm, numpy N×2). 앞면에 없으면 뒷면 모양."""
    ps = pcbnew.SHAPE_POLY_SET()
    p.TransformShapeToPolygon(ps, pcbnew.F_Cu if p.IsOnLayer(pcbnew.F_Cu) else pcbnew.B_Cu, 0, pcbnew.FromMM(0.01),
                              pcbnew.ERROR_INSIDE)
    pts = [(MM(v.x), MM(v.y)) for i in range(ps.OutlineCount()) for v in
           (ps.Outline(i).CPoint(k) for k in range(ps.Outline(i).PointCount()))]
    return np.array(pts or [(MM(p.GetPosition().x), MM(p.GetPosition().y))], dtype=float)


def _inside(pt, poly):
    """점이 다각형 안 (반직선 교차 수)."""
    x, y = pt
    a, b = poly, np.roll(poly, -1, axis=0)
    c = (a[:, 1] > y) != (b[:, 1] > y)
    xs = a[:, 0] + (y - a[:, 1]) * (b[:, 0] - a[:, 0]) / np.where(c, b[:, 1] - a[:, 1], 1)
    return bool(np.count_nonzero(c & (x < xs)) % 2)


def _pt_seg(P, poly):
    """점들 P 에서 다각형 변까지 최소 거리."""
    a, b = poly, np.roll(poly, -1, axis=0)
    ab = b - a
    L2 = np.maximum((ab ** 2).sum(1), 1e-12)
    t = np.clip(((P[:, None, :] - a[None]) * ab[None]).sum(2) / L2[None], 0, 1)
    q = a[None] + t[..., None] * ab[None]
    return float(np.sqrt(((P[:, None, :] - q) ** 2).sum(2)).min())


def pad_gap(A, B):
    """두 패드 윤곽 사이 빈틈 (mm, 겹치면 0)."""
    if len(A) >= 3 and _inside(B[0], A) or len(B) >= 3 and _inside(A[0], B):
        return 0.0
    return min(_pt_seg(A, B) if len(B) > 1 else float(np.hypot(*(A - B[0]).T).min()),
               _pt_seg(B, A) if len(A) > 1 else float(np.hypot(*(B - A[0]).T).min()))


def mst_pads(polys, merge=0.1):
    """패드 윤곽 사이 최소 신장 트리 길이 (Prim). 빈틈 ≤ merge mm 면 한 단자 (0)."""
    n = len(polys)
    if n < 2:
        return 0.0
    gd = lambda i, j: (lambda g: 0.0 if g <= merge else g)(pad_gap(polys[i], polys[j]))
    d = {i: gd(0, i) for i in range(1, n)}
    total = 0.0
    while d:
        j = min(d, key=d.get)
        total += d.pop(j)
        for k in d:
            if d[k]:
                d[k] = min(d[k], gd(j, k))
    return total


def _angle_cos(u, v):
    n1, n2 = math.hypot(*u), math.hypot(*v)
    return (u[0] * v[0] + u[1] * v[1]) / (n1 * n2) if n1 and n2 else -1.0


def acute_count(tracks):
    """같은 넷·같은 층 두 조각이 90° 미만으로 만나는 곳 (끝점끼리 + 다른 조각 중간에 닿는 T 자)."""
    by = {}
    for t in tracks:
        by.setdefault((t.GetNetname(), t.GetLayer()), []).append(t)
    n = 0
    lim = math.cos(math.radians(89.5))
    for ts in by.values():
        seg = [((t.GetStart().x, t.GetStart().y), (t.GetEnd().x, t.GetEnd().y)) for t in ts]
        ends = {}
        for i, (a, b) in enumerate(seg):
            for p, o in ((a, b), (b, a)):
                ends.setdefault((round(p[0] / TOL), round(p[1] / TOL)), []).append((o[0] - p[0], o[1] - p[1]))
        for vs in ends.values():           # 끝점에서 만나는 조각 쌍
            for i in range(len(vs)):
                for j in range(i + 1, len(vs)):
                    if _angle_cos(vs[i], vs[j]) > lim:
                        n += 1
        for i, (a, b) in enumerate(seg):   # T 자: 끝점이 다른 조각의 중간에 닿음
            for p, o in ((a, b), (b, a)):
                for j, (c, d) in enumerate(seg):
                    if i == j:
                        continue
                    L = math.dist(c, d)
                    if L < 2 * TOL or math.dist(p, c) < TOL or math.dist(p, d) < TOL:
                        continue
                    cr = ((d[0] - c[0]) * (p[1] - c[1]) - (d[1] - c[1]) * (p[0] - c[0])) / L
                    dt = ((p[0] - c[0]) * (d[0] - c[0]) + (p[1] - c[1]) * (d[1] - c[1])) / L
                    if abs(cr) > TOL or not 0 < dt < L:
                        continue
                    u = (o[0] - p[0], o[1] - p[1])
                    if max(_angle_cos(u, (c[0] - p[0], c[1] - p[1])), _angle_cos(u, (d[0] - p[0], d[1] - p[1]))) > lim:
                        n += 1
    return n


def analyse(path):
    b = pcbnew.LoadBoard(str(path))
    tracks = [t for t in b.GetTracks() if t.Type() == pcbnew.PCB_TRACE_T]
    vias = [t for t in b.GetTracks() if t.Type() == pcbnew.PCB_VIA_T]
    ends = {}
    for t in tracks:
        for p in (t.GetStart(), t.GetEnd()):
            ends.setdefault(_key(p, t.GetNetname()), []).append(t)
    st = dict(tracks=len(tracks), length_mm={}, vias_signal=0, vias_gnd_track=0, vias_gnd_stitch=0,
              off45=0, acute=acute_count(tracks), short=0)
    for t in tracks:
        L = "F" if t.GetLayer() == pcbnew.F_Cu else "B"
        ln = MM(t.GetLength())
        st["length_mm"][L] = st["length_mm"].get(L, 0) + ln
        a = math.degrees(math.atan2(t.GetEnd().y - t.GetStart().y, t.GetEnd().x - t.GetStart().x)) % 45
        if 0.5 < a < 44.5:
            st["off45"] += 1
        if ln < 0.3:
            st["short"] += 1
    for v in vias:
        touched = _key(v.GetPosition(), v.GetNetname()) in ends     # 트랙 끝점이 닿는 비아
        if v.GetNetname() != "GND":
            st["vias_signal"] += 1
        elif touched:
            st["vias_gnd_track"] += 1
        else:
            st["vias_gnd_stitch"] += 1
    # 넷별 우회율 (패드 윤곽 사이 최소 트리 기준, 다 이어진 넷만)
    b.BuildConnectivity()
    conn = b.GetConnectivity()
    pads, first = {}, {}
    for f in b.GetFootprints():
        for p in f.Pads():
            nn = p.GetNetname()
            if nn and nn != "GND" and not nn.startswith("unconnected"):
                pads.setdefault(nn, []).append(pad_outline(p))
                first.setdefault(nn, p)
    tl = {}
    for t in tracks:
        tl[t.GetNetname()] = tl.get(t.GetNetname(), 0) + MM(t.GetLength())
    det, open_nets = [], 0
    for nn, ps in pads.items():
        if nn not in tl:
            continue
        if sum(x.Type() == pcbnew.PCB_PAD_T for x in conn.GetConnectedItems(first[nn])) + 1 < len(ps):   # 덜 이어진 넷
            open_nets += 1
            continue
        m = mst_pads(ps)
        if m > 2:
            det.append((tl[nn] / m, nn, tl[nn], m))
    det.sort(reverse=True)
    st["detour_median"] = round(det[len(det) // 2][0], 2) if det else None
    st["detour_total"] = round(sum(d[2] for d in det) / sum(d[3] for d in det), 2) if det else None
    st["detour_worst"] = [(n, round(r, 2)) for r, n, *_ in det[:5]]
    st["detour_best"] = [(n, round(r, 2)) for r, n, *_ in det[-3:]]
    st["detour_nets"] = len(det)
    st["detour_skipped_open"] = open_nets
    st["length_mm"] = {k: round(v, 1) for k, v in sorted(st["length_mm"].items())}
    st["length_total_mm"] = round(sum(st["length_mm"].values()), 1)
    st["vias_total"] = len(vias)
    return b, tracks, vias, ends, st


def metrics_line(st):
    L = st["length_mm"]
    return (f"tracks {st['tracks']} ({st['length_total_mm']:.0f} mm: F {L.get('F', 0):.0f} / B {L.get('B', 0):.0f})   "
            f"vias signal {st['vias_signal']} / GND {st['vias_gnd_track']} + stitch {st['vias_gnd_stitch']}   "
            f"off-45 {st['off45']}   acute {st['acute']}   short {st['short']}   "
            f"detour med {st['detour_median']} / total {st['detour_total']}")


def _font(sz):
    try:
        return ImageFont.load_default(size=sz)
    except TypeError:          # 옛 PIL
        return ImageFont.load_default()


def _poly(d, ps, T, **kw):
    for i in range(ps.OutlineCount()):
        o = ps.Outline(i)
        pts = [T(o.CPoint(k)) for k in range(o.PointCount())]
        if len(pts) >= 3:
            d.polygon(pts, **kw)


def draw(b, tracks, vias, ends, out, name, px, st=None):
    bb = b.GetBoardEdgesBoundingBox()
    x0, y0 = MM(bb.GetX()) - 2, MM(bb.GetY()) - 2
    W, H = int((MM(bb.GetWidth()) + 4) * px), int((MM(bb.GetHeight()) + 4) * px) + HEAD
    T = lambda p: ((MM(p.x) - x0) * px, (MM(p.y) - y0) * px + HEAD)
    err = pcbnew.FromMM(0.005)
    bg, padc = (250, 250, 247), (205, 205, 198)
    font = _font(13)
    files = []
    for mode in ("both", "F", "B"):
        im = Image.new("RGB", (W, H), bg)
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
                else:                            # 호·원·사각 → 선 굵기만큼의 다각형 윤곽
                    ps = pcbnew.SHAPE_POLY_SET()
                    s.TransformShapeToPolygon(ps, pcbnew.Edge_Cuts, 0, err, pcbnew.ERROR_INSIDE)
                    for i in range(ps.OutlineCount()):
                        for o in [ps.Outline(i)] + [ps.Hole(i, j) for j in range(ps.HoleCount(i))]:
                            pts = [T(o.CPoint(k)) for k in range(o.PointCount())]
                            d.line(pts + pts[:1], fill=(60, 60, 60), width=1)
        for f in b.GetFootprints():       # 패드 (실제 모양) + 구멍
            for p in f.Pads():
                onF, onB = p.IsOnLayer(pcbnew.F_Cu), p.IsOnLayer(pcbnew.B_Cu)
                if mode == "F" and not onF or mode == "B" and not onB:
                    continue
                c = T(p.GetPosition())
                if p.GetAttribute() == pcbnew.PAD_ATTRIB_NPTH:
                    r = MM(min(p.GetDrillSize().x, p.GetDrillSize().y)) * px / 2
                    d.ellipse([c[0] - r, c[1] - r, c[0] + r, c[1] + r], outline=(150, 150, 150))
                    continue
                ps = pcbnew.SHAPE_POLY_SET()
                p.TransformShapeToPolygon(ps, pcbnew.F_Cu if (mode == "F" or mode == "both" and onF) else pcbnew.B_Cu,
                                          0, err, pcbnew.ERROR_INSIDE)
                _poly(d, ps, T, fill=padc, outline=(150, 150, 145))
                if p.HasHole():
                    hs = pcbnew.SHAPE_POLY_SET()
                    p.TransformHoleToPolygon(hs, 0, err, pcbnew.ERROR_INSIDE)
                    _poly(d, hs, T, fill=bg)
        order = [pcbnew.B_Cu, pcbnew.F_Cu] if mode == "both" else [pcbnew.F_Cu if mode == "F" else pcbnew.B_Cu]
        for L in order:
            col = COL["F"] if L == pcbnew.F_Cu else COL["B"]
            for t in tracks:
                if t.GetLayer() == L:
                    d.line([T(t.GetStart()), T(t.GetEnd())], fill=col, width=max(1, int(MM(t.GetWidth()) * px)))
        for v in vias:
            c = T(v.GetPosition())
            r = MM(v.GetWidth(pcbnew.F_Cu)) * px / 2
            col = COL["via"] if v.GetNetname() != "GND" else \
                (COL["gnd"] if _key(v.GetPosition(), "GND") in ends else COL["stitch"])
            d.ellipse([c[0] - r, c[1] - r, c[0] + r, c[1] + r], fill=col)
        # 범례 + 지표
        d.rectangle([0, 0, W, HEAD - 2], fill=(238, 238, 233))
        x = 6
        for label, col, kind in (("front", COL["F"], "line"), ("back", COL["B"], "line"), ("signal via", COL["via"], "dot"),
                                 ("GND via", COL["gnd"], "dot"), ("stitch", COL["stitch"], "dot")):
            if kind == "line":
                d.line([x, 9, x + 18, 9], fill=col, width=3)
                x += 22
            else:
                d.ellipse([x + 2, 4, x + 12, 14], fill=col)
                x += 16
            d.text((x, 2), label, fill=(40, 40, 40), font=font)
            x += int(d.textlength(label, font=font)) + 14
        d.text((x + 6, 2), f"{name}  [{mode}]", fill=(90, 90, 90), font=font)
        if st:
            d.text((6, 20), metrics_line(st), fill=(40, 40, 40), font=font)
        f = out / f"{name}_route_{mode}.png"
        im.save(f)
        files.append(f)
    return files


def report(path, out=None, px=8.0):
    """분석 + 그림. 지표 dict (images: 그림 파일 이름) 를 돌려준다."""
    path = Path(path).resolve()
    out = Path(out).resolve() if out else path.parent
    out.mkdir(parents=True, exist_ok=True)
    b, tracks, vias, ends, st = analyse(path)
    files = draw(b, tracks, vias, ends, out, path.stem, px, st)
    st["images"] = [f.name for f in files]
    return st


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("pcb")
    ap.add_argument("-o", "--out")
    ap.add_argument("--px", type=float, default=8.0, help="mm 당 픽셀")
    a = ap.parse_args()
    st = report(a.pcb, a.out, a.px)
    print(json.dumps({k: v for k, v in st.items() if k != "images"}, ensure_ascii=False))
    print("그림:", ", ".join(st["images"]))


if __name__ == "__main__":
    main()
