"""고정 구멍 자동 배치 (board.holes = "auto"): 케이스·플레이트 받침(스탠드오프)용 M2 구멍을 고르게 놓는다. KiCad 파이썬 필요.

1) 구멍 없이 모델을 만들고 부품 풋프린트를 실제 자리에 놓아 (kicad_pcb.make_fp) 진짜 패드·마당(courtyard) 모양을 얻는다.
2) 0.2 mm 격자에 '구멍 중심이 올 수 있는 곳'을 그린다:
   기판 안쪽 (가장자리에서 반지름 + 1.2 mm), 스위치 몸통(컷아웃 크기 사각) + 플레이트 컷아웃 규칙(plate.hole_ok),
   모든 패드·드릴에서 반지름 + 0.8 mm (나사 머리·스탠드오프가 구리에 닿지 않게), 다른 부품 마당과 구멍 마당이 겹치지 않게,
   마당 없는 사용자 풋프린트(MCU·TRRS·LED·전원 스위치 등)는 외곽 껍질(hull) + 여유, 실크 글자 자리.
3) 빈 곳마다 '여유'(장애물까지 거리)를 재고, 2.5 mm 안에서 여유가 가장 큰 점만 후보로 (키 4개 모서리 사이 가운데,
   이웃 키 사이 가운데, 외곽 근처가 저절로 후보가 된다).
4) 후보 중 N개: 외곽 둘레 점에서 가장 가까운 구멍까지 거리의 최댓값(k-center, 가장자리가 들뜨지 않게) + 기판 전체
   (안쪽 격자) 평균을 줄이도록 욕심(greedy)으로 고른 뒤 맞바꾸기로 다듬는다. 거리는 '그 점에 가장 가까운 후보까지 거리'를
   뺀 값이라 어떤 후보로도 못 닿는 곳(MCU 밑 등)이 점수를 차지하지 않는다. 구멍끼리 8 mm 이상,
   여유가 큰 자리·플레이트 안쪽(판 구멍으로도 쓰임)을 더 좋아한다.
N: board.hole_count, 없으면 스플릿 한쪽 6, 유니바디·큰 보드(가로 150 mm 넘거나 키 40개 이상) 8.
"""
import copy
import math

import numpy as np
import pcbnew
from PIL import Image, ImageDraw

import kicad_pcb
import model
import plate as plate_mod
from kicad_pcb import MM, OX, OY, V

D = 2.2                 # M2 구멍 지름 (KiCad MountingHole_2.2mm_M2)
RES = 0.2               # 격자 mm/칸
EDGE = 1.2              # 기판 가장자리 ~ 구멍 테두리
PAD_M = 0.8             # 패드·드릴 ~ 구멍 테두리 (나사 머리 반지름 1.9 ≈ 1.1 + 0.8)
KEY_M = 0.4             # 스위치 몸통(컷아웃 크기 사각) ~ 구멍 테두리
PART_M = 0.5            # 마당 없는 부품 껍질 ~ 구멍 테두리
NMS = 2.5               # 후보 사이 최소 거리
MIN_GAP = 8.0           # 고른 구멍 사이 최소 거리
STEPS = 15              # 여유 재기 (칸 수, 15 × 0.2 = 3 mm 까지)


def is_auto(cfg):
    return isinstance(cfg.get("board", {}).get("holes"), str)


def default_count(m, size):
    split = m["reversible"] or m["board"].get("split") == "mirror"
    return 8 if not split and (size[0] > 150 or len(m["keys"]) >= 40) else 6


def _placed(m):
    """모델 부품 → 실제 자리에 놓은 풋프린트 (메모리 보드, 저장하지 않음). 보드는 풋프린트보다 오래 살아야 한다."""
    board = pcbnew.BOARD()
    out = []
    lib = {}                          # 같은 풋프린트는 한 번만 만들고 복사 (라이브러리 읽기가 대부분의 시간)
    for q in m["parts"]:
        key = (q["fp"], q.get("pitch"), q.get("hole_d"), str(q.get("stab")))     # 스탭 붙은 스위치는 다른 풋프린트
        if key not in lib:
            lib[key] = kicad_pcb.make_fp(q, board, m)
        fp = pcbnew.FOOTPRINT(lib[key])
        board.Add(fp)               # 뒤집기(Flip)는 보드 층 정보가 있어야 한다
        x, y = q["at"]
        fp.SetPosition(V(x, y))
        if q["back"]:
            fp.Flip(V(x, y), pcbnew.FLIP_DIRECTION_LEFT_RIGHT)
        fp.SetOrientationDegrees(q["rot"])
        out.append((q, fp))
    return board, out


