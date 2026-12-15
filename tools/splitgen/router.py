"""2층 격자 A* 자동 배선 (keyboards/duo34/gen_pcb.py 라우터를 일반화).

저장된 .kicad_pcb 를 읽어 2패드 이상인 넷을 배선하고, (gnd_pour) 양면 GND 면 + 스티칭 비아를 넣어 제자리 저장한다.
좌표는 보드 절대 mm. 패드·구멍은 KiCad 가 만든 실제 모양(다각형)을 격자에 찍는다 (회전·깎인 모서리·장공 그대로).

사용: route(pcb_path, gnd_pour=True, net_order=None, log=print)
  → dict(routed=[...], failed=[...], tracks=n, vias=n, seconds=t)
실패한 넷이 있으면 그 넷을 맨 앞으로 옮겨 처음부터 다시 배선한다 (최대 attempts 번, 가장 좋은 결과 사용).
"""
import fnmatch
import heapq
import json
import math
import re
import time
import zlib

import numpy as np
import pcbnew

MM = pcbnew.FromMM
G = 0.127                        # 격자 (mm)
FREE, BLOCK = -1, -2
DIRS = [(0, 1, 1.0), (0, -1, 1.0), (1, 0, 1.0), (-1, 0, 1.0),
        (1, 1, 1.414), (1, -1, 1.414), (-1, 1, 1.414), (-1, -1, 1.414)]
VIA_COST = 100.0                 # 칸 단위 (30 → 100: 신호 비아 −26%, 시간 거의 같음. 150 은 더 줄지만 느림)
LAYER_BIAS = (1.0, 1.0)          # 층 치우침 없음 (예전 F 1.0 / B 1.15 는 뒷면 SMD 패드에서 비아 찍고 앞면으로 가게 했다)
DIR_BIAS = 0.3                   # 가로로 긴 넷은 B 칸 값 ×1.3, 세로로 긴 넷은 F ×1.3 (행·열이 다른 층으로 갈려 비아가 준다)
WINDOW = 15.0                    # 연결마다 A* 를 출발·목표 bbox + 이 여백 안에서 먼저 시도 (mm)
MAX_EXPAND = 1_500_000           # 연결 하나당 A* 노드 확장 상한 (넘으면 실패로)
SOFT_COST = 40.0                 # 뜯을 후보 찾기에서 다른 넷 배선을 가로지르는 칸 값
RIPUP_ROUNDS = 2
VIA_COST_HI = 300.0              # 비아 줄이기: 비아 많은 신호 넷을 이 비아 값으로 다시 놓아 본다
VIA_LEN_MAX = 1.3                # 비아 줄이기: 새 배선 길이가 원래의 이 배 (+1 mm) 이하일 때만 바꾼다
VIA_MIN = 4                      # 비아 줄이기: 꼭 필요한 것 빼고 비아가 이만큼 이상인 넷만 (적은 넷은 얻는 게 적고 시간만 든다)
VIA_NETS = 4                     # 비아 줄이기: 한 번에 다시 놓아 볼 넷 수 상한 (넷 하나 다시 놓기가 처음 배선만큼 들어 시간 제한)
VIA_ROUNDS = 0                   # 비아 줄이기 횟수. 기본 끔: VIA_COST 100 위에서는 4 보드 합 −7 비아에 시간 1.3~2배 (1 로 켜기)
PREFER_COST = 2.0                # route.prefer: 선호하지 않는 층의 칸 값 배수
HEUR_W = 1.0                     # 가중 A*: f = g + W·h (1.5 는 시험에서 실패·rip-up 이 늘어 더 느렸다 → 1.0)
POWER = ["GND", "B+", "BAT", "RST", "VCC", "3V3", "5V", "VBUS", "RAW", "VSYS"]
POWER_NETS = [n for n in POWER if n != "RST"]   # 굵게 까는 전원 넷 (RST 는 신호). kicad_pcb 가 "Power" 넷클래스로 묶는다
POWER_W = 0.4                    # 전원 넷 트랙 폭 기본값 (mm). 라우터는 보드 넷클래스 폭을 읽고, 이 값은 생성기 기본값
STITCH_R = 20.0                  # 양면 GND 면이 겹치는 곳은 어디서나 이 거리(mm) 안에 앞·뒤를 잇는 점 (비아·스루홀 GND 패드)


AUTO_GROUP = "autoroute"          # 라우터가 놓은 트랙·비아는 이 그룹에 (그룹 밖 트랙 = 사용자가 그린 것, 다시 배선해도 남김)
AUTO_ZONE = "autoroute_gnd"       # 라우터가 놓은 GND 면 이름


def merge_groups(groups):
    """셀 묶음 목록 → 셀을 공유하는 것끼리 (이어서) 합친 목록. 입력 순서 유지."""
    out = []
    for g in groups:
        gs = set(g)
        hit = [i for i, m in enumerate(out) if m & gs]
        if not hit:
            out.append(gs)
            continue
        for i in hit:
            gs |= out[i]
        out[hit[0]] = gs                    # 처음 맞은 자리에 (하나만 맞으면 예전과 같은 순서·결과)
        out = [m for i, m in enumerate(out) if i not in hit[1:]]
    return out


def is_auto(item):
    g = item.GetParentGroup()
    return g is not None and g.GetName() == AUTO_GROUP


def auto_group(board):
    for g in board.Groups():
        if g.GetName() == AUTO_GROUP:
            return g
    g = pcbnew.PCB_GROUP(board)
    g.SetName(AUTO_GROUP)
    board.Add(g)
    return g


def clear_auto(board, fresh=False):
    """지난 자동 배선(그룹 autoroute 의 트랙·비아, 이름 autoroute_gnd 인 면)을 지운다. fresh 면 트랙·비아·GND 면 전부.
    반환: (지운 트랙·비아 수, 남은 사용자 트랙·비아 수)."""
    gone = [t for t in board.GetTracks() if fresh or is_auto(t)]
    for t in gone:
        board.Remove(t)
        t.thisown = False
    for z in list(board.Zones()):
        if z.GetZoneName() == AUTO_ZONE or (fresh and z.GetNetname() == "GND"):
            board.Remove(z)
            z.thisown = False
    for g in list(board.Groups()):
        if g.GetName() == AUTO_GROUP:
            board.Remove(g)
            g.thisown = False
    return len(gone), len(board.GetTracks())


def fp_key(f):
    """풋프린트 정렬 열쇠. KiCad 는 파일에 UUID 순으로 저장해 읽는 순서가 실행마다 달라질 수 있다 → 늘 이 순서로 읽는다."""
    p = f.GetPosition()
    return (f.GetReference(), p.x, p.y)


def pad_key(p):
    q = p.GetPosition()
    return (p.GetParentFootprint().GetReference(), p.GetNumber(), q.x, q.y)


