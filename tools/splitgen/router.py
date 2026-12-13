"""2층 격자 A* 자동 배선 (keyboards/duo34/gen_pcb.py 라우터를 일반화).

저장된 .kicad_pcb 를 읽어 2패드 이상인 넷을 배선하고, (gnd_pour) 양면 GND 면 + 스티칭 비아를 넣어 제자리 저장한다.
좌표는 보드 절대 mm. 패드·구멍은 KiCad 가 만든 실제 모양(다각형)을 격자에 찍는다 (회전·깎인 모서리·장공 그대로).

사용: route(pcb_path, gnd_pour=True, net_order=None, log=print)
  → dict(routed=[...], failed=[...], tracks=n, vias=n, seconds=t)
실패한 넷이 있으면 그 넷을 맨 앞으로 옮겨 처음부터 다시 배선한다 (최대 attempts 번, 가장 좋은 결과 사용).
"""
import heapq
import math
import time

import numpy as np
import pcbnew

MM = pcbnew.FromMM
G = 0.127                        # 격자 (mm)
FREE, BLOCK = -1, -2
DIRS = [(0, 1, 1.0), (0, -1, 1.0), (1, 0, 1.0), (-1, 0, 1.0),
        (1, 1, 1.414), (1, -1, 1.414), (-1, 1, 1.414), (-1, -1, 1.414)]
VIA_COST = 30.0
LAYER_BIAS = (1.0, 1.15)         # 앞면(F) 약간 우선
WINDOW = 15.0                    # 연결마다 A* 를 출발·목표 bbox + 이 여백 안에서 먼저 시도 (mm)
MAX_EXPAND = 1_500_000           # 연결 하나당 A* 노드 확장 상한 (넘으면 실패로)
POWER = ["GND", "B+", "BAT", "RST", "VCC", "3V3", "5V", "VBUS", "RAW", "VSYS"]


def poly_points(chain):
    return np.array([(pcbnew.ToMM(chain.CPoint(i).x), pcbnew.ToMM(chain.CPoint(i).y)) for i in range(chain.PointCount())])


def even_odd(pts, CX, CY):
    """다각형 안쪽 셀 (짝홀 규칙)."""
    inside = np.zeros(CX.shape, bool)
    for (xa, ya), (xb, yb) in zip(pts, np.roll(pts, -1, axis=0)):
        cond = (ya > CY) != (yb > CY)
        xint = xa + (CY - ya) * (xb - xa) / ((yb - ya) if yb != ya else 1e-12)
        inside ^= cond & (CX < xint)
    return inside


