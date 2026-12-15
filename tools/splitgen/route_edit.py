"""웹 배선 편집기의 서버 쪽: 생성·배선된 .kicad_pcb 를 열어 고치고 (면 다시 채워) 저장한다. 서버 없이도 부를 수 있다.

좌표는 보드 절대 mm (KiCad 좌표). 편집으로 넣는 트랙·비아는 모두 '사용자 배선' (그룹 autoroute 밖) →
다시 자동 배선(router.route)해도, '내 배선 유지' 로 다시 생성해도 남는다.

  state(pcb)                     그리기용: 외곽·패드 모양·트랙·비아·GND 면·남은 연결(래츠네스트)·개수
  connect(pcb, pad_a, pad_b)     반자동 잇기: 두 패드(UUID) 사이 연결 하나만 A* (기존 구리 모두 장애물) → 사용자 트랙
  draw(pcb, pts)                 직접 그리기: [[x, y, 층], ...] (층 0 = F.Cu, 1 = B.Cu, 같은 점에서 층이 바뀌면 비아).
                                 격자 막힘 지도(그 넷·폭, 가장자리 여유)로 간격을 보고, 걸리면 그 점을 돌려주고 거부
  delete(pcb, uuids) / delete_net(pcb, net)
  undo(pcb) / redo(pcb)          편집 전 파일 사본 (보드 옆 .route_edit/, 최대 HIST 개)
  snapshot(pcb) / mark_saved(pcb)  편집 밖(자동 배선 작업)에서 되돌리기 기록에 넣을 때

편집마다 GND 면을 다시 채우고 저장 → 남은 연결·래츠네스트가 늘 실제와 같다.
격자(router.Router)는 패드 칸을 보드 경로·배치 서명별로 남겨 두고 트랙만 다시 찍는다 (처음 약 3 s → 다음부터 1 s 안팎).

명령줄: route_edit.py check <보드.kicad_pcb>   → 다시 생성하지 않고 kicad-cli DRC(+ERC·패리티) + 거버 zip + 렌더
"""
import hashlib
import json
import math
import shutil
import sys
import time
from pathlib import Path

import pcbnew

HERE = Path(__file__).parent
sys.path.insert(0, str(HERE))

import router  # noqa: E402

MM = pcbnew.FromMM
mm = pcbnew.ToMM
HIST = 30                        # 되돌리기 단계 수
MAX_PTS = 400                    # 직접 그리기 점 수 상한
ANGLE_TOL = 0.005                # 0/45/90° 판정 여유 (mm)


class EditError(Exception):
    """사용자에게 그대로 보여 줄 거부 이유. at = 문제 점 (x, y), seg = 그리기 조각 번호."""

    def __init__(self, msg, at=None, seg=None):
        super().__init__(msg)
        self.at, self.seg = at, seg


def _num(v, what):
    if isinstance(v, bool) or not isinstance(v, (int, float)) or not math.isfinite(v):
        raise EditError(f"{what} 가 수가 아님")
    return float(v)


# ---------------------------------------------------------------- 보드 읽기·쓰기
def load(pcb):
    pcb = Path(pcb)
    if not pcb.is_file():
        raise EditError(f"보드 파일 없음: {pcb.name} (먼저 생성하세요)")
    return pcbnew.LoadBoard(str(pcb))


def refill_save(board, pcb):
    """GND 면 다시 채우고 저장. 반환: (채우기 s, 저장 s)."""
    t0 = time.time()
    if board.Zones():
        pcbnew.ZONE_FILLER(board).Fill(board.Zones())
    t1 = time.time()
    board.Save(str(pcb))
    mark_saved(pcb)
    return round(t1 - t0, 3), round(time.time() - t1, 3)


def _remove(board, items):
    for t in items:
        board.Remove(t)
        t.thisown = False         # 보드에서 뺀 항목: 파이썬 소멸자가 지우지 않게 (router 와 같은 이유)


def all_pads(board):
    return [p for f in sorted(board.GetFootprints(), key=router.fp_key) for p in sorted(f.Pads(), key=router.pad_key)]


def find_pad(board, uid):
    if not isinstance(uid, str):
        raise EditError("패드 UUID 가 문자열이 아님")
    for p in all_pads(board):
        if p.m_Uuid.AsString() == uid:
            return p
    raise EditError(f"패드 없음: {uid}")