def item_key(t):
    a, b = t.GetStart(), t.GetEnd()
    return (t.Type(), t.GetLayer(), a.x, a.y, b.x, b.y, t.GetNetname())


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
    def __init__(self, board, gnd_pour, keep_pads=False, prefer=None):
        """keep_pads: 패드·구멍만 찍은 격자(pad_state)를 따로 남긴다 → 같은 배치의 (편집된) 보드에 다시 쓴다 (route_edit 캐시)."""
        self.board = board
        self.gnd_pour = gnd_pour
        self.keep_pads = keep_pads
        self.pad_state = None
        self.prefer = prefer or {}       # 넷 이름 패턴 → "F" | "B" (route.prefer, <이름>.route.json)
        ds = board.GetDesignSettings()
        nc = ds.m_NetSettings.GetDefaultNetclass()
        mm = lambda v, d: pcbnew.ToMM(v) if v and v > 0 else d
        self.clr = max(mm(nc.GetClearance(), 0.2), mm(ds.m_MinClearance, 0.2))
        self.tw = max(mm(nc.GetTrackWidth(), 0.25), mm(ds.m_TrackMinWidth, 0.2))
        self.via_d = mm(nc.GetViaDiameter(), 0.6)
        self.via_drill = mm(nc.GetViaDrill(), 0.3)
        self.edge_clr = mm(ds.m_CopperEdgeClearance, 0.3)
        self.ns = ds.m_NetSettings
        self.net_w = {}                  # 넷 → 트랙 폭 (넷클래스, 최소 self.tw)
        self.k_cache, self.edge_cache = {}, {}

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
        self.k_cache[self.tw] = self.K_TRACK
        self.edge_cache[self.tw] = self.EDGE_BLOCK
        # 비아는 트랙보다 굵다 → 가장자리 막힘을 반지름 차이만큼 넓힌 것 (비아 자리 검사용)
        self.EDGE_VIA = self.dilate(self.EDGE_BLOCK, self.kernel(self.via_d / 2 - self.tw / 2 + G * 0.5))
        self.keepouts()
        self.reset()

    def keepouts(self):
        """KiCad 규칙 영역(트랙·비아 금지) → 막힘. 트랙 금지는 그 층 칸을 굵은 트랙 반폭만큼 넓혀 KEEP_T[층] 에,
        비아 금지는 비아 반지름만큼 넓혀 KEEP_V 에 (reset 이 KEEP_T 를 BLOCK 으로 찍고, blocked_maps 가 KEEP_V 를 비아 막힘에 더한다)."""
        self.KEEP_T = np.zeros((2, self.H, self.W), bool)
        self.KEEP_V = np.zeros((self.H, self.W), bool)
        self.keep_n = 0
        self.keep_pads_in = set()        # 트랙 금지 영역 안에 있는 패드 (참조.번호)
        for z in sorted(self.board.Zones(), key=lambda z: z.GetZoneName()):
            if not z.GetIsRuleArea() or not (z.GetDoNotAllowTracks() or z.GetDoNotAllowVias()):
                continue
            self.keep_n += 1
            layers = [L for L, lid in ((0, pcbnew.F_Cu), (1, pcbnew.B_Cu)) if z.IsOnLayer(lid)]
            if z.GetDoNotAllowTracks():      # 금지 영역 안 패드는 트랙이 못 나온다 → 알림 (배선 실패 원인)
                self.keep_pads_in |= {f"{p.GetParentFootprint().GetReference()}.{p.GetNumber()}"
                                      for fp in self.board.GetFootprints() for p in fp.Pads()
                                      if p.GetNetname() and any(p.IsOnLayer(lid) for L, lid in ((0, pcbnew.F_Cu), (1, pcbnew.B_Cu))
                                                                if L in layers)
                                      and z.Outline().Contains(p.GetPosition())}
            for flag, grow, dest in ((z.GetDoNotAllowTracks(), max(POWER_W, self.tw) / 2 + G * 0.5, "t"),
                                     (z.GetDoNotAllowVias(), self.via_d / 2 + G * 0.5, "v")):
                if not flag or not layers:
                    continue
                poly = pcbnew.SHAPE_POLY_SET(z.Outline())
                poly.Inflate(MM(grow), pcbnew.CORNER_STRATEGY_ROUND_ALL_CORNERS, MM(0.01))
                m = np.zeros((self.H, self.W), bool)
                for i in range(poly.OutlineCount()):
                    m |= even_odd(poly_points(poly.Outline(i)), self.CX, self.CY)
                if dest == "v":
                    self.KEEP_V |= m
                else:
                    for L in layers:
                        self.KEEP_T[L] |= m

    # ------------------------------------------------------------ 격자
    def reset(self):
        self.cop = np.full((2, self.H, self.W), FREE, dtype=np.int32)      # 0 = F.Cu, 1 = B.Cu
        self.cop[self.KEEP_T] = BLOCK          # 금지 영역 (패드는 아래에서 그 위에 다시 찍힌다)
        self.net_ids = {}
        self.pad_cells = {}           # 넷 → [[(layer, iy, ix)], ...] 패드마다
        self.tracks, self.vias = [], []
        self.stitches = set()
        for fp in sorted(self.board.GetFootprints(), key=fp_key):
            gnd_pads = sum(1 for p in fp.Pads() if p.GetNetname() == "GND")
            for p in sorted(fp.Pads(), key=pad_key):
                if p.GetAttribute() == pcbnew.PAD_ATTRIB_NPTH or not p.IsOnCopperLayer():
                    self.mark_hole(p)
                    continue
                layers = [L for L, lid in ((0, pcbnew.F_Cu), (1, pcbnew.B_Cu)) if p.IsOnLayer(lid)]
                name = p.GetNetname()
                real = bool(name)       # 연결 없는 핀도 같은 번호 패드가 둘(양면 잭 등)이면 이어야 한다
                val = self.nid(name) if real else BLOCK
                self.mark_pad(p, layers, val, G * 0.5)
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
        if self.keep_pads:
            self.pad_state = (self.cop.copy(), dict(self.net_ids), {k: [list(g) for g in v] for k, v in self.pad_cells.items()})
        self.reset_tracks()

    def reset_tracks(self):
        for t in sorted(self.board.GetTracks(), key=item_key):     # 이미 있는 트랙·비아는 장애물
            n = self.nid(t.GetNetname()) if t.GetNetname() else BLOCK
            if t.Type() == pcbnew.PCB_VIA_T:
                x, y = pcbnew.ToMM(t.GetPosition().x), pcbnew.ToMM(t.GetPosition().y)
                self.mark_disk((0, 1), x, y, pcbnew.ToMM(t.GetWidth(pcbnew.F_Cu)) / 2 + G * 0.5, n)
            else:
                L = 0 if t.GetLayer() == pcbnew.F_Cu else 1
                self.mark_segment(L, pcbnew.ToMM(t.GetStart().x), pcbnew.ToMM(t.GetStart().y),
                                  pcbnew.ToMM(t.GetEnd().x), pcbnew.ToMM(t.GetEnd().y), pcbnew.ToMM(t.GetWidth()) / 2, n)
        self.user_groups()
        self.base = self.cop.copy()        # 배선 전 (패드·구멍·기존 트랙) — 뜯어낼 때 되돌릴 기준

    def user_groups(self):
        """이미 있는 (사용자) 트랙·비아: 트랙 셀 + KiCad 연결로 닿은 패드 셀을 그 넷의 묶음 하나로 더한다.
        → 사용자가 이어 둔 패드끼리는 다시 잇지 않고, 남은 패드는 그 트랙에서 가지를 친다. 패드에 안 닿은 조각은 장애물만."""
        tracks = sorted((t for t in self.board.GetTracks() if t.GetNetname()), key=item_key)
        if not tracks:
            return
        self.board.BuildConnectivity()
        c = self.board.GetConnectivity()
        for t in tracks:
            name = t.GetNetname()
            pads = sorted((q for q in c.GetConnectedItems(t) if q.Type() == pcbnew.PCB_PAD_T), key=pad_key)
            if not pads or name not in self.pad_cells:
                continue
            if t.Type() == pcbnew.PCB_VIA_T:
                iy, ix = self.cell(pcbnew.ToMM(t.GetPosition().x), pcbnew.ToMM(t.GetPosition().y))
                cells = [(0, iy, ix), (1, iy, ix)]
            else:
                L = 0 if t.GetLayer() == pcbnew.F_Cu else 1
                cells = self.mark_segment(L, pcbnew.ToMM(t.GetStart().x), pcbnew.ToMM(t.GetStart().y),
                                          pcbnew.ToMM(t.GetEnd().x), pcbnew.ToMM(t.GetEnd().y), 0, self.nid(name))
            self.pad_cells[name].append(sorted(set(cells) | {x for q in pads for x in self.pad_cells_for(q)}))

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

    def width(self, name):
        """넷의 트랙 폭: 보드 넷클래스(전원 넷은 "Power") 폭. 기본 폭보다 좁게는 안 깐다."""
        if name not in self.net_w:
            w = self.tw
            nc = self.ns.GetEffectiveNetClass(name) if name else None
            if nc is not None and nc.GetTrackWidth() > 0:
                w = max(w, round(pcbnew.ToMM(nc.GetTrackWidth()), 4))
            self.net_w[name] = w
        return self.net_w[name]

    def k_track(self, w):
        """폭 w 트랙 중심이 못 들어가는 칸 (다른 넷 구리에서 간격 + 반폭) 팽창 커널."""
        if w not in self.k_cache:
            self.k_cache[w] = self.kernel(self.clr + w / 2 + G * 0.75)
        return self.k_cache[w]

    def edge_for(self, w):
        """폭 w 트랙의 가장자리 막힘 (기본 폭 막힘을 반폭 차이만큼 넓힘)."""
        if w not in self.edge_cache:
            self.edge_cache[w] = self.dilate(self.EDGE_BLOCK, self.kernel((w - self.tw) / 2 + G * 0.5))
        return self.edge_cache[w]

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
        if si.stop <= si.start or sj.stop <= sj.start:      # 격자(기판) 밖
            return []
        m = (self.CX[si, sj] - x) ** 2 + (self.CY[si, sj] - y) ** 2 <= r * r
        return self.mark_mask(layers, si, sj, m, val, write)

    def mark_poly(self, layers, poly, val, write=True):
        if poly.OutlineCount() == 0:
            return []
        bb = poly.BBox()
        si, sj = self.cells_box(pcbnew.ToMM(bb.GetLeft()), pcbnew.ToMM(bb.GetTop()),
                                pcbnew.ToMM(bb.GetRight()), pcbnew.ToMM(bb.GetBottom()))
        if si.stop <= si.start or sj.stop <= sj.start:      # 격자(기판) 밖 패드 — 배선하지 않음 (DRC 가 기판 밖으로 잡음)
            return []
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

    def mark_hole(self, p):
        """구멍(NPTH·장공) → 양면 막힘. PTH 구멍은 패드 넷으로 이미 찍혀 있어 따로 표시하지 않는다."""
        if p.GetDrillSizeX() <= 0:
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

    def blocked_maps(self, n, win, soft=False, w=None):
        """창(i0, i1, j0, j1) 안의 막힘 지도. 가장자리 효과를 피해 커널 반경만큼 넓혀 계산하고 잘라낸다.
        soft: 다른 넷의 '배선한' 트랙·비아는 막지 않고 따로 (지날 수는 있지만 비싼 칸) — 뜯어낼 넷 찾기용.
        w: 트랙 폭 (없으면 기본 폭). 트랙 막힘·가장자리 막힘이 이 폭 기준."""
        w = self.tw if w is None else w
        kt = self.k_track(w)
        R = max(self.KR, max(max(abs(a), abs(b)) for a, b in kt))
        i0, i1, j0, j1 = win
        a0, a1 = max(0, i0 - R), min(self.H, i1 + R)
        b0, b1 = max(0, j0 - R), min(self.W, j1 + R)
        sub = self.cop[:, a0:a1, b0:b1]
        other = (sub != FREE) & (sub != n)
        routed = other & (self.base[:, a0:a1, b0:b1] == FREE) if soft else None
        if soft:
            other = other & ~routed
        hard = sub == BLOCK
        edge = self.edge_for(w)[a0:a1, b0:b1]
        bt = np.stack([self.dilate(other[L], kt) | edge | hard[L] for L in (0, 1)])
        bv = self.dilate(other[0] | other[1], self.K_VIA) | self.EDGE_VIA[a0:a1, b0:b1] | hard[0] | hard[1] | self.KEEP_V[a0:a1, b0:b1]
        ci, cj = slice(i0 - a0, i0 - a0 + (i1 - i0)), slice(j0 - b0, j0 - b0 + (j1 - j0))
        if not soft:
            return bt[:, ci, cj], bv[ci, cj]
        st = np.stack([self.dilate(routed[L], kt) for L in (0, 1)]) & ~bt
        sv = self.dilate(routed[0] | routed[1], self.K_VIA) & ~bv
        return bt[:, ci, cj], bv[ci, cj], st[:, ci, cj], sv[ci, cj]

    # ------------------------------------------------------------ 탐색
    def astar(self, starts, goals, bt, bv, win, soft=None, via_cost=None, bias=None):
        """창 안 2층 격자 A*. soft = (st, sv): 그 칸에 들어가면 SOFT_COST 를 더한다 (다른 넷 배선을 가로지르는 경로 찾기).

        속도: 막힘 지도를 bytes 로 바꿔 두고, 칸은 (층, y, x) 튜플 대신 창 안 평면 번호 정수로 다룬다 (numpy 원소 접근·튜플 해시 회피).
        """
        st, sv = soft if soft else (None, None)
        via_cost = VIA_COST if via_cost is None else via_cost
        i0, i1, j0, j1 = win
        H, W = i1 - i0, j1 - j0
        P = H * W
        btb = np.ascontiguousarray(bt, dtype=np.uint8).tobytes()
        bvb = np.ascontiguousarray(bv, dtype=np.uint8).tobytes()
        stb = np.ascontiguousarray(st, dtype=np.uint8).tobytes() if st is not None else None
        svb = np.ascontiguousarray(sv, dtype=np.uint8).tobytes() if sv is not None else None
        enc = lambda c: c[0] * P + (c[1] - i0) * W + (c[2] - j0)
        goal_set = {enc(g) for g in goals if i0 <= g[1] < i1 and j0 <= g[2] < j1}
        if not goal_set:
            return None
        gy0 = min(g[1] for g in goals) - i0
        gy1 = max(g[1] for g in goals) - i0
        gx0 = min(g[2] for g in goals) - j0
        gx1 = max(g[2] for g in goals) - j0

        def h(y, x):
            dy = gy0 - y if y < gy0 else (y - gy1 if y > gy1 else 0)
            dx = gx0 - x if x < gx0 else (x - gx1 if x > gx1 else 0)
            return (dx + 0.414 * dy) if dx > dy else (dy + 0.414 * dx)

        INF = 1e18
        dist = [INF] * (2 * P)            # 리스트가 dict 보다 빠르다 (창 크기만큼 한 번 할당)
        prev = [-1] * (2 * P)
        pq = []
        for c in starts:
            if i0 <= c[1] < i1 and j0 <= c[2] < j1:
                k = enc(c)
                dist[k] = 0.0
                heapq.heappush(pq, (h(c[1] - i0, c[2] - j0), 0.0, k))
        bias0, bias1 = LAYER_BIAS if bias is None else bias
        dirs = [(dy, dx, c, dy * W + dx) for dy, dx, c in DIRS]
        expanded = 0
        push, pop = heapq.heappush, heapq.heappop
        while pq:
            f, d, k = pop(pq)
            if d > dist[k]:
                continue
            if k in goal_set:
                path = [k]
                while prev[path[-1]] >= 0:
                    path.append(prev[path[-1]])
                out = []
                for q in reversed(path):
                    L, r = divmod(q, P)
                    y, x = divmod(r, W)
                    out.append((L, y + i0, x + j0))
                return out
            expanded += 1
            if expanded > MAX_EXPAND:
                return None
            L, r = divmod(k, P)
            y, x = divmod(r, W)
            bias = bias1 if L else bias0
            for dy, dx, c, off in dirs:
                ny, nx = y + dy, x + dx
                if ny < 0 or ny >= H or nx < 0 or nx >= W:
                    continue
                t = k + off
                if btb[t] and t not in goal_set:
                    continue
                nd = d + c * bias
                if stb is not None and stb[t]:
                    nd += SOFT_COST
                if nd < dist[t]:
                    dist[t] = nd
                    prev[t] = k
                    hy = gy0 - ny if ny < gy0 else (ny - gy1 if ny > gy1 else 0)      # 휴리스틱 인라인 (함수 호출이 병목)
                    hx = gx0 - nx if nx < gx0 else (nx - gx1 if nx > gx1 else 0)
                    push(pq, (nd + HEUR_W * ((hx + 0.414 * hy) if hx > hy else (hy + 0.414 * hx)), nd, t))
            if not bvb[r]:
                t = k + P if L == 0 else k - P
                nd = d + via_cost + (SOFT_COST if svb is not None and svb[r] else 0)
                if nd < dist[t]:
                    dist[t] = nd
                    prev[t] = k
                    push(pq, (nd + HEUR_W * h(y, x), nd, t))
        return None

    def los(self, a, b, L, bt, win, n=None):
        (xa, ya), (xb, yb) = self.xy(a), self.xy(b)
        m = int(math.hypot(xb - xa, yb - ya) / (G * 0.4)) + 1     # 표본 수 (n 은 넷 번호라 다른 이름)
        for k in range(m + 1):
            t = k / m
            iy, ix = self.cell(xa + (xb - xa) * t, ya + (yb - ya) * t)
            if not (win[0] <= iy < win[1] and win[2] <= ix < win[3]):
                return False
            if bt[L, iy - win[0], ix - win[2]] and self.cop[L, iy, ix] != n:     # 막힌 칸은 자기 넷 칸일 때만 통과
                return False
        return True

    @staticmethod
    def octo(a, b):
        """a→b 를 45° 배수 조각으로 잇는 방법들: 곧으면 [[b]], 아니면 꺾는 점 하나짜리 두 가지 (대각 먼저 / 직선 먼저)."""
        dy, dx = b[1] - a[1], b[2] - a[2]
        ady, adx = abs(dy), abs(dx)
        if dy == 0 or dx == 0 or ady == adx:
            return [[b]]
        sy, sx = (1 if dy > 0 else -1), (1 if dx > 0 else -1)
        m = min(ady, adx)
        diag = (a[0], a[1] + sy * m, a[2] + sx * m)
        line = (a[0], a[1], a[2] + sx * (adx - m)) if adx > ady else (a[0], a[1] + sy * (ady - m), a[2])
        return [[diag, b], [line, b]]

    @staticmethod
    def sharp(u, a, b):
        """u→a 다음 a→b 가 90° 보다 크게 꺾이면 True (예각 모서리)."""
        if u is None:
            return False
        return (a[1] - u[1]) * (b[1] - a[1]) + (a[2] - u[2]) * (b[2] - a[2]) < 0

    def smooth(self, run, L, bt, win, n=None):
        """시선 지름길 + 45° 배수만: 멀리 있는 점부터, 곧게(0°/45°/90°) 닿거나 꺾는 점 하나로 닿으면 (두 조각 모두 시선 검사) 건너뛴다.
        직전 조각과 예각으로 꺾는 방법은 버린다. 인접 칸은 A* 걸음이라 늘 45° 배수."""
        out = [run[0]]
        i = 0
        while i < len(run) - 1:
            a, u = run[i], (out[-2] if len(out) > 1 else None)
            step = [run[i + 1]]
            for j in range(len(run) - 1, i + 1, -1):
                for pts in self.octo(a, run[j]):
                    if self.sharp(u, a, pts[0]):
                        continue
                    if all(self.los(p, q, L, bt, win, n) for p, q in zip([a] + pts, pts)):
                        step = pts
                        break
                else:
                    continue
                i = j
                break
            else:
                i += 1
            out += step
        merged = out[:2]                  # 같은 방향으로 이어진 조각은 하나로
        for c in out[2:]:
            p, q = merged[-2], merged[-1]
            d1, d2 = (q[1] - p[1], q[2] - p[2]), (c[1] - q[1], c[2] - q[2])
            if d1[0] * d2[1] == d1[1] * d2[0] and d1[0] * d2[0] + d1[1] * d2[1] > 0:
                merged[-1] = c
            else:
                merged.append(c)
        return merged

    def commit_path(self, name, path, bt, win, w=None, strict=False):
        """w: 트랙 폭. strict: 경로 칸이 모두 막힘 없는 칸 (굵은 트랙) → 지름길도 자기 넷 칸 예외 없이 검사."""
        w = self.tw if w is None else w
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
            pts = self.smooth(run, L, bt, win, None if strict else n) if len(run) > 1 else run
            for a, b in zip(pts, pts[1:]):
                self.tracks.append((name, L, self.xy(a), self.xy(b), w))
                added += self.mark_segment(L, *self.xy(a), *self.xy(b), w / 2, n)   # 트랙 중심선 = 다음 분기 출발점
            added.append(run[0])
            added.append(run[-1])
        return added

    def window(self, cells, margin):
        iy = [c[1] for c in cells]
        ix = [c[2] for c in cells]
        k = int(margin / G)
        return (max(0, min(iy) - k), min(self.H, max(iy) + k + 1), max(0, min(ix) - k), min(self.W, max(ix) + k + 1))

    def route_net(self, name, **kw):
        merged = merge_groups(self.pad_cells.get(name, []))     # 같은 패드·사용자 트랙(셀 공유)끼리 묶기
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
        if "bias" not in kw and self.bias_for(name):
            kw["bias"] = self.bias_for(name)
        if DIR_BIAS and "bias" not in kw:      # 가로로 긴 넷은 앞면, 세로로 긴 넷은 뒷면 (행·열이 다른 층에서 엇갈려 비아가 준다)
            cs = [c for m in merged for c in m]
            sy = max(c[1] for c in cs) - min(c[1] for c in cs)
            sx = max(c[2] for c in cs) - min(c[2] for c in cs)
            if sx > 2 * sy:
                kw["bias"] = (1.0, 1.0 + DIR_BIAS)
            elif sy > 2 * sx:
                kw["bias"] = (1.0 + DIR_BIAS, 1.0)
        return self.connect(name, tree, rest, **kw)

    def bias_for(self, name):
        """사용자 층 선호 (route.prefer, 첫 번째로 맞는 패턴): 다른 층 칸 값 ×PREFER_COST. 선호가 없으면 None."""
        side = next((s for pat, s in self.prefer.items() if fnmatch.fnmatchcase(name, pat)), None)
        return None if not side else (1.0, PREFER_COST) if side == "F" else (PREFER_COST, 1.0)

    def connect(self, name, tree, rest, via_cost=None, bias=None, margins=(WINDOW, 1e9), budget=None):
        """셀 집합 tree 에서 rest 의 각 셀 묶음까지 차례로 A* 로 잇는다. 하나라도 못 이으면 False.
        budget = (비아 수, 길이 mm): 놓은 비아가 이만큼 되거나 길이가 넘으면 바로 False (비아 줄이기에서 헛수고 줄임)."""
        n = self.nid(name)
        wide = self.width(name)
        rest = list(rest)
        t0, v0 = len(self.tracks), len(self.vias)
        while rest:
            if budget and (len(self.vias) - v0 >= budget[0]
                           or sum(math.dist(t[2], t[3]) for t in self.tracks[t0:]) > budget[1]):
                return False
            goals = set().union(*rest)
            path = None
            # 굵은 폭(전원)을 창 안에서 먼저, 안 되면 기본 폭으로 (창 → 보드 전체). 연결 하나마다 따로 정한다
            tries = ([(wide, margins[0], True)] if wide > self.tw else []) + [(self.tw, m, False) for m in margins]
            for w, margin, strict in tries:
                win = self.window(list(goals) + list(tree), margin)
                bt, bv = self.blocked_maps(n, win, w=w)
                starts, gl = list(tree), list(goals)
                if strict:              # 굵은 트랙은 끝점(패드 안)도 막힘 없는 칸에서만 — 패드 옆 다른 넷과 간격
                    def free(c):
                        return (win[0] <= c[1] < win[1] and win[2] <= c[2] < win[3]
                                and not bt[c[0], c[1] - win[0], c[2] - win[2]])
                    starts, gl = [c for c in starts if free(c)], [c for c in gl if free(c)]
                    if not starts or not gl:
                        continue
                path = self.astar(starts, gl, bt, bv, win, via_cost=via_cost, bias=bias)
                if path:
                    break
            if path is None:
                return False
            end = path[-1]
            hit = next(r for r in rest if end in r)
            rest.remove(hit)
            tree |= hit
            tree |= set(self.commit_path(name, path, bt, win, w, strict))
        return not budget or (len(self.vias) - v0 < budget[0]
                              and sum(math.dist(t[2], t[3]) for t in self.tracks[t0:]) <= budget[1])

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

    def groups(self, name):
        return merge_groups(self.pad_cells.get(name, []))

    def ripup(self, name):
        """넷 하나의 배선(트랙·비아)을 뜯어 격자를 배선 전으로 되돌린다."""
        n = self.nid(name)
        m = self.cop == n
        self.cop[m] = self.base[m]
        self.tracks = [t for t in self.tracks if t[0] != name]
        self.vias = [v for v in self.vias if v[0] != name]

    def blockers(self, name):
        """name 을 다른 넷 배선을 가로질러서라도 잇는 경로를 찾고, 그 경로가 지나는 넷들 (뜯어낼 후보)."""
        merged = self.groups(name)
        if len(merged) < 2:
            return set()
        n = self.nid(name)
        owner = {v: k for k, v in self.net_ids.items()}
        tree, rest, found = set(merged[0]), merged[1:], set()
        win = (0, self.H, 0, self.W)
        bt, bv, st, sv = self.blocked_maps(n, win, soft=True)
        while rest:
            goals = set().union(*rest)
            path = self.astar(list(tree), list(goals), bt, bv, win, soft=(st, sv))
            if path is None:
                return found
            for L, iy, ix in path:
                if st[L, iy, ix] or sv[iy, ix]:
                    sub = self.cop[:, max(0, iy - self.KR):iy + self.KR + 1, max(0, ix - self.KR):ix + self.KR + 1]
                    base = self.base[:, max(0, iy - self.KR):iy + self.KR + 1, max(0, ix - self.KR):ix + self.KR + 1]
                    for v in np.unique(sub[(sub >= 0) & (sub != n) & (base == FREE)]):
                        found.add(owner[int(v)])
            hit = next(r for r in rest if path[-1] in r)
            rest.remove(hit)
            tree |= hit | set(path)
        return found

    def run(self, order, log):
        failed, routed = [], []
        for name in order:
            ok = self.route_net(name)
            (routed if ok else failed).append(name)
            if not ok:
                log(f"  route {name}: FAIL")
        # 뜯고 다시 놓기: 실패한 넷마다 길을 막는 넷을 뜯어내고, 실패 넷을 먼저 놓은 뒤 뜯은 넷을 다시 놓는다
        for rnd in range(RIPUP_ROUNDS):
            if not failed:
                break
            for name in list(failed):
                if name not in failed:
                    continue
                block = self.blockers(name) - {name}
                if not block or len(block) > 6:
                    continue
                for b in block | {name}:
                    self.ripup(b)
                ok = self.route_net(name)
                again = [b for b in sorted(block) if not self.route_net(b)]
                log(f"  ripup {name} ← {sorted(block)}: {'ok' if ok else 'FAIL'}, 다시 실패 {again}")
                failed = [f for f in failed if f != name and f not in block] + ([] if ok else [name]) + again
                routed = [r for r in routed if r not in failed] + [x for x in [name, *sorted(block)] if x not in failed and x not in routed]
        return routed, failed

    def net_len(self, name):
        return sum(math.dist(a, b) for t in self.tracks if t[0] == name for a, b in [t[2:4]])

    def reduce_vias(self, log):
        """신호 비아 줄이기 (배선 다 끝난 뒤, 스티칭·GND 면 전): 비아 많은 신호 넷(GND 제외)을 하나씩 뜯어
        비아 값 VIA_COST_HI 로 다시 놓는다. 비아가 줄고 길이가 VIA_LEN_MAX 배 이하일 때만 새 배선, 아니면 원래대로.
        (넷 단위라 다른 넷이 만든 엇갈림은 못 푼다 — 그쪽은 VIA_COST·LAYER_BIAS·DIR_BIAS 가 본 배선에서 줄인다)"""
        before = sum(v[0] != "GND" for v in self.vias)
        for rnd in range(VIA_ROUNDS):
            cnt = {}
            for v in self.vias:
                if v[0] != "GND":
                    cnt[v[0]] = cnt.get(v[0], 0) + 1
            for name in list(cnt):
                ls = [{c[0] for c in g} for g in self.groups(name)]
                cnt[name] -= {0} in ls and {1} in ls            # 한 면 패드가 앞·뒤 둘 다 → 비아 1개는 꼭 필요
            gain = 0
            for name in sorted((k for k in cnt if cnt[k] >= VIA_MIN), key=lambda k: -cnt[k])[:VIA_NETS]:
                n = self.nid(name)
                cells = np.nonzero(self.cop == n)
                old_t = [t for t in self.tracks if t[0] == name]
                old_v = [v for v in self.vias if v[0] == name]
                old_len = self.net_len(name)
                self.ripup(name)
                # 창 여백 안에서만 (전체 보드는 느림). 비아·길이 한도에 닿는 순간 그만둔다
                if self.route_net(name, via_cost=VIA_COST_HI, margins=(WINDOW,),
                                  budget=(len(old_v), old_len * VIA_LEN_MAX + 1.0)):
                    gain += len(old_v) - sum(v[0] == name for v in self.vias)
                    continue
                self.ripup(name)               # 되돌리기: 격자 칸·트랙·비아 그대로
                self.cop[cells] = n
                self.tracks += old_t
                self.vias += old_v
            if not gain:
                break
        log(f"신호 비아 줄이기: {before} → {sum(v[0] != 'GND' for v in self.vias)}")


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
    pads = sorted((p for f in board.GetFootprints() for p in f.Pads() if p.GetNetname() == "GND"), key=pad_key)
    seen, out = set(), []
    for p in pads:
        k = p.m_Uuid.AsString()
        if k in seen:
            continue
        grp = [q for q in c.GetConnectedItems(p) if q.Type() == pcbnew.PCB_PAD_T and q.GetNetname() == "GND"]
        ids = {q.m_Uuid.AsString() for q in grp} | {k}
        seen |= ids
        out.append([p] + sorted((q for q in grp if q.m_Uuid.AsString() != k), key=pad_key))
    return sorted(out, key=len, reverse=True)      # 같은 크기는 pads 순서 그대로 (안정 정렬)