class Router:
    def __init__(self, board, gnd_pour):
        self.board = board
        self.gnd_pour = gnd_pour
        ds = board.GetDesignSettings()
        nc = ds.m_NetSettings.GetDefaultNetclass()
        mm = lambda v, d: pcbnew.ToMM(v) if v and v > 0 else d
        self.clr = max(mm(nc.GetClearance(), 0.2), mm(ds.m_MinClearance, 0.2))
        self.tw = max(mm(nc.GetTrackWidth(), 0.25), mm(ds.m_TrackMinWidth, 0.2))
        self.via_d = mm(nc.GetViaDiameter(), 0.6)
        self.via_drill = mm(nc.GetViaDrill(), 0.3)
        self.edge_clr = mm(ds.m_CopperEdgeClearance, 0.3)

        self.outline = pcbnew.SHAPE_POLY_SET()
        board.GetBoardPolygonOutlines(self.outline, False)
        bb = self.outline.BBox()
        self.X0, self.Y0 = pcbnew.ToMM(bb.GetX()) - 0.5, pcbnew.ToMM(bb.GetY()) - 0.5
        self.W = int((pcbnew.ToMM(bb.GetWidth()) + 1) / G) + 1
        self.H = int((pcbnew.ToMM(bb.GetHeight()) + 1) / G) + 1
        ys, xs = np.mgrid[0:self.H, 0:self.W]
        self.CX = self.X0 + xs * G
        self.CY = self.Y0 + ys * G

        # 외곽 밖 + 가장자리 여유 → 막힘
        inner = pcbnew.SHAPE_POLY_SET(self.outline)
        inner.Inflate(MM(-(self.edge_clr + self.tw / 2 + 0.1)), pcbnew.CORNER_STRATEGY_ROUND_ALL_CORNERS, MM(0.02))
        inside = np.zeros((self.H, self.W), bool)
        for i in range(inner.OutlineCount()):
            inside |= even_odd(poly_points(inner.Outline(i)), self.CX, self.CY)
            for j in range(inner.HoleCount(i)):
                inside &= ~even_odd(poly_points(inner.Hole(i, j)), self.CX, self.CY)
        self.EDGE_BLOCK = ~inside

        guard = G * 0.75
        self.K_TRACK = self.kernel(self.clr + self.tw / 2 + guard)
        self.K_VIA = self.kernel(self.clr + self.via_d / 2 + guard)
        self.KR = max(max(abs(a), abs(b)) for a, b in self.K_VIA)
        self.reset()

    # ------------------------------------------------------------ 격자
    def reset(self):
        self.cop = np.full((2, self.H, self.W), FREE, dtype=np.int32)      # 0 = F.Cu, 1 = B.Cu
        self.net_ids = {}
        self.pad_cells = {}           # 넷 → [[(layer, iy, ix)], ...] 패드마다
        self.tracks, self.vias = [], []
        self.stitches = set()
        for fp in self.board.GetFootprints():
            gnd_pads = sum(1 for p in fp.Pads() if p.GetNetname() == "GND")
            for p in fp.Pads():
                if p.GetAttribute() == pcbnew.PAD_ATTRIB_NPTH or not p.IsOnCopperLayer():
                    self.mark_hole(p)
                    continue
                layers = [L for L, lid in ((0, pcbnew.F_Cu), (1, pcbnew.B_Cu)) if p.IsOnLayer(lid)]
                name = p.GetNetname()
                real = name and not name.startswith("unconnected-")
                val = self.nid(name) if real else BLOCK
                self.mark_pad(p, layers, val, G * 0.5)
                if p.GetDrillSizeX() > 0:
                    self.mark_hole(p, keep=True)
                if not real:
                    continue
                # 면으로 잇는 GND: 같은 풋프린트에 GND 패드가 여럿인 SMD 패드(핫스왑 소켓 등)는 배선하지 않는다
                if self.gnd_pour and name == "GND" and p.GetAttribute() == pcbnew.PAD_ATTRIB_SMD and gnd_pads > 1:
                    continue
                cells = self.mark_pad(p, layers, 0, -G * 0.6, write=False)
                if not cells:          # 패드가 격자보다 작으면 중심 셀
                    pos = p.GetPosition()
                    iy, ix = self.cell(pcbnew.ToMM(pos.x), pcbnew.ToMM(pos.y))
                    cells = [(L, iy, ix) for L in layers]
                self.pad_cells.setdefault(name, []).append(cells)
        for t in self.board.GetTracks():                  # 이미 있는 트랙·비아는 장애물
            n = self.nid(t.GetNetname()) if t.GetNetname() else BLOCK
            if t.Type() == pcbnew.PCB_VIA_T:
                x, y = pcbnew.ToMM(t.GetPosition().x), pcbnew.ToMM(t.GetPosition().y)
                self.mark_disk((0, 1), x, y, pcbnew.ToMM(t.GetWidth(pcbnew.F_Cu)) / 2 + G * 0.5, n)
            else:
                L = 0 if t.GetLayer() == pcbnew.F_Cu else 1
                self.mark_segment(L, pcbnew.ToMM(t.GetStart().x), pcbnew.ToMM(t.GetStart().y),
                                  pcbnew.ToMM(t.GetEnd().x), pcbnew.ToMM(t.GetEnd().y), pcbnew.ToMM(t.GetWidth()) / 2, n)

    def pad_cells_for(self, p):
        """패드 하나의 연결 지점 셀 (패드 안쪽)."""
        layers = [L for L, lid in ((0, pcbnew.F_Cu), (1, pcbnew.B_Cu)) if p.IsOnLayer(lid)]
        cells = self.mark_pad(p, layers, 0, -G * 0.6, write=False)
        if not cells:
            pos = p.GetPosition()
            iy, ix = self.cell(pcbnew.ToMM(pos.x), pcbnew.ToMM(pos.y))
            cells = [(L, iy, ix) for L in layers]
        return cells

    def nid(self, name):
        return self.net_ids.setdefault(name, len(self.net_ids))

    def kernel(self, r):
        n = int(math.ceil(r / G))
        return [(dy, dx) for dy in range(-n, n + 1) for dx in range(-n, n + 1) if math.hypot(dx, dy) * G <= r]

    def cell(self, x, y):
        return int(round((y - self.Y0) / G)), int(round((x - self.X0) / G))

    def xy(self, c):
        return (self.X0 + c[2] * G, self.Y0 + c[1] * G)

    def cells_box(self, x0, y0, x1, y1):
        i0, i1 = max(0, int((y0 - self.Y0) / G)), min(self.H, int((y1 - self.Y0) / G) + 2)
        j0, j1 = max(0, int((x0 - self.X0) / G)), min(self.W, int((x1 - self.X0) / G) + 2)
        return slice(i0, i1), slice(j0, j1)

    def mark_mask(self, layers, si, sj, m, val, write):
        if write:
            for L in layers:
                sub = self.cop[L, si, sj]
                sub[m] = val
        return [(L, si.start + a, sj.start + b) for L in layers for a, b in np.argwhere(m)]

    def mark_disk(self, layers, x, y, r, val, write=True):
        si, sj = self.cells_box(x - r, y - r, x + r, y + r)
        m = (self.CX[si, sj] - x) ** 2 + (self.CY[si, sj] - y) ** 2 <= r * r
        return self.mark_mask(layers, si, sj, m, val, write)

    def mark_poly(self, layers, poly, val, write=True):
        if poly.OutlineCount() == 0:
            return []
        bb = poly.BBox()
        si, sj = self.cells_box(pcbnew.ToMM(bb.GetLeft()), pcbnew.ToMM(bb.GetTop()),
                                pcbnew.ToMM(bb.GetRight()), pcbnew.ToMM(bb.GetBottom()))
        m = np.zeros((si.stop - si.start, sj.stop - sj.start), bool)
        for i in range(poly.OutlineCount()):
            m |= even_odd(poly_points(poly.Outline(i)), self.CX[si, sj], self.CY[si, sj])
        return self.mark_mask(layers, si, sj, m, val, write)

    def mark_pad(self, p, layers, val, margin, write=True):
        """패드 실제 모양. margin > 0 → 장애물용(넉넉히), margin < 0 → 연결 지점용(확실히 패드 안)."""
        lid = pcbnew.F_Cu if 0 in layers else pcbnew.B_Cu
        poly = pcbnew.SHAPE_POLY_SET()
        p.TransformShapeToPolygon(poly, lid, MM(max(margin, 0)), MM(0.01), pcbnew.ERROR_OUTSIDE)
        if margin < 0:
            poly.Inflate(MM(margin), pcbnew.CORNER_STRATEGY_ROUND_ALL_CORNERS, MM(0.01))
        return self.mark_poly(layers, poly, val, write)

    def mark_hole(self, p, keep=False):
        """구멍(NPTH·장공) → 양면 막힘. keep: PTH 구멍은 이미 패드 넷으로 찍혀 있으니 비아만 못 두게 별도 표시 안 함."""
        if keep or p.GetDrillSizeX() <= 0:
            return
        poly = pcbnew.SHAPE_POLY_SET()
        # NPTH 는 KiCad 가 기판 가장자리로 보므로 구리-가장자리 간격(보통 0.3)까지 띄운다 (트랙 팽창은 일반 간격만큼)
        p.TransformHoleToPolygon(poly, MM(max(0.05, self.edge_clr - self.clr + 0.05)), MM(0.01), pcbnew.ERROR_OUTSIDE)
        self.mark_poly((0, 1), poly, BLOCK)

    def mark_segment(self, L, xa, ya, xb, yb, r, n):
        m = int(math.hypot(xb - xa, yb - ya) / (G * 0.5)) + 1
        out = []
        for k in range(m + 1):
            t = k / m
            px, py = xa + (xb - xa) * t, ya + (yb - ya) * t
            self.mark_disk((L,), px, py, r + G * 0.5, n)
            out.append((L,) + self.cell(px, py))
        return out

    def dilate(self, mask, ker):
        H, W = mask.shape
        out = np.zeros_like(mask)
        for dy, dx in ker:
            ys0, ys1 = max(0, dy), H + min(0, dy)
            xs0, xs1 = max(0, dx), W + min(0, dx)
            out[ys0:ys1, xs0:xs1] |= mask[ys0 - dy:ys1 - dy, xs0 - dx:xs1 - dx]
        return out

    def blocked_maps(self, n, win):
        """창(i0, i1, j0, j1) 안의 막힘 지도. 가장자리 효과를 피해 커널 반경만큼 넓혀 계산하고 잘라낸다."""
        i0, i1, j0, j1 = win
        a0, a1 = max(0, i0 - self.KR), min(self.H, i1 + self.KR)
        b0, b1 = max(0, j0 - self.KR), min(self.W, j1 + self.KR)
        sub = self.cop[:, a0:a1, b0:b1]
        other = (sub != FREE) & (sub != n)
        hard = sub == BLOCK
        edge = self.EDGE_BLOCK[a0:a1, b0:b1]
        bt = np.stack([self.dilate(other[L], self.K_TRACK) | edge | hard[L] for L in (0, 1)])
        bv = self.dilate(other[0] | other[1], self.K_VIA) | edge | hard[0] | hard[1]
        ci, cj = slice(i0 - a0, i0 - a0 + (i1 - i0)), slice(j0 - b0, j0 - b0 + (j1 - j0))
        return bt[:, ci, cj], bv[ci, cj]

    # ------------------------------------------------------------ 탐색
    def astar(self, starts, goals, bt, bv, win):
        i0, i1, j0, j1 = win
        goal_set = set(goals)
        gy = np.array([g[1] for g in goals])
        gx = np.array([g[2] for g in goals])
        gy0, gy1, gx0, gx1 = gy.min(), gy.max(), gx.min(), gx.max()

        def h(iy, ix):
            dy = max(gy0 - iy, 0, iy - gy1)
            dx = max(gx0 - ix, 0, ix - gx1)
            return max(dx, dy) + 0.414 * min(dx, dy)

        dist, prev, pq = {}, {}, []
        for s in starts:
            if i0 <= s[1] < i1 and j0 <= s[2] < j1:
                dist[s] = 0.0
                heapq.heappush(pq, (h(s[1], s[2]), 0.0, s))
        expanded = 0
        while pq:
            f, d, s = heapq.heappop(pq)
            if d > dist.get(s, 1e18):
                continue
            if s in goal_set:
                path = [s]
                while path[-1] in prev:
                    path.append(prev[path[-1]])
                return path[::-1]
            expanded += 1
            if expanded > MAX_EXPAND:
                return None
            L, iy, ix = s
            for dy, dx, c in DIRS:
                ny, nx = iy + dy, ix + dx
                if not (i0 <= ny < i1 and j0 <= nx < j1):
                    continue
                t = (L, ny, nx)
                if bt[L, ny - i0, nx - j0] and t not in goal_set:
                    continue
                nd = d + c * LAYER_BIAS[L]
                if nd < dist.get(t, 1e18):
                    dist[t] = nd
                    prev[t] = s
                    heapq.heappush(pq, (nd + h(ny, nx), nd, t))
            if not bv[iy - i0, ix - j0]:
                t = (1 - L, iy, ix)
                nd = d + VIA_COST
                if nd < dist.get(t, 1e18):
                    dist[t] = nd
                    prev[t] = s
                    heapq.heappush(pq, (nd + h(iy, ix), nd, t))
        return None

    def los(self, a, b, L, bt, win):
        (xa, ya), (xb, yb) = self.xy(a), self.xy(b)
        n = int(math.hypot(xb - xa, yb - ya) / (G * 0.4)) + 1
        for k in range(n + 1):
            t = k / n
            iy, ix = self.cell(xa + (xb - xa) * t, ya + (yb - ya) * t)
            if not (win[0] <= iy < win[1] and win[2] <= ix < win[3]):
                return False
            if bt[L, iy - win[0], ix - win[2]] and self.cop[L, iy, ix] == FREE:
                return False
        return True

    def smooth(self, run, L, bt, win):
        out = [run[0]]
        i = 0
        while i < len(run) - 1:
            j = len(run) - 1
            while j > i + 1 and not self.los(run[i], run[j], L, bt, win):
                j -= 1
            out.append(run[j])
            i = j
        return out

    def commit_path(self, name, path, bt, win):
        n = self.nid(name)
        runs, cur = [], [path[0]]
        for a, b in zip(path, path[1:]):
            if a[0] != b[0]:
                runs.append(cur)
                self.vias.append((name, self.xy(a)))
                self.mark_disk((0, 1), *self.xy(a), self.via_d / 2 + G * 0.5, n)
                cur = [b]
            else:
                cur.append(b)
        runs.append(cur)
        added = []
        for run in runs:
            L = run[0][0]
            pts = self.smooth(run, L, bt, win) if len(run) > 1 else run
            for a, b in zip(pts, pts[1:]):
                self.tracks.append((name, L, self.xy(a), self.xy(b)))
                added += self.mark_segment(L, *self.xy(a), *self.xy(b), self.tw / 2, n)   # 트랙 중심선 = 다음 분기 출발점
            added.append(run[0])
            added.append(run[-1])
        return added

    def window(self, cells, margin):
        iy = [c[1] for c in cells]
        ix = [c[2] for c in cells]
        k = int(margin / G)
        return (max(0, min(iy) - k), min(self.H, max(iy) + k + 1), max(0, min(ix) - k), min(self.W, max(ix) + k + 1))

    def route_net(self, name):
        merged = []                    # 같은 패드(셀 공유)끼리 묶기
        for g in self.pad_cells.get(name, []):
            gs = set(g)
            for m in merged:
                if m & gs:
                    m |= gs
                    break
            else:
                merged.append(gs)
        if len(merged) < 2:
            return True
        if name == "GND" and self.gnd_pour:     # 면이 양면 패드를 잇는다. 한 면에만 있는 패드만 양면 패드까지 배선
            smd = [m for m in merged if len({c[0] for c in m}) == 1]  # (면 채운 뒤 끊긴 곳은 repair_gnd 가 잇는다)
            tht = [m for m in merged if m not in smd]
            if tht:
                tree, rest = set().union(*tht), smd
            else:
                tree, rest = set(merged[0]), merged[1:]
        else:
            tree, rest = set(merged[0]), merged[1:]
        return self.connect(name, tree, rest)

    def connect(self, name, tree, rest):
        """셀 집합 tree 에서 rest 의 각 셀 묶음까지 차례로 A* 로 잇는다. 하나라도 못 이으면 False."""
        n = self.nid(name)
        rest = list(rest)
        while rest:
            goals = set().union(*rest)
            path = None
            for margin in (WINDOW, 1e9):
                win = self.window(list(goals) + list(tree), margin)
                bt, bv = self.blocked_maps(n, win)
                path = self.astar(list(tree), list(goals), bt, bv, win)
                if path:
                    break
            if path is None:
                return False
            end = path[-1]
            hit = next(r for r in rest if end in r)
            rest.remove(hit)
            tree |= hit
            tree |= set(self.commit_path(name, path, bt, win))
        return True

    def stitch_vias(self):
        """GND 스티칭 비아 (양면 GND 면 연결), 5 mm 격자에서 빈 곳."""
        gnd = self.nid("GND")
        win = (0, self.H, 0, self.W)
        bt, bv = self.blocked_maps(gnd, win)
        bb = self.outline.BBox()
        x0, y0 = pcbnew.ToMM(bb.GetLeft()), pcbnew.ToMM(bb.GetTop())
        x1, y1 = pcbnew.ToMM(bb.GetRight()), pcbnew.ToMM(bb.GetBottom())
        for yy in np.arange(y0 + 2.5, y1, 5.0):
            for xx in np.arange(x0 + 2.5, x1, 5.0):
                iy, ix = self.cell(xx, yy)
                if not (0 <= iy < self.H and 0 <= ix < self.W) or bv[iy, ix]:
                    continue
                si, sj = self.cells_box(xx - 1.2, yy - 1.2, xx + 1.2, yy + 1.2)
                if (self.cop[:, si, sj] != FREE).any() or self.EDGE_BLOCK[self.cells_box(xx - 0.9, yy - 0.9, xx + 0.9, yy + 0.9)].any():
                    continue
                self.vias.append(("GND", (xx, yy)))
                self.stitches.add((round(xx, 3), round(yy, 3)))
                self.mark_disk((0, 1), xx, yy, self.via_d / 2 + G * 0.5, gnd)

    def run(self, order, log):
        failed, routed = [], []
        for name in order:
            ok = self.route_net(name)
            (routed if ok else failed).append(name)
            if not ok:
                log(f"  route {name}: FAIL")
        return routed, failed