class Grid:
    def __init__(self, bb):
        self.x0 = pcbnew.ToMM(bb.GetLeft()) - OX - 1
        self.y0 = pcbnew.ToMM(bb.GetTop()) - OY - 1
        self.w = int((pcbnew.ToMM(bb.GetWidth()) + 2) / RES) + 1
        self.h = int((pcbnew.ToMM(bb.GetHeight()) + 2) / RES) + 1
        self.img = Image.new("L", (self.w, self.h), 0)
        self.dr = ImageDraw.Draw(self.img)

    def px(self, x, y):           # mm (보드 좌표, OX·OY 뺀) → 칸
        return ((x - self.x0) / RES, (y - self.y0) / RES)

    def chain(self, ch):
        return [self.px(pcbnew.ToMM(ch.CPoint(i).x) - OX, pcbnew.ToMM(ch.CPoint(i).y) - OY) for i in range(ch.PointCount())]

    def polyset(self, ps, fill):
        for i in range(ps.OutlineCount()):
            pts = self.chain(ps.Outline(i))
            if len(pts) > 2:
                self.dr.polygon(pts, fill=fill)
            for j in range(ps.HoleCount(i) if fill else 0):      # 장애물 안쪽 구멍은 다시 비우지 않는다
                hp = self.chain(ps.Hole(i, j))
                if len(hp) > 2:
                    self.dr.polygon(hp, fill=1 - fill)

    def circle(self, x, y, r, fill):
        cx, cy = self.px(x, y)
        self.dr.ellipse([cx - r / RES, cy - r / RES, cx + r / RES, cy + r / RES], fill=fill)

    def mm(self, i, j):           # 칸 (행 i, 열 j) → mm
        return self.x0 + j * RES, self.y0 + i * RES


def _erode(a):
    b = a.copy()
    b[1:, :] &= a[:-1, :]
    b[:-1, :] &= a[1:, :]
    b[:, 1:] &= a[:, :-1]
    b[:, :-1] &= a[:, 1:]
    return b