def unconnected(board):
    board.BuildConnectivity()
    return board.GetConnectivity().GetUnconnectedCount(True)


def prune_stitches(board, stitched, log, R=STITCH_R):
    """면을 채운 뒤 스티칭 비아 줄이기. 거리 규칙(R)에 필요한 것은 남기고, 나머지는 빼도 미연결이 늘지 않는 것만 뺀다.
    빼 보기는 채운 면 그대로 연결 계산만 (묶음으로 빼고 깨지면 반씩 나눠 다시), 끝에 한 번 다시 채워 확인. 뺀 수를 돌려준다."""
    gnd = board.FindNet("GND").GetNetCode()
    zones = {z.GetLayer(): z for z in board.Zones() if z.GetNetCode() == gnd}
    if not all(l in zones for l in (pcbnew.F_Cu, pcbnew.B_Cu)):
        return 0
    fills = [zones[l].GetFilledPolysList(l) for l in (pcbnew.F_Cu, pcbnew.B_Cu)]
    mm = lambda p: (pcbnew.ToMM(p.x), pcbnew.ToMM(p.y))
    vias = sorted((t for t in board.GetTracks() if t.Type() == pcbnew.PCB_VIA_T and t.GetNetCode() == gnd), key=item_key)
    cand = [v for v in vias if tuple(round(c, 3) for c in mm(v.GetPosition())) in stitched]
    if not cand:
        return 0
    # 앞·뒤를 잇는 다른 점: 배선 GND 비아, 스루홀 GND 패드
    ids = {v.m_Uuid.AsString() for v in cand}
    ties = [mm(v.GetPosition()) for v in vias if v.m_Uuid.AsString() not in ids]
    ties += [mm(p.GetPosition()) for f in board.GetFootprints() for p in f.Pads()
             if p.GetNetCode() == gnd and p.GetAttribute() == pcbnew.PAD_ATTRIB_PTH]
    # 거리 규칙: 양면 다 면이 있는 2 mm 격자점마다 R 안에 잇는 점. 다른 점으로 안 되는 곳만 스티칭으로 (탐욕 집합 덮기)
    bb = fills[0].BBox()
    pts = np.array([(x, y) for y in np.arange(pcbnew.ToMM(bb.GetTop()), pcbnew.ToMM(bb.GetBottom()), 2.0)
                    for x in np.arange(pcbnew.ToMM(bb.GetLeft()), pcbnew.ToMM(bb.GetRight()), 2.0)
                    if all(f.Contains(pcbnew.VECTOR2I(MM(float(x)), MM(float(y)))) for f in fills)]).reshape(-1, 2)
    near = lambda q: ((pts[:, None, :] - np.array(q).reshape(-1, 2)[None, :, :]) ** 2).sum(-1) <= R * R
    reach = near([mm(v.GetPosition()) for v in cand])
    unc = reach.any(1) & ~(near(ties).any(1) if ties else False)
    keep = set()
    while unc.any():
        k = int(reach[unc].sum(0).argmax())
        keep.add(k)
        unc &= ~reach[:, k]
    # 연결: 나머지를 묶음으로 빼 보고, 미연결이 늘면 되돌려 반씩 나눠 다시
    base = unconnected(board)
    grp = auto_group(board)

    def drop(batch):
        for v in batch:
            board.Remove(v)
        if unconnected(board) <= base:
            return list(batch)
        for v in batch:
            board.Add(v)
            grp.AddItem(v)          # 뺐다 다시 넣으면 그룹에서 빠지므로
        if len(batch) == 1:
            return []
        h = len(batch) // 2
        return drop(batch[:h]) + drop(batch[h:])

    gone = drop([v for k, v in enumerate(cand) if k not in keep])
    if gone:
        pcbnew.ZONE_FILLER(board).Fill(board.Zones())
        if unconnected(board) > base:          # 다시 채우니 깨짐 → 모두 되돌림
            for v in gone:
                board.Add(v)
                grp.AddItem(v)
            pcbnew.ZONE_FILLER(board).Fill(board.Zones())
            log("stitch prune: 다시 채우니 미연결이 늘어 되돌림")
            return 0
    for v in gone:
        v.thisown = False       # 보드에서 뺀 비아: 파이썬 쪽 소멸자 없음 경고 막기 (작은 누수)
    log(f"stitch prune: {len(cand)} → {len(cand) - len(gone)} (거리 {R:.0f} mm 규칙 {len(keep)})")
    return len(gone)