def default_order(r):
    nets = [n for n, cells in r.pad_cells.items() if len(cells) >= 2]
    power = [n for n in POWER if n in nets]

    def span(n):
        cs = [c for g in r.pad_cells[n] for c in g]
        ys = [c[1] for c in cs]
        xs = [c[2] for c in cs]
        return (max(ys) - min(ys)) + (max(xs) - min(xs))

    return power + sorted((n for n in nets if n not in power), key=span)


def gnd_clusters(board):
    """면 채우기까지 반영한 GND 패드 연결 묶음 (큰 것부터). KiCad 연결 계산 사용."""
    board.BuildConnectivity()
    c = board.GetConnectivity()
    pads = [p for f in board.GetFootprints() for p in f.Pads() if p.GetNetname() == "GND"]
    seen, out = set(), []
    for p in pads:
        k = p.m_Uuid.AsString()
        if k in seen:
            continue
        grp = [q for q in c.GetConnectedItems(p) if q.Type() == pcbnew.PCB_PAD_T and q.GetNetname() == "GND"]
        ids = {q.m_Uuid.AsString() for q in grp} | {k}
        seen |= ids
        out.append([p] + [q for q in grp if q.m_Uuid.AsString() != k])
    return sorted(out, key=len, reverse=True)


def add_items(board, r, tracks, vias):
    V = lambda x, y: pcbnew.VECTOR2I(MM(float(x)), MM(float(y)))
    for name, L, (xa, ya), (xb, yb) in tracks:
        t = pcbnew.PCB_TRACK(board)
        t.SetStart(V(xa, ya))
        t.SetEnd(V(xb, yb))
        t.SetWidth(MM(r.tw))
        t.SetLayer(pcbnew.F_Cu if L == 0 else pcbnew.B_Cu)
        t.SetNet(board.FindNet(name))
        board.Add(t)
    for name, (x, y) in vias:
        v = pcbnew.PCB_VIA(board)
        v.SetPosition(V(x, y))
        v.SetWidth(MM(r.via_d))
        v.SetDrill(MM(r.via_drill))
        v.SetViaType(pcbnew.VIATYPE_THROUGH)
        v.SetNet(board.FindNet(name))
        board.Add(v)