def candidates(m, d=D):
    """구멍 중심이 올 수 있는 후보 [(x, y, 여유 mm, 판 안쪽)] 과 기판 외곽 (SHAPE_POLY_SET)."""
    board, fps = _placed(m)
    r = d / 2
    outline = kicad_pcb.outline_of(m)
    g = Grid(outline.BBox())
    inner = pcbnew.SHAPE_POLY_SET(outline)
    inner.Inflate(MM(-(r + EDGE)), pcbnew.CORNER_STRATEGY_ROUND_ALL_CORNERS, MM(0.02))
    g.polyset(inner, 1)
    # 구멍 풋프린트의 마당 반지름 (다른 부품 마당과 겹치면 DRC courtyards_overlap)
    hq = dict(kind="hole", fp=("kicad", "MountingHole", "MountingHole_2.2mm_M2"))
    hfp = kicad_pcb.make_fp(hq, board, m)
    hfp.BuildCourtyardCaches()
    hc = hfp.GetCourtyard(pcbnew.F_CrtYd)
    cy_r = pcbnew.ToMM(hc.BBox().GetWidth()) / 2 if hc.OutlineCount() else r + 0.25
    sw = m["switch"]
    cut = plate_mod.CUT["choc" if sw.startswith("choc") else "mx"]
    for k in m["keys"]:               # 스위치 몸통 (사각) + 플레이트 컷아웃 규칙 (원)
        h = cut / 2 + r + KEY_M
        sq = kicad_pcb.poly_rect(k["x"] - h, k["y"] - h, k["x"] + h, k["y"] + h)
        if k["rot"]:
            sq.Rotate(pcbnew.EDA_ANGLE(k["rot"], pcbnew.DEGREES_T), V(k["x"], k["y"]))
        g.polyset(sq, 0)
        g.circle(k["x"], k["y"], cut / 2 + r + 0.5 + RES, 0)      # 격자 오차만큼 더
    for q, fp in fps:
        for p in fp.Pads():
            ps = pcbnew.SHAPE_POLY_SET()
            for L in (pcbnew.F_Cu, pcbnew.B_Cu):
                if p.IsOnLayer(L):
                    p.TransformShapeToPolygon(ps, L, MM(r + PAD_M), MM(0.02), pcbnew.ERROR_OUTSIDE)
            if p.GetDrillSizeX():             # NPTH 는 구멍 풋프린트 마당 밖이어야 (DRC npth_inside_courtyard)
                npth = p.GetAttribute() == pcbnew.PAD_ATTRIB_NPTH
                p.TransformHoleToPolygon(ps, MM(max(r + PAD_M, cy_r + RES) if npth else r + PAD_M), MM(0.02),
                                         pcbnew.ERROR_OUTSIDE)
            g.polyset(ps, 0)
        if q["kind"] == "switch":
            continue
        fp.BuildCourtyardCaches()
        cys = [fp.GetCourtyard(L) for L in (pcbnew.F_CrtYd, pcbnew.B_CrtYd) if fp.GetCourtyard(L).OutlineCount()]
        if cys:
            for c in cys:
                c = pcbnew.SHAPE_POLY_SET(c)
                c.Inflate(MM(cy_r + RES), pcbnew.CORNER_STRATEGY_ROUND_ALL_CORNERS, MM(0.02))
                g.polyset(c, 0)
        else:                         # 사용자 풋프린트: 패드·그림 껍질
            hull = fp.GetBoundingHull()
            hull.Inflate(MM(max(cy_r, r + PART_M)), pcbnew.CORNER_STRATEGY_ROUND_ALL_CORNERS, MM(0.02))
            g.polyset(hull, 0)
    for t in m["silk"]:               # 실크 글자 자리 (구멍이 글자를 지우지 않게, 대략)
        s = t.get("size", 1.0)
        n = len(t["text"].replace("{name}", m["name"]).replace("{version}", m["version"]).replace("{side}", "RIGHT"))
        hw, hh = n * s * 0.45 + r + 0.3, s * 0.7 + r + 0.3
        x, y = t["at"]
        g.polyset(kicad_pcb.poly_rect(x - hw, y - hh, x + hw, y + hh), 0)

    free = np.array(g.img, dtype=bool)
    dist = np.zeros(free.shape, np.int16)
    cur = free
    for _ in range(STEPS):            # 여유: 몇 칸 깎아도 남는지
        dist += cur
        cur = _erode(cur)
    ii, jj = np.nonzero(free[::2, ::2])
    ii, jj = ii * 2, jj * 2
    order = np.lexsort((jj, ii, -dist[ii, jj]))
    pl = plate_mod.plate_outline(m)
    pl.Inflate(MM(-1.0 - r), pcbnew.CORNER_STRATEGY_ROUND_ALL_CORNERS, MM(0.02))
    kept = np.zeros((0, 2))
    out = []
    for o in order:
        x, y = (float(v) for v in g.mm(int(ii[o]), int(jj[o])))
        if len(kept) and np.min(np.hypot(kept[:, 0] - x, kept[:, 1] - y)) < NMS:
            continue
        kept = np.vstack([kept, [x, y]])
        out.append((round(x, 2), round(y, 2), round(float(dist[ii[o], jj[o]] - 1) * RES, 2),
                    bool(pl.Contains(V(x, y))) and plate_mod.hole_ok(m, x, y, d)))
    return out, outline


def demand(outline, step=2.0):
    """기판을 받쳐야 할 점: 안쪽 격자 + 외곽 둘레. 반환: (점 배열, 둘레 점인지)."""
    g = Grid(outline.BBox())
    g.polyset(outline, 1)
    a = np.array(g.img, dtype=bool)
    k = int(step / RES)
    ii, jj = np.nonzero(a[::k, ::k])
    pts = [g.mm(i * k, j * k) for i, j in zip(ii, jj)]
    n_in = len(pts)
    ch = outline.Outline(0)
    n = ch.PointCount()
    for i in range(n):
        p0, p1 = ch.CPoint(i), ch.CPoint((i + 1) % n)
        x0, y0 = pcbnew.ToMM(p0.x) - OX, pcbnew.ToMM(p0.y) - OY
        x1, y1 = pcbnew.ToMM(p1.x) - OX, pcbnew.ToMM(p1.y) - OY
        s = max(1, int(math.hypot(x1 - x0, y1 - y0) / step))
        pts += [(x0 + (x1 - x0) * t / s, y0 + (y1 - y0) * t / s) for t in range(s)]
    edge = np.arange(len(pts)) >= n_in
    return np.array(pts), edge