def remove_dangling(board):
    """끝이 떠 있는 자동 배선 트랙 조각(경로 다듬기에서 남은 꼬리)을 지운다 (사용자 트랙은 그대로). 판단은 KiCad 연결 계산 (DRC track_dangling 과 같음).
    지우면 옆 조각이 새로 떠 있을 수 있어 없을 때까지 되풀이. 반환: 지운 수."""
    removed = 0
    while True:
        board.BuildConnectivity()
        c = board.GetConnectivity()
        dead = [t for t in board.GetTracks() if t.Type() == pcbnew.PCB_TRACE_T and is_auto(t)
                and c.TestTrackEndpointDangling(t, False)]
        if not dead:
            return removed
        for t in dead:
            board.Remove(t)
            t.thisown = False       # 보드에서 뺀 트랙: 파이썬이 지우지 않게 (prune_stitches 와 같은 이유)
        removed += len(dead)


def add_items(board, r, tracks, vias, auto=True):
    """트랙·비아를 보드에 넣는다. auto: 그룹 autoroute 에 (False = 사용자 배선으로, 웹 편집기의 반자동 잇기). 반환: 넣은 항목."""
    V = lambda x, y: pcbnew.VECTOR2I(MM(float(x)), MM(float(y)))
    grp = auto_group(board) if auto else None
    out = []
    for name, L, (xa, ya), (xb, yb), w in tracks:
        t = pcbnew.PCB_TRACK(board)
        t.SetStart(V(xa, ya))
        t.SetEnd(V(xb, yb))
        t.SetWidth(MM(w))
        t.SetLayer(pcbnew.F_Cu if L == 0 else pcbnew.B_Cu)
        t.SetNet(board.FindNet(name))
        board.Add(t)
        if grp:
            grp.AddItem(t)
        out.append(t)
    for name, (x, y) in vias:
        v = pcbnew.PCB_VIA(board)
        v.SetPosition(V(x, y))
        v.SetWidth(MM(r.via_d))
        v.SetDrill(MM(r.via_drill))
        v.SetViaType(pcbnew.VIATYPE_THROUGH)
        v.SetNet(board.FindNet(name))
        board.Add(v)
        if grp:
            grp.AddItem(v)
        out.append(v)
    return out