def route(pcb_path, gnd_pour=True, net_order=None, log=print, attempts=3):
    t0 = time.time()
    pcb_path = str(pcb_path)
    board = pcbnew.LoadBoard(pcb_path)
    r = Router(board, gnd_pour)
    order = list(net_order) if net_order else default_order(r)
    best = None
    for k in range(attempts):
        if k:
            r = Router(board, gnd_pour)
        routed, failed = r.run(order, log)
        log(f"attempt {k + 1}: routed {len(routed)}, failed {len(failed)} {failed} ({time.time() - t0:.0f} s)")
        if best is None or len(failed) < len(best[1]):
            best = (routed, failed, list(r.tracks), list(r.vias), r)
        if not failed:
            break
        order = failed + [n for n in order if n not in failed]     # 실패한 넷 먼저
    routed, failed, tracks, vias, r = best
    r.tracks, r.vias = tracks, vias
    has_gnd = gnd_pour and board.FindNet("GND") is not None and "GND" in r.net_ids
    if has_gnd:
        r.stitch_vias()

    # ------------------------------------------------------------ 보드에 쓰기
    add_items(board, r, r.tracks, r.vias)
    if has_gnd:
        for lid in (pcbnew.F_Cu, pcbnew.B_Cu):
            z = pcbnew.ZONE(board)
            z.SetLayer(lid)
            z.SetNet(board.FindNet("GND"))
            for i in range(r.outline.OutlineCount()):
                z.Outline().AddOutline(r.outline.Outline(i))
            z.SetLocalClearance(MM(0.3))
            z.SetMinThickness(MM(0.25))
            z.SetThermalReliefGap(MM(0.5))
            z.SetThermalReliefSpokeWidth(MM(0.5))
            z.SetPadConnection(pcbnew.ZONE_CONNECTION_THT_THERMAL)    # SMD(소켓) 패드는 통째로, THT 만 열 차단 (spoke 부족 방지)
            z.SetIslandRemovalMode(pcbnew.ISLAND_REMOVAL_MODE_ALWAYS)
            board.Add(z)
    n_tracks, n_vias = len(r.tracks), len(r.vias)
    board.Save(pcb_path)
    if has_gnd:
        board = pcbnew.LoadBoard(pcb_path)    # 프로젝트와 함께 다시 열어야 존 채우기가 안정적
        pcbnew.ZONE_FILLER(board).Fill(board.Zones())
        # 채운 뒤 한 면이라도 GND 면에 닿지 않는 스티칭 비아는 빼고 다시 채운다 (배선 비아는 남김)
        zones = {z.GetLayer(): z for z in board.Zones()}
        stitched = lambda v: (round(pcbnew.ToMM(v.GetPosition().x), 3), round(pcbnew.ToMM(v.GetPosition().y), 3)) in r.stitches
        dead = [v for v in board.GetTracks() if v.Type() == pcbnew.PCB_VIA_T and v.GetNetname() == "GND" and stitched(v)
                and not all(zones[l].GetFilledPolysList(l).Contains(v.GetPosition()) for l in (pcbnew.F_Cu, pcbnew.B_Cu))]
        for v in dead:
            board.Remove(v)
        if dead:
            pcbnew.ZONE_FILLER(board).Fill(board.Zones())
        n_vias -= len(dead)
        log(f"dangling GND vias removed: {len(dead)}")
        # 면이 섬으로 끊겨 따로 노는 GND 패드 묶음은 큰 묶음까지 트랙으로 잇고 다시 채운다 (최대 2번)
        for rnd in range(2):
            cl = gnd_clusters(board)
            if len(cl) <= 1:
                break
            t0n, v0n = len(r.tracks), len(r.vias)
            tree = {c for p in cl[0] for c in r.pad_cells_for(p)}
            ok = sum(r.connect("GND", tree, [{c for p in small for c in r.pad_cells_for(p)}]) for small in cl[1:])
            add_items(board, r, r.tracks[t0n:], r.vias[v0n:])
            n_tracks, n_vias = n_tracks + len(r.tracks) - t0n, n_vias + len(r.vias) - v0n
            pcbnew.ZONE_FILLER(board).Fill(board.Zones())
            log(f"GND repair {rnd + 1}: 끊긴 묶음 {len(cl) - 1}, 이음 {ok}")
        board.Save(pcb_path)
    board.BuildConnectivity()      # 면 채우기까지 끝난 뒤 실제로 남은 미연결 (KiCad 연결 계산)
    left = board.GetConnectivity().GetUnconnectedCount(True)
    return dict(routed=routed, failed=failed, tracks=n_tracks, vias=n_vias, unconnected=left,
                seconds=round(time.time() - t0, 1))