def choose(cands, dem, n, w_mean=0.5, w_clear=1.0, w_plate=6.0):
    """욕심 선택 → 맞바꾸기. 점수 = 둘레 점에서 가장 가까운 구멍까지 거리의 최댓값 (k-center, 가장자리가 들뜨지 않게)
    + 전체 평균 × w_mean (가운데도 받침) − 여유·판 안쪽 가산점. 반환: 고른 후보 번호 목록."""
    dem, edge = dem
    if not cands:
        return []
    c = np.array([(x, y) for x, y, *_ in cands])
    bonus = np.array([w_clear * min(cl, 1.5) + (w_plate if pt else 0.0) for _, _, cl, pt in cands])
    dm = np.hypot(c[:, None, 0] - dem[None, :, 0], c[:, None, 1] - dem[None, :, 1])      # 후보 × 받칠 점
    dm -= dm.min(axis=0)[None, :]     # 어떤 후보로도 가까이 못 가는 곳(MCU 밑 등)이 최댓값을 차지하지 않게: 가능한 최솟값 대비
    cc = np.hypot(c[:, None, 0] - c[None, :, 0], c[:, None, 1] - c[None, :, 1])

    def score(mins):              # 작을수록 좋음 (후보마다 한꺼번에)
        return mins[..., edge].max(axis=-1) + w_mean * mins.mean(axis=-1)

    chosen = []
    cur = np.full(len(dem), 1e9)
    for _ in range(min(n, len(cands))):
        s = score(np.minimum(cur[None, :], dm)) - bonus
        if chosen:
            s[cc[:, chosen].min(axis=1) < MIN_GAP] = np.inf
        b = int(np.argmin(s))
        if not np.isfinite(s[b]):
            break
        chosen.append(b)
        cur = np.minimum(cur, dm[b])

    def total(ch):
        return score(dm[ch].min(axis=0)) - bonus[ch].sum()

    best = total(chosen)
    for _ in range(30):               # 맞바꾸기: 하나씩 빼고 가장 좋은 자리로
        improved = False
        for i in range(len(chosen)):
            rest = chosen[:i] + chosen[i + 1:]
            base = dm[rest].min(axis=0) if rest else np.full(len(dem), 1e9)
            s = score(np.minimum(base[None, :], dm)) - bonus - bonus[rest].sum()
            if rest:
                s[cc[:, rest].min(axis=1) < MIN_GAP] = np.inf
            b = int(np.argmin(s))
            if s[b] < best - 1e-6:
                chosen[i], best, improved = b, s[b], True
        if not improved:
            break
    return sorted(chosen, key=lambda i: (cands[i][1], cands[i][0]))


def auto(cfg, count=None, d=D):
    """설정 → 자동 구멍 [{at: [x, y], clear: 여유 mm, plate: 판에도 뚫리는지}] (위 → 아래, 왼 → 오른 순)."""
    c = copy.deepcopy(cfg)
    c.setdefault("board", {})["holes"] = []
    m = model.build(c)
    cands, outline = candidates(m, d)
    bb = outline.BBox()
    n = count or c["board"].get("hole_count") or default_count(m, (pcbnew.ToMM(bb.GetWidth()), pcbnew.ToMM(bb.GetHeight())))
    if not isinstance(n, int) or not 1 <= n <= 32:
        raise ValueError(f"board.hole_count = {n!r}: 1 ~ 32")
    pick = choose(cands, demand(outline), n)
    return [dict(at=[cands[i][0], cands[i][1]], clear=cands[i][2], plate=cands[i][3]) for i in pick], n


def resolve(cfg):
    """board.holes = "auto" 면 좌표 목록으로 바꾼 설정 사본과 고른 구멍 정보, 아니면 (cfg, None)."""
    if not is_auto(cfg):
        return cfg, None
    if cfg["board"]["holes"] != "auto":
        raise ValueError(f'board.holes = {cfg["board"]["holes"]!r}: "auto" 또는 [[x, y], ...]')
    info, n = auto(cfg)
    c = copy.deepcopy(cfg)
    c["board"]["holes"] = [h["at"] for h in info]
    return c, dict(holes=info, wanted=n)