def user_items(pcb_path):
    """PCB 의 사용자 트랙·비아 (그룹 autoroute 밖)와 KiCad 에서 그린 규칙 영역(생성기의 keepout_<n> 말고)
    → 다시 생성해도 옮겨 넣을 수 있는 값 목록."""
    board = pcbnew.LoadBoard(str(pcb_path))
    out = []
    for z in sorted(board.Zones(), key=lambda z: (z.GetZoneName(), z.m_Uuid.AsString())):
        if not z.GetIsRuleArea() or re.fullmatch(r"keepout_\d+", z.GetZoneName()):
            continue
        o = z.Outline()
        out.append(dict(area=True, name=z.GetZoneName(), layers=[L for L in (pcbnew.F_Cu, pcbnew.B_Cu) if z.IsOnLayer(L)],
                        flags=[z.GetDoNotAllowTracks(), z.GetDoNotAllowVias(), z.GetDoNotAllowZoneFills(),
                               z.GetDoNotAllowPads(), z.GetDoNotAllowFootprints()],
                        pts=[(o.COutline(0).CPoint(i).x, o.COutline(0).CPoint(i).y) for i in range(o.COutline(0).PointCount())]))
    for t in sorted(board.GetTracks(), key=item_key):
        if is_auto(t) or not t.GetNetname():
            continue
        if t.Type() == pcbnew.PCB_VIA_T:
            out.append(dict(via=True, net=t.GetNetname(), at=(t.GetPosition().x, t.GetPosition().y),
                            d=t.GetWidth(pcbnew.F_Cu), drill=t.GetDrillValue()))
        else:
            out.append(dict(via=False, net=t.GetNetname(), a=(t.GetStart().x, t.GetStart().y),
                            b=(t.GetEnd().x, t.GetEnd().y), w=t.GetWidth(), layer=t.GetLayer()))
    return out