# ---------------------------------------------------------------- 되돌리기
def _hist(pcb):
    d = Path(pcb).parent / ".route_edit"
    f = d / f"{Path(pcb).stem}.json"
    try:
        h = json.loads(f.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        h = None
    st = Path(pcb).stat() if Path(pcb).exists() else None
    if not h or not st or h.get("stamp") != [st.st_mtime_ns, st.st_size]:
        # 편집기 밖에서 바뀐 보드 (다시 생성·KiCad 저장): 예전 사본은 다른 배치일 수 있어 버린다
        for x in (h or {}).get("undo", []) + (h or {}).get("redo", []):
            (d / x).unlink(missing_ok=True)
        h = dict(undo=[], redo=[], seq=(h or {}).get("seq", 0), stamp=None)
    return d, f, h


def _put_hist(f, h):
    f.parent.mkdir(exist_ok=True)
    f.write_text(json.dumps(h), encoding="utf-8")


def mark_saved(pcb):
    """편집기가 (또는 편집기에서 띄운 작업이) 보드를 저장했다고 기록 → 다음 편집에서 되돌리기 기록을 이어 간다."""
    f = Path(pcb).parent / ".route_edit" / f"{Path(pcb).stem}.json"
    try:
        old = json.loads(f.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        old = {}
    st = Path(pcb).stat()
    h = dict(undo=old.get("undo", []), redo=old.get("redo", []), seq=old.get("seq", 0), stamp=[st.st_mtime_ns, st.st_size])
    _put_hist(f, h)


def snapshot(pcb):
    """편집 직전 보드 사본을 되돌리기 칸에 넣고 다시하기 칸은 비운다."""
    d, f, h = _hist(pcb)
    d.mkdir(exist_ok=True)
    h["seq"] += 1
    name = f"{Path(pcb).stem}_{h['seq']:05d}.kicad_pcb"
    shutil.copy2(pcb, d / name)
    h["undo"].append(name)
    for x in h["redo"]:
        (d / x).unlink(missing_ok=True)
    h["redo"] = []
    while len(h["undo"]) > HIST:
        (d / h["undo"].pop(0)).unlink(missing_ok=True)
    st = Path(pcb).stat()
    h["stamp"] = [st.st_mtime_ns, st.st_size]
    _put_hist(f, h)


def history(pcb):
    _, _, h = _hist(pcb)
    return len(h["undo"]), len(h["redo"])


def _swap(pcb, frm, to):
    d, f, h = _hist(pcb)
    if not h[frm]:
        raise EditError("되돌릴 것 없음" if frm == "undo" else "다시 할 것 없음")
    h["seq"] += 1
    name = f"{Path(pcb).stem}_{h['seq']:05d}.kicad_pcb"
    shutil.copy2(pcb, d / name)
    h[to].append(name)
    src = d / h[frm].pop()
    shutil.copy2(src, pcb)
    src.unlink(missing_ok=True)
    st = Path(pcb).stat()
    h["stamp"] = [st.st_mtime_ns, st.st_size]
    _put_hist(f, h)


def undo(pcb):
    _swap(pcb, "undo", "redo")
    return dict(msg="되돌림")


def redo(pcb):
    _swap(pcb, "redo", "undo")
    return dict(msg="다시 함")


# ---------------------------------------------------------------- 격자 캐시
_grid = {}


def signature(board):
    """패드 칸이 같은지: 패드(자리·모양·넷·층)·외곽·설계 규칙."""
    h = hashlib.sha1()
    for p in all_pads(board):
        q, s = p.GetPosition(), p.GetSize(pcbnew.F_Cu)
        h.update(f"{p.GetParentFootprint().GetReference()}|{p.GetNumber()}|{q.x},{q.y}|{s.x},{s.y}|"
                 f"{p.GetOrientation().AsDegrees():.3f}|{p.GetShape(pcbnew.F_Cu)}|{p.GetNetname()}|"
                 f"{p.GetAttribute()}|{p.IsOnLayer(pcbnew.F_Cu)}{p.IsOnLayer(pcbnew.B_Cu)}\n".encode())
    ol = pcbnew.SHAPE_POLY_SET()
    board.GetBoardPolygonOutlines(ol, False)
    bb = ol.BBox()
    h.update(f"{bb.GetX()},{bb.GetY()},{bb.GetWidth()},{bb.GetHeight()},{ol.FullPointCount()}".encode())
    ds = board.GetDesignSettings()
    nc = ds.m_NetSettings.GetDefaultNetclass()
    h.update(f"{nc.GetClearance()},{nc.GetTrackWidth()},{nc.GetViaDiameter()},{ds.m_CopperEdgeClearance}".encode())
    for z in keepout_zones(board):           # 금지 영역도 격자에 찍히므로 서명에
        o = z.Outline()
        h.update(f"|K{z.GetLayerSet().FmtHex()}{z.GetDoNotAllowTracks()}{z.GetDoNotAllowVias()}{o.FullPointCount()}"
                 f"{[(o.CVertex(i).x, o.CVertex(i).y) for i in range(o.FullPointCount())]}".encode())
    return h.hexdigest()


def keepout_zones(board):
    """트랙·비아 금지 규칙 영역 (route.keepout 또는 KiCad 에서 그린 것)."""
    return sorted((z for z in board.Zones() if z.GetIsRuleArea() and (z.GetDoNotAllowTracks() or z.GetDoNotAllowVias())),
                  key=lambda z: z.GetZoneName())


def mark_capsule(r, L, xa, ya, xb, yb, rad, val):
    """트랙 모양(둥근 끝 막대)을 한 번에 찍는다 (router.mark_segment 의 원 여러 개보다 훨씬 빠름, 칸은 거의 같다)."""
    si, sj = r.cells_box(min(xa, xb) - rad, min(ya, yb) - rad, max(xa, xb) + rad, max(ya, yb) + rad)
    X, Y = r.CX[si, sj], r.CY[si, sj]
    dx, dy = xb - xa, yb - ya
    ll = dx * dx + dy * dy
    t = ((X - xa) * dx + (Y - ya) * dy) / ll if ll > 0 else 0 * X
    t = t.clip(0, 1)
    m = (X - xa - t * dx) ** 2 + (Y - ya - t * dy) ** 2 <= rad * rad
    r.cop[L, si, sj][m] = val


def rebind(r, board):
    """같은 배치(서명이 같은) 보드로 격자를 다시: 남겨 둔 패드 칸 + 지금 트랙·비아만 새로 찍는다.
    (편집기는 연결 묶음을 KiCad 연결 계산으로 직접 구하므로 router.user_groups 는 건너뛴다)"""
    cop, ids, cells = r.pad_state
    r.board = board
    r.ns = board.GetDesignSettings().m_NetSettings
    r.cop = cop.copy()
    r.net_ids = dict(ids)
    r.pad_cells = {k: [list(g) for g in v] for k, v in cells.items()}
    r.tracks, r.vias, r.stitches = [], [], set()
    for t in board.GetTracks():
        n = r.nid(t.GetNetname()) if t.GetNetname() else router.BLOCK
        if t.Type() == pcbnew.PCB_VIA_T:
            x, y = mm(t.GetPosition().x), mm(t.GetPosition().y)
            r.mark_disk((0, 1), x, y, mm(t.GetWidth(pcbnew.F_Cu)) / 2 + router.G * 0.5, n)
        elif t.Type() == pcbnew.PCB_TRACE_T:
            L = 0 if t.GetLayer() == pcbnew.F_Cu else 1
            mark_capsule(r, L, mm(t.GetStart().x), mm(t.GetStart().y), mm(t.GetEnd().x), mm(t.GetEnd().y),
                         mm(t.GetWidth()) / 2 + router.G * 0.5, n)
    r.base = r.cop.copy()


def grid(board, pcb):
    """board 의 격자 (패드 칸 캐시). 반환: (router, 걸린 s, 캐시 썼는지)."""
    t0 = time.time()
    key = str(Path(pcb).resolve())
    sig = signature(board)
    hit = _grid.get(key)
    if hit and hit[0] == sig:
        rebind(hit[1], board)
        return hit[1], round(time.time() - t0, 3), True
    r = router.Router(board, True, keep_pads=True)
    if len(_grid) > 8:
        _grid.clear()
    _grid[key] = (sig, r)
    return r, round(time.time() - t0, 3), False


def seg_cells(r, L, xa, ya, xb, yb):
    """트랙 중심선 위 칸 (격자에 쓰지 않음)."""
    n = int(math.hypot(xb - xa, yb - ya) / (router.G * 0.5)) + 1
    return {(L,) + r.cell(xa + (xb - xa) * k / n, ya + (yb - ya) * k / n) for k in range(n + 1)}


def item_cells(r, it):
    """연결 묶음 항목 하나 → 출발·목표 칸."""
    if it.Type() == pcbnew.PCB_PAD_T:
        if it.GetAttribute() == pcbnew.PAD_ATTRIB_NPTH:
            return set()
        return set(r.pad_cells_for(it))
    if it.Type() == pcbnew.PCB_VIA_T:
        iy, ix = r.cell(mm(it.GetPosition().x), mm(it.GetPosition().y))
        return {(0, iy, ix), (1, iy, ix)}
    if it.Type() in (pcbnew.PCB_TRACE_T, pcbnew.PCB_ARC_T):
        L = 0 if it.GetLayer() == pcbnew.F_Cu else 1
        return seg_cells(r, L, mm(it.GetStart().x), mm(it.GetStart().y), mm(it.GetEnd().x), mm(it.GetEnd().y))
    return set()


def cluster(c, item):
    """KiCad 연결 계산으로 item 에 이어진 패드·트랙·비아 (자신 포함, 면은 빼고)."""
    got = [item] + [q for q in c.GetConnectedItems(item)
                    if q.Type() in (pcbnew.PCB_PAD_T, pcbnew.PCB_VIA_T, pcbnew.PCB_TRACE_T, pcbnew.PCB_ARC_T)]
    seen, out = set(), []
    for q in got:
        k = q.m_Uuid.AsString()
        if k not in seen:
            seen.add(k)
            out.append(q)
    return out


def prune_added(board, added):
    """새로 넣은 것 중 끝이 뜬 트랙·한 층에만 닿은 비아를 없을 때까지 뺀다 (경로 다듬기 꼬리). 반환: 남은 항목."""
    added = list(added)
    while True:
        board.BuildConnectivity()
        c = board.GetConnectivity()
        dead = [t for t in added if (t.Type() == pcbnew.PCB_TRACE_T and c.TestTrackEndpointDangling(t, False))
                or (t.Type() == pcbnew.PCB_VIA_T and router.via_layers(c, t) < 2)]
        if not dead:
            return added
        ids = {t.m_Uuid.AsString() for t in dead}
        _remove(board, dead)
        added = [t for t in added if t.m_Uuid.AsString() not in ids]


def unconnected(board):
    board.BuildConnectivity()
    return board.GetConnectivity().GetUnconnectedCount(True)


# ---------------------------------------------------------------- 그리기용 상태
def _poly(chain, ndig=3):
    return [[round(mm(chain.CPoint(i).x), ndig), round(mm(chain.CPoint(i).y), ndig)] for i in range(chain.PointCount())]


def _polyset(ps):
    out = []
    for i in range(ps.OutlineCount()):
        out.append([_poly(ps.Outline(i))] + [_poly(ps.Hole(i, j)) for j in range(ps.HoleCount(i))])
    return out


_pad_geo = {}


def pad_geometry(board, sig):
    """패드 모양(다각형)·구멍. 배치가 같으면 캐시 (UUID 도 같은 파일에서 생성 → 서명에 포함되지 않지만 다시 생성하면 서명이 바뀜)."""
    if sig in _pad_geo:
        return _pad_geo[sig]
    out = []
    for p in all_pads(board):
        lay = ("F" if p.IsOnLayer(pcbnew.F_Cu) else "") + ("B" if p.IsOnLayer(pcbnew.B_Cu) else "")
        npth = p.GetAttribute() == pcbnew.PAD_ATTRIB_NPTH
        poly = pcbnew.SHAPE_POLY_SET()
        if npth or not lay:
            p.TransformHoleToPolygon(poly, 0, MM(0.02), pcbnew.ERROR_INSIDE)
        else:
            p.TransformShapeToPolygon(poly, pcbnew.F_Cu if "F" in lay else pcbnew.B_Cu, 0, MM(0.02), pcbnew.ERROR_INSIDE)
        q = p.GetPosition()
        out.append(dict(id=p.m_Uuid.AsString(), ref=p.GetParentFootprint().GetReference(), num=p.GetNumber(),
                         net=p.GetNetname(), layer="" if npth else lay, npth=npth,
                         x=round(mm(q.x), 3), y=round(mm(q.y), 3),
                         hole=round(mm(p.GetDrillSizeX()), 3) if p.GetDrillSizeX() > 0 else 0,
                         poly=[_poly(poly.Outline(i)) for i in range(poly.OutlineCount())]))
    if len(_pad_geo) > 8:
        _pad_geo.clear()
    _pad_geo[sig] = out
    return out


def ratsnest(board):
    """남은 연결 = 넷마다 KiCad 연결 묶음(패드 기준, 면 채우기 반영) 사이 최소 신장 트리. 반환: [dict(net, a, b, pa, pb)]."""
    board.BuildConnectivity()
    c = board.GetConnectivity()
    by_net = {}
    for p in all_pads(board):
        if p.GetNetname() and p.GetAttribute() != pcbnew.PAD_ATTRIB_NPTH:
            by_net.setdefault(p.GetNetname(), []).append(p)
    out = []
    for net, pads in by_net.items():
        if len(pads) < 2:
            continue
        idx = {p.m_Uuid.AsString(): i for i, p in enumerate(pads)}
        parent = list(range(len(pads)))

        def find(a):
            while parent[a] != a:
                parent[a] = parent[parent[a]]
                a = parent[a]
            return a

        for i, p in enumerate(pads):
            for q in c.GetConnectedItems(p):
                j = idx.get(q.m_Uuid.AsString()) if q.Type() == pcbnew.PCB_PAD_T else None
                if j is not None:
                    parent[find(j)] = find(i)
        groups = {}
        for i in range(len(pads)):
            groups.setdefault(find(i), []).append(i)
        gl = list(groups.values())
        if len(gl) < 2:
            continue
        xy = [(mm(p.GetPosition().x), mm(p.GetPosition().y)) for p in pads]

        def near(ga, gb):
            return min(((math.dist(xy[a], xy[b]), a, b) for a in ga for b in gb), key=lambda t: t[0])

        tree, rest = [gl[0]], gl[1:]          # Prim: 묶음 사이 가장 가까운 패드 쌍
        while rest:
            d, a, b, k = min((near(t, g) + (k,) for t in tree for k, g in enumerate(rest)), key=lambda t: t[0])
            tree.append(rest.pop(k))
            out.append(dict(net=net, a=[round(v, 3) for v in xy[a]], b=[round(v, 3) for v in xy[b]],
                            pa=pads[a].m_Uuid.AsString(), pb=pads[b].m_Uuid.AsString()))
    return out


def state(pcb, timing=None):
    t0 = time.time()
    board = load(pcb)
    sig = signature(board)
    ol = pcbnew.SHAPE_POLY_SET()
    board.GetBoardPolygonOutlines(ol, False)
    tracks, vias = [], []
    for t in sorted(board.GetTracks(), key=router.item_key):
        auto = router.is_auto(t)
        if t.Type() == pcbnew.PCB_VIA_T:
            q = t.GetPosition()
            vias.append([t.m_Uuid.AsString(), t.GetNetname(), round(mm(q.x), 4), round(mm(q.y), 4),
                         round(mm(t.GetWidth(pcbnew.F_Cu)), 3), int(auto)])
        elif t.Type() == pcbnew.PCB_TRACE_T:
            a, b = t.GetStart(), t.GetEnd()
            tracks.append([t.m_Uuid.AsString(), t.GetNetname(), 0 if t.GetLayer() == pcbnew.F_Cu else 1,
                           round(mm(a.x), 4), round(mm(a.y), 4), round(mm(b.x), 4), round(mm(b.y), 4),
                           round(mm(t.GetWidth()), 3), int(auto)])
    zones = []
    for z in board.Zones():
        if z.GetNetname() and z.IsFilled():
            for L, lid in ((0, pcbnew.F_Cu), (1, pcbnew.B_Cu)):
                if z.IsOnLayer(lid):
                    zones.append(dict(net=z.GetNetname(), layer=L, polys=_polyset(z.GetFilledPolysList(lid))))
    keepouts = [dict(name=z.GetZoneName(), layers=[L for L, lid in ((0, pcbnew.F_Cu), (1, pcbnew.B_Cu)) if z.IsOnLayer(lid)],
                     tracks=z.GetDoNotAllowTracks(), vias=z.GetDoNotAllowVias(), polys=_polyset(z.Outline()))
                for z in keepout_zones(board)]
    ds = board.GetDesignSettings()
    ns = ds.m_NetSettings
    nets, widths = sorted({p.GetNetname() for p in all_pads(board) if p.GetNetname()}), {}
    tw = router.Router.__new__(router.Router)        # 폭 계산만 (격자 없이): Router.width 와 같은 규칙
    nc = ns.GetDefaultNetclass()
    tw.tw = max(mm(nc.GetTrackWidth()) if nc.GetTrackWidth() > 0 else 0.25, mm(ds.m_TrackMinWidth) if ds.m_TrackMinWidth > 0 else 0.2)
    tw.ns, tw.net_w = ns, {}
    for n in nets:
        widths[n] = tw.width(n)
    rn = ratsnest(board)
    left = board.GetConnectivity().GetUnconnectedCount(True)
    fps = [[f.GetReference(), round(mm(f.GetPosition().x), 3), round(mm(f.GetPosition().y), 3), int(f.IsFlipped())]
           for f in sorted(board.GetFootprints(), key=router.fp_key)]
    undo_n, redo_n = history(pcb)
    via_d = mm(nc.GetViaDiameter()) if nc.GetViaDiameter() > 0 else 0.6
    out = dict(name=Path(pcb).stem, outline=_polyset(ol), pads=pad_geometry(board, sig), tracks=tracks, vias=vias,
               zones=zones, keepouts=keepouts, ratsnest=rn, unconnected=left, fps=fps, widths=widths, via_d=round(via_d, 3),
               undo=undo_n, redo=redo_n,
               counts=dict(tracks=len(tracks), vias=len(vias), user_tracks=sum(1 for t in tracks if not t[-1]),
                           user_vias=sum(1 for v in vias if not v[-1]), unconnected=left, ratsnest=len(rn)))
    out["timing"] = dict(timing or {}, state=round(time.time() - t0, 3))
    return out


# ---------------------------------------------------------------- 편집
def connect(pcb, pad_a, pad_b):
    """반자동 잇기: 패드 a 의 연결 묶음(패드 + 이어진 트랙·비아)에서 패드 b 의 묶음까지 A* 하나. 결과는 사용자 트랙·비아."""
    tm = {}
    t0 = time.time()
    board = load(pcb)
    a, b = find_pad(board, pad_a), find_pad(board, pad_b)
    net = a.GetNetname()
    if not net or net != b.GetNetname():
        raise EditError(f"같은 넷 패드가 아님: {a.GetParentFootprint().GetReference()}.{a.GetNumber()} ({net or '넷 없음'}) ↔ "
                        f"{b.GetParentFootprint().GetReference()}.{b.GetNumber()} ({b.GetNetname() or '넷 없음'})")
    board.BuildConnectivity()
    c = board.GetConnectivity()
    ca = cluster(c, a)
    if any(q.m_Uuid.AsString() == pad_b for q in ca):
        raise EditError(f"이미 이어져 있음 ({net})")
    before = c.GetUnconnectedCount(True)
    tm["load"] = round(time.time() - t0, 3)
    r, tm["grid"], tm["grid_cached"] = grid(board, pcb)
    tree = set().union(*(item_cells(r, q) for q in ca))
    goal = set().union(*(item_cells(r, q) for q in cluster(c, b)))
    t1 = time.time()
    r.prefer = router.load_hints(pcb).get("prefer", {})       # 넷별 층 선호 (<이름>.route.json)
    ok = r.connect(net, tree, [goal], bias=r.bias_for(net))
    tm["astar"] = round(time.time() - t1, 3)
    if not ok or not r.tracks and not r.vias:
        raise EditError(f"{net}: 길을 못 찾음 ({a.GetParentFootprint().GetReference()}.{a.GetNumber()} → "
                        f"{b.GetParentFootprint().GetReference()}.{b.GetNumber()}) — 막는 트랙을 지우거나 직접 그려 보세요")
    snapshot(pcb)
    added = prune_added(board, router.add_items(board, r, r.tracks, r.vias, auto=False))
    tm["fill"], tm["save"] = refill_save(board, pcb)
    left = unconnected(board)
    nt = sum(1 for t in added if t.Type() == pcbnew.PCB_TRACE_T)
    return dict(msg=f"{net} 이음: 트랙 {nt}, 비아 {len(added) - nt} · 남은 연결 {before} → {left}",
                net=net, tracks=nt, vias=len(added) - nt, timing=tm)


def _copper_at(board, x, y, L, net=None):
    """(x, y) 층 L 에 있는 구리 (패드·트랙·비아) 넷 이름 목록 (net 이 있으면 그 넷만)."""
    lid = pcbnew.F_Cu if L == 0 else pcbnew.B_Cu
    pt = pcbnew.VECTOR2I(MM(x), MM(y))
    hits = []
    for p in all_pads(board):
        if p.GetNetname() and p.IsOnLayer(lid) and p.GetEffectiveShape(lid).Collide(pt, 0):
            hits.append(p.GetNetname())
    for t in board.GetTracks():
        if not t.GetNetname():
            continue
        if t.Type() == pcbnew.PCB_VIA_T or t.GetLayer() == lid:
            if t.GetEffectiveShape(lid).Collide(pt, 0):
                hits.append(t.GetNetname())
    return [h for h in hits if net is None or h == net]


def check_path(r, n, w, pts):
    """그릴 경로를 격자 막힘 지도로 검사. 걸리면 EditError (점·조각 번호)."""
    win = (0, r.H, 0, r.W)
    bt, bv = r.blocked_maps(n, win, w=w)
    for i, ((xa, ya, La), (xb, yb, Lb)) in enumerate(zip(pts, pts[1:])):
        if La != Lb:
            iy, ix = r.cell(xa, ya)
            if not (0 <= iy < r.H and 0 <= ix < r.W) or bv[iy, ix]:
                raise EditError("비아 금지 영역" if 0 <= iy < r.H and 0 <= ix < r.W and r.KEEP_V[iy, ix] else "비아 자리가 다른 넷·가장자리·구멍에 너무 가까움",
                                at=(xa, ya), seg=i)
            continue
        m = int(math.hypot(xb - xa, yb - ya) / (router.G * 0.4)) + 1
        for k in range(m + 1):
            x, y = xa + (xb - xa) * k / m, ya + (yb - ya) * k / m
            iy, ix = r.cell(x, y)
            if not (0 <= iy < r.H and 0 <= ix < r.W):
                raise EditError("기판 밖", at=(x, y), seg=i)
            if bt[La, iy, ix] and r.cop[La, iy, ix] != n:       # 자기 넷 구리 위는 지나도 된다 (라우터 시선 검사와 같은 규칙)
                why = ("금지 영역" if r.KEEP_T[La, iy, ix] else "가장자리·구멍") if r.cop[La, iy, ix] == router.BLOCK or r.edge_for(w)[iy, ix]                     else "다른 넷"
                raise EditError(f"간격 부족: {why}에 너무 가까움 ({'F' if La == 0 else 'B'}.Cu, 폭 {w} mm)", at=(round(x, 3), round(y, 3)), seg=i)


def draw(pcb, pts):
    """직접 그리기. pts = [[x, y, 층], ...]: 같은 층 연속 점 = 트랙 조각 (0/45/90°), 같은 자리에서 층이 바뀌면 비아.
    시작·끝은 같은 넷 구리(패드·트랙·비아) 위여야 한다. 폭 = 넷 폭(넷클래스)."""
    tm = {}
    t0 = time.time()
    if not isinstance(pts, list) or not 2 <= len(pts) <= MAX_PTS:
        raise EditError(f"점은 2 ~ {MAX_PTS} 개")
    P = []
    for i, q in enumerate(pts):
        if not isinstance(q, list) or len(q) != 3 or q[2] not in (0, 1) or isinstance(q[2], bool):
            raise EditError(f"점 {i}: [x, y, 층(0|1)] 이 아님")
        P.append((_num(q[0], f"점 {i} x"), _num(q[1], f"점 {i} y"), int(q[2])))
    board = load(pcb)
    ol = pcbnew.SHAPE_POLY_SET()
    board.GetBoardPolygonOutlines(ol, False)
    bb = ol.BBox()
    for i, (x, y, L) in enumerate(P):
        if not (mm(bb.GetLeft()) <= x <= mm(bb.GetRight()) and mm(bb.GetTop()) <= y <= mm(bb.GetBottom())):
            raise EditError("기판 밖 점", at=(x, y), seg=max(0, i - 1))
    for i, ((xa, ya, La), (xb, yb, Lb)) in enumerate(zip(P, P[1:])):
        dx, dy = abs(xb - xa), abs(yb - ya)
        if La != Lb:
            if dx > 1e-4 or dy > 1e-4:
                raise EditError("층을 바꾸는 점(비아)은 같은 자리여야 함", at=(xa, ya), seg=i)
        elif dx < 1e-4 and dy < 1e-4:
            raise EditError("길이 0 인 조각", at=(xa, ya), seg=i)
        elif not (dx < ANGLE_TOL or dy < ANGLE_TOL or abs(dx - dy) < ANGLE_TOL):
            raise EditError("조각은 0/45/90° 만", at=(xb, yb), seg=i)
    start = _copper_at(board, P[0][0], P[0][1], P[0][2])
    if not start:
        raise EditError("시작점이 패드·트랙 위가 아님", at=P[0][:2], seg=0)
    net = start[0]
    if len(set(start)) > 1:
        raise EditError(f"시작점에 넷이 여럿 겹침 ({', '.join(sorted(set(start)))})", at=P[0][:2], seg=0)
    if not _copper_at(board, P[-1][0], P[-1][1], P[-1][2], net):
        raise EditError(f"끝점이 같은 넷({net}) 패드·트랙 위가 아님", at=P[-1][:2], seg=len(P) - 2)
    tm["load"] = round(time.time() - t0, 3)
    r, tm["grid"], tm["grid_cached"] = grid(board, pcb)
    n = r.nid(net)
    w = r.width(net)
    t1 = time.time()
    check_path(r, n, w, P)
    tm["check"] = round(time.time() - t1, 3)
    tracks, vias = [], []
    for (xa, ya, La), (xb, yb, Lb) in zip(P, P[1:]):
        if La != Lb:
            vias.append((net, (xa, ya)))
        else:
            tracks.append((net, La, (xa, ya), (xb, yb), w))
    snapshot(pcb)
    router.add_items(board, r, tracks, vias, auto=False)
    tm["fill"], tm["save"] = refill_save(board, pcb)
    left = unconnected(board)
    return dict(msg=f"{net}: 트랙 {len(tracks)}, 비아 {len(vias)} 그림 (폭 {w} mm) · 남은 연결 {left}", net=net, timing=tm)


def delete(pcb, uuids):
    if not isinstance(uuids, list) or not uuids or not all(isinstance(u, str) for u in uuids) or len(uuids) > 5000:
        raise EditError("지울 항목(UUID 목록)이 없음")
    t0 = time.time()
    board = load(pcb)
    want = set(uuids)
    items = [t for t in board.GetTracks() if t.m_Uuid.AsString() in want]
    if len(items) != len(want):
        raise EditError(f"없는 항목 {len(want) - len(items)}개 (보드가 바뀌었으면 새로고침)")
    snapshot(pcb)
    nets = sorted({t.GetNetname() for t in items})
    _remove(board, items)
    fill, save = refill_save(board, pcb)
    return dict(msg=f"{len(items)}개 지움 ({', '.join(nets)}) · 남은 연결 {unconnected(board)}",
                timing=dict(load=round(time.time() - t0 - fill - save, 3), fill=fill, save=save))


def delete_net(pcb, net):
    if not isinstance(net, str) or not net:
        raise EditError("넷 이름이 없음")
    t0 = time.time()
    board = load(pcb)
    if board.FindNet(net) is None:
        raise EditError(f"넷 없음: {net}")
    items = [t for t in board.GetTracks() if t.GetNetname() == net]
    if not items:
        raise EditError(f"{net}: 지울 트랙·비아 없음")
    snapshot(pcb)
    _remove(board, items)
    fill, save = refill_save(board, pcb)
    return dict(msg=f"{net}: 트랙·비아 {len(items)}개 지움 · 남은 연결 {unconnected(board)}",
                timing=dict(load=round(time.time() - t0 - fill - save, 3), fill=fill, save=save))


OPS = dict(connect=lambda pcb, b: connect(pcb, b["a"], b["b"]),
           draw=lambda pcb, b: draw(pcb, b["pts"]),
           delete=lambda pcb, b: delete(pcb, b["uuids"]),
           delete_net=lambda pcb, b: delete_net(pcb, b["net"]),
           undo=lambda pcb, b: undo(pcb),
           redo=lambda pcb, b: redo(pcb))


def apply(pcb, op, body):
    """편집 하나 + 새 상태. 반환: dict(ok, msg | error, at, seg, state)."""
    if op not in OPS:
        raise EditError(f"모르는 편집: {op}")
    t0 = time.time()
    try:
        res = OPS[op](pcb, body)
    except EditError as e:
        return dict(ok=False, error=str(e), at=list(e.at) if e.at else None, seg=e.seg)
    res["timing"] = dict(res.get("timing", {}), total=round(time.time() - t0, 3))
    return dict(ok=True, **res)


# ---------------------------------------------------------------- DRC·거버 다시 (명령줄)
def check(pcb):
    """다시 생성하지 않고: kicad-cli ERC·DRC(패리티) + 거버 zip + 렌더. 반환: 통과 여부."""
    import checks
    import splitgen
    pcb = Path(pcb).resolve()
    out, name = pcb.parent, pcb.stem
    errs, summary = checks.kicad_cli(out, name, routed=True)
    print(summary, flush=True)
    for e in errs[:30]:
        print("  " + e, flush=True)
    splitgen.export(out, name, True, True)
    print("PASS" if not errs else "FAIL", flush=True)
    return not errs


if __name__ == "__main__":
    if len(sys.argv) == 3 and sys.argv[1] == "check":
        sys.exit(0 if check(sys.argv[2]) else 1)
    print(__doc__)
    sys.exit(2)