def via_layers(c, v):
    """비아에 닿은 구리 층 수 (트랙·패드·면). 2 보다 작으면 DRC via_dangling."""
    hit = set()
    for q in c.GetConnectedItems(v):
        if q.Type() == pcbnew.PCB_PAD_T and q.GetAttribute() == pcbnew.PAD_ATTRIB_PTH:
            hit |= {pcbnew.F_Cu, pcbnew.B_Cu}
        elif q.Type() in (pcbnew.PCB_PAD_T, pcbnew.PCB_TRACE_T, pcbnew.PCB_ARC_T, pcbnew.PCB_ZONE_T):
            hit |= {L for L in (pcbnew.F_Cu, pcbnew.B_Cu) if q.IsOnLayer(L)}
    return len(hit)


def put_user_items(pcb_path, items, log=print):
    """user_items 를 새로 만든 PCB 에 다시 넣는다. 넷이 없어진 것, 다른 넷 패드에 닿는 것(배치가 바뀜),
    넣은 뒤 끝이 떠 있는 트랙은 버린다 (떠 있는 것은 없을 때까지 되풀이). 반환: (넣은 수, 버린 수)."""
    if not items:
        return 0, 0
    board = pcbnew.LoadBoard(str(pcb_path))
    pads = [p for f in board.GetFootprints() for p in f.Pads()]
    V = lambda xy: pcbnew.VECTOR2I(int(xy[0]), int(xy[1]))
    added, dropped, areas = [], 0, 0
    for it in items:
        if it.get("area"):               # 규칙 영역은 그대로 (넷·패드와 상관없음)
            z = pcbnew.ZONE(board)
            z.SetIsRuleArea(True)
            z.SetZoneName(it["name"])
            for f, v in zip(("Tracks", "Vias", "ZoneFills", "Pads", "Footprints"), it["flags"]):
                getattr(z, f"SetDoNotAllow{f}")(v)
            ls = pcbnew.LSET()
            for L in it["layers"]:
                ls.AddLayer(L)
            z.SetLayerSet(ls)
            z.Outline().NewOutline()
            for xy in it["pts"]:
                z.Outline().Append(V(xy))
            board.Add(z)
            areas += 1
            continue
        net = board.FindNet(it["net"])
        if net is None:
            dropped += 1
            continue
        if it["via"]:
            t = pcbnew.PCB_VIA(board)
            t.SetPosition(V(it["at"]))
            t.SetWidth(it["d"])
            t.SetDrill(it["drill"])
            t.SetViaType(pcbnew.VIATYPE_THROUGH)
        else:
            t = pcbnew.PCB_TRACK(board)
            t.SetStart(V(it["a"]))
            t.SetEnd(V(it["b"]))
            t.SetWidth(it["w"])
            t.SetLayer(it["layer"])
        t.SetNet(net)
        layers = (pcbnew.F_Cu, pcbnew.B_Cu) if it["via"] else (it["layer"],)
        if any(p.GetNetname() != it["net"] and p.IsOnLayer(L)
               and t.GetEffectiveShape(L).Collide(p.GetEffectiveShape(L), MM(0.2)) for p in pads for L in layers):
            dropped += 1
            continue
        board.Add(t)
        added.append(t)
    while True:
        board.BuildConnectivity()
        c = board.GetConnectivity()
        dead = [t for t in added if (t.Type() == pcbnew.PCB_TRACE_T and c.TestTrackEndpointDangling(t, False))
                or (t.Type() == pcbnew.PCB_VIA_T and via_layers(c, t) < 2)]
        if not dead:
            break
        for t in dead:
            board.Remove(t)
            t.thisown = False
            added.remove(t)
        dropped += len(dead)
    board.Save(str(pcb_path))
    log(f"사용자 트랙·비아 옮겨 넣음 {len(added)}, 버림 {dropped} (넷 없음·다른 넷 패드에 닿음·끝이 뜸)"
        + (f", 규칙 영역 {areas}" if areas else ""))
    return len(added), dropped


def load_hints(pcb_path):
    """<이름>.route.json (splitgen 이 route.prefer 로 씀): {"prefer": {넷 패턴: "F" | "B"}}. 없으면 {}."""
    p = str(pcb_path)
    p = p[:-len(".kicad_pcb")] + ".route.json" if p.endswith(".kicad_pcb") else p + ".route.json"
    try:
        with open(p, encoding="utf-8") as f:
            return json.load(f)
    except FileNotFoundError:
        return {}


def route(pcb_path, gnd_pour=True, net_order=None, log=print, attempts=3, fresh=False):
    """자동 배선. 지난 자동 배선(그룹 autoroute)은 지우고 다시 하며, 그룹 밖 트랙·비아(사용자가 그린 것)는 남기고
    그것으로 이미 이어진 연결은 건너뛴다. fresh 면 기존 트랙·비아·GND 면을 모두 지우고 처음부터."""
    t0 = time.time()
    pcb_path = str(pcb_path)
    pcbnew.KIID.SeedGenerator(zlib.crc32(pcb_path.replace("\\", "/").rsplit("/", 1)[-1].encode()))   # 새 트랙·비아 UUID 고정 → 같은 입력이면 같은 파일
    board = pcbnew.LoadBoard(pcb_path)
    n_old, n_user = clear_auto(board, fresh)
    if n_old or n_user:
        log(f"지난 자동 배선 {n_old} 지움, 사용자 트랙·비아 {n_user} 남김")
    prefer = load_hints(pcb_path).get("prefer", {})
    if prefer:
        log(f"층 선호: {prefer}")
    r = Router(board, gnd_pour, prefer=prefer)
    if r.keep_n:
        log(f"금지 영역 {r.keep_n}개")
    if r.keep_pads_in:
        log(f"경고: 금지 영역 안 패드 {len(r.keep_pads_in)}개 — 배선이 못 나올 수 있음: {', '.join(sorted(r.keep_pads_in)[:10])}")
    order = list(net_order) if net_order else default_order(r)
    best = None
    for k in range(attempts):
        if k:
            r = Router(board, gnd_pour, prefer=prefer)
        routed, failed = r.run(order, log)
        log(f"attempt {k + 1}: routed {len(routed)}, failed {len(failed)} {failed} ({time.time() - t0:.0f} s)")
        if best is None or len(failed) < len(best[1]):
            best = (routed, failed, list(r.tracks), list(r.vias), r)
        if not failed:
            break
        order = failed + [n for n in order if n not in failed]     # 실패한 넷 먼저
    routed, failed, tracks, vias, r = best
    r.tracks, r.vias = tracks, vias
    r.reduce_vias(log)
    has_gnd = gnd_pour and board.FindNet("GND") is not None and "GND" in r.net_ids
    user_gnd = any(z.GetNetname() == "GND" for z in board.Zones())       # 사용자가 그린 GND 면이 있으면 그대로 씀
    if has_gnd:
        r.stitch_vias()

    # ------------------------------------------------------------ 보드에 쓰기
    add_items(board, r, r.tracks, r.vias)
    if has_gnd and not user_gnd:
        for lid in (pcbnew.F_Cu, pcbnew.B_Cu):
            z = pcbnew.ZONE(board)
            z.SetZoneName(AUTO_ZONE)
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
    n_tracks, n_vias = len(r.tracks) - remove_dangling(board), len(r.vias)
    board.Save(pcb_path)
    if has_gnd:
        board = pcbnew.LoadBoard(pcb_path)    # 프로젝트와 함께 다시 열어야 존 채우기가 안정적
        pcbnew.ZONE_FILLER(board).Fill(board.Zones())
        # 채운 뒤 한 면이라도 GND 면에 닿지 않는 스티칭 비아는 빼고 다시 채운다 (배선 비아는 남김)
        zones = {z.GetLayer(): z for z in board.Zones() if z.GetNetname() == "GND"}
        stitched = lambda v: (round(pcbnew.ToMM(v.GetPosition().x), 3), round(pcbnew.ToMM(v.GetPosition().y), 3)) in r.stitches
        dead = [v for v in board.GetTracks() if v.Type() == pcbnew.PCB_VIA_T and v.GetNetname() == "GND" and stitched(v)
                and not all(l in zones and zones[l].GetFilledPolysList(l).Contains(v.GetPosition())
                            for l in (pcbnew.F_Cu, pcbnew.B_Cu))]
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
        n_vias -= prune_stitches(board, r.stitches, log)
        n_tracks -= remove_dangling(board)     # GND 수리 트랙의 꼬리도
        board.Save(pcb_path)
    board.BuildConnectivity()      # 면 채우기까지 끝난 뒤 실제로 남은 미연결 (KiCad 연결 계산)
    left = board.GetConnectivity().GetUnconnectedCount(True)
    return dict(routed=routed, failed=failed, tracks=n_tracks, vias=n_vias, unconnected=left,
                seconds=round(time.time() - t0, 1))


if __name__ == "__main__":
    import argparse
    ap = argparse.ArgumentParser(description="자동 배선 (지난 자동 배선은 지우고, 사용자가 그린 트랙·비아는 남겨 나머지만)")
    ap.add_argument("pcb")
    ap.add_argument("--fresh", action="store_true", help="기존 트랙·비아·GND 면을 모두 지우고 처음부터")
    a = ap.parse_args()
    res = route(a.pcb, fresh=a.fresh, log=lambda *x: print("  배선 진행:", *x, flush=True))
    print(f"배선: 넷 {len(res['routed'])}, 실패 {len(res['failed'])} {res['failed'] or ''}, 트랙 {res['tracks']}, "
          f"비아 {res['vias']}, 남은 연결 {res['unconnected']}, {res['seconds']:.0f} s")
