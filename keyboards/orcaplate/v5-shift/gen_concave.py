"""Orca Echo 풍 46키 유니바디 스플릿 · 오목(key well) 케이스 → Sculta-Pipe 스크립트 생성기.

- 알파 영역: Dactyl 방식 곡면 배치. 행마다 ALPHA, 열마다 BETA씩 기울여 손가락 끝을 감싸는 오목면,
  스태거는 같은 행 원통 위 각도 오프셋으로 준다. 반쪽 전체를 TENT만큼 텐팅(검지 쪽이 높음).
- 시프트: 새끼 열 아래 빈 자리. 알파 4번째 줄로 두면 엄지 오목면이 자리를 깎아 먹으므로, 엄지 부채꼴을
  바깥으로 한 칸 늘린 자리(엄지 영역)에 두고 SHIFT_DROP만큼 낮춰 넓은 자리(SHIFT_SEAT)에 넣는다.
- 엄지 4키: 알파 아래쪽 별도 오목면(부채꼴 방향 GAMMA, 사용자 쪽 THUMB_TILT). 중앙 키 없음.
- 윗면: 영역(왼/오 알파, 왼/오 엄지)마다 "각 키 평면 위쪽 반공간의 교집합"(볼록)을 공기로 깎는다.
  표면 = min(영역) max(키 평면). 영역 경계는 골(valley)이 된다. 각 키는 자기 평면에 평평한
  자리(SEAT)를 따로 파서 스위치 플랜지가 평평하게 앉도록 한다.
- 벽은 수직, 바닥은 수평, 하판은 평판. 피코는 가운데 위쪽, 지붕 밑에 수평.
- 스위치/키캡 실물 모델(models/)로 높이·외곽을 계산하고, 충돌 검사는 check_collision.py.

사용: uv run --with shapely --with numpy --with trimesh --with scipy python gen_concave.py
출력: case.sculta, poses.json (같은 폴더)
"""
import json
import math
from pathlib import Path

import numpy as np
import trimesh
from shapely import affinity
from shapely.geometry import MultiPoint, Point, Polygon, box
from shapely.ops import unary_union

HERE = Path(__file__).parent
MODELS = HERE.parent / "v4-concave" / "models"   # 스위치·키캡 모델은 v4와 공유

# ---- 레이아웃 (mm, 도) ----
U = 19.05
ALPHA = 12.0              # 행 곡률 (행당 기울기)
BETA = 4.0                # 열 곡률 (열당 기울기)
CAP_TOP = 12.7            # 상판 윗면 → 키캡 윗면 (곡률 반지름 계산용)
CAP_PITCH = 19.3          # 키캡 윗면 높이에서의 피치
CENTERROW, CENTERCOL = 1, 3
SHIFT = (-3.84, 4.2, 8)   # 시프트: 엄지 부채꼴 기준 (dx U, dy mm, 회전 도). None이면 없음
SHIFT_PHI = 20.0          # 시프트의 부채꼴 방향 기울기
SHIFT_DROP = 3.5          # 시프트를 엄지 오목면보다 낮추는 양 (알파 면 밑으로 들어가지 않게)
SHIFT_SEAT = 19.4         # 시프트 자리 (주변보다 낮으므로 키캡이 들어갈 크기)
STAGGER = [0.0, 0.0, 5.0, 9.0, 5.0, 2.5]   # 바깥 새끼(0) → 안쪽 검지(5), 키캡 윗면 기준 호 길이
TENT = 6.0
THUMB_TILT = 18.0         # 엄지 키가 사용자 쪽을 보는 각 (뒤쪽이 높음)
GAMMA = 8.0               # 엄지 부채꼴 방향 곡률
THUMB_DROP = 6.5          # 알파 맨 아랫줄 대비 엄지 높이 낮춤
THUMB_SPREAD = 1.04       # 엄지 간격 배율 (기울어진 키캡 여유)
SPLAY_MIN, SPLAY_MAX = 18, 22   # 레퍼런스 보드 수준 스플레이 유지 (11°가 출력판 여유는 0.3 mm 더 큼)

# ---- 출력판 ----
BED = (240.0, 190.0)
BED_MARGIN = 2.0

# ---- 스위치 / 상판 ----
HOLE, POCKET, SEAT = 14.0, 15.0, 16.6      # 컷아웃 / 클립 포켓 / 플랜지 자리
PLATE_T, LIP_T = 3.0, 1.5
WIRE_GAP = 1.7            # 스위치 핀 끝 → 하판
FLANGE_SAG = -0.3         # 플랜지 밑 표면이 자기 평면보다 이만큼까지 낮아도 허용

# ---- 케이스 ----
MARGIN, CORNER_R, WALL, BOT_T = 2.5, 5.0, 2.0, 2.0
BOSS_R, BOSS_PILOT_R, BOSS_PILOT_L = 2.6, 0.8, 6.0
SCREW_R, CSK_R, SCREW_N = 1.1, 2.1, 10
FOOT_D, FOOT_H = 12.7, 3.0     # 투명 반구형 고무발 Ø12.7 × 3 mm (3M 범폰 SJ5312급, 키보드에 흔한 크기)
FOOT_RECESS_R, FOOT_RECESS_D = FOOT_D / 2 + 0.3, 1.0   # 하판 밑면 안착 홈

# ---- Raspberry Pi Pico ----
PICO_W, PICO_L, PICO_T = 21.0, 51.0, 1.0
PICO_HOLE_DX, PICO_HOLE_DY = 11.4, 47.0
STANDOFF_H = 3.5          # PCB 윗면 위 부품 여유
POST_R, PEG_SHOULDER_R, PEG_R, PEG_L = 2.4, 1.5, 0.9, 2.0
USB_W, USB_H = 12.5, 7.0

R_ROW = CAP_PITCH / 2 / math.sin(math.radians(ALPHA / 2)) + CAP_TOP
R_COL = CAP_PITCH / 2 / math.sin(math.radians(BETA / 2)) + CAP_TOP
R_THUMB = CAP_PITCH / 2 / math.sin(math.radians(GAMMA / 2)) + CAP_TOP


# ---- 스위치/키캡 모델 (상판 윗면 = z0, 키 중심 = 원점) ----
def load_models():
    sw = trimesh.load(MODELS / "mx_switch_raw.stl")
    v = sw.vertices
    rim = v[(np.maximum(abs(v[:, 0]), abs(v[:, 1])) > 7.4) & (v[:, 2] > 3.0)]
    plate_z = rim[:, 2].min()                  # 상단 하우징 플랜지 밑면 = 상판 윗면
    sw.apply_translation([0, 0, -plate_z])
    cap = trimesh.load(MODELS / "keycap_1u_raw.stl")
    # KiCad 풋프린트(CAD_MX_1.00u): 스위치 z -5.1, 키캡 y축 180° 뒤집어 z +11.9
    cap.apply_transform(trimesh.transformations.rotation_matrix(math.pi, [0, 1, 0]))
    cap.apply_translation([0, 0, 11.9 - (plate_z - 5.1)])
    return sw, cap, plate_z


SW, CAP, _PLATE_Z = load_models()
SW_HULL = SW.convex_hull.vertices
CAP_HULL = CAP.convex_hull.vertices


# ---- 3D 변환 ----
def T(x, y, z):
    m = np.eye(4)
    m[:3, 3] = (x, y, z)
    return m


def Rx(a):
    c, s = math.cos(math.radians(a)), math.sin(math.radians(a))
    return np.array([[1, 0, 0, 0], [0, c, -s, 0], [0, s, c, 0], [0, 0, 0, 1.0]])


def Ry(a):
    c, s = math.cos(math.radians(a)), math.sin(math.radians(a))
    return np.array([[c, 0, s, 0], [0, 1, 0, 0], [-s, 0, c, 0], [0, 0, 0, 1.0]])


def Rz(a):
    c, s = math.cos(math.radians(a)), math.sin(math.radians(a))
    return np.array([[c, -s, 0, 0], [s, c, 0, 0], [0, 0, 1, 0], [0, 0, 0, 1.0]])


MIRROR = np.diag([-1.0, 1, 1, 1])


def euler(m):
    """R = Rz(γ)·Ry(β)·Rx(α) → (α, β, γ) 도. Sculta: rot(α,0,0) | rot(0,β,0) | rot(0,0,γ)."""
    r = m[:3, :3]
    b = -math.asin(max(-1.0, min(1.0, r[2, 0])))
    a = math.atan2(r[2, 1], r[2, 2])
    g = math.atan2(r[1, 0], r[0, 0])
    return tuple(math.degrees(v) for v in (a, b, g))


def apply(m, pts):
    return pts @ m[:3, :3].T + m[:3, 3]


# ---- 반쪽(왼손) 로컬 배치: x 안쪽+, y 뒤쪽+ ----
def alpha_frame(c, r):
    th = ALPHA * (CENTERROW - r) + math.degrees(STAGGER[c] / (R_ROW - CAP_TOP))
    ph = BETA * (CENTERCOL - c)
    return (T(0, 0, R_COL) @ Ry(ph) @ T(0, 0, -R_COL)
            @ T(0, 0, R_ROW) @ Rx(th) @ T(0, 0, -R_ROW))


def half_local():
    """[(frame, region)] 알파 18 + (시프트) + 엄지 4. 안쪽 열(c5) 가운데 행 중심이 x = -CAP_PITCH/2."""
    keys = [(alpha_frame(c, r), "A") for c in range(6) for r in range(3)]
    shift = T(-CAP_PITCH / 2 - alpha_frame(5, 1)[0, 3], 0, 0)
    keys = [(shift @ f, g) for f, g in keys]
    c5b = shift @ alpha_frame(5, 2)
    x0, y0, z0 = c5b[0, 3], c5b[1, 3], c5b[2, 3]
    # 엄지: 부채꼴 방향 오목(GAMMA) + 각 키가 사용자 쪽을 보게 THUMB_TILT
    fan = [(-2.75, 2.5, 0), (-1.66, 0.8, -8), (-0.57, -2.4, -16), (0.5, -6.8, -24)]
    if SHIFT is not None:
        fan = [SHIFT] + fan
    for i, (dx, dy, a) in enumerate(fan, start=-1 if SHIFT is not None else 0):
        ph = SHIFT_PHI if i < 0 else -GAMMA * (i - 1.5)
        z = z0 - THUMB_DROP + R_THUMB * (1 - math.cos(math.radians(ph))) - (SHIFT_DROP if i < 0 else 0)
        f = T(x0 + dx * U * THUMB_SPREAD, y0 - U - 6.5 + dy, z) @ Rz(a) @ Rx(THUMB_TILT) @ Ry(ph)
        keys.append((f, "T"))
    return keys


N_HALF = len(half_local())
SHIFT_IDX = 18 if SHIFT is not None else None   # 반쪽 안 시프트 위치


def plane_z(f, x, y, off=0.0):
    """키 프레임 f의 평면(법선 방향 off만큼 이동) 높이."""
    n, c = f[:3, 2], f[:3, 3] + f[:3, 2] * off
    return c[2] - (n[0] * (x - c[0]) + n[1] * (y - c[1])) / n[2]


def sq3(f, s, z=0.0):
    h = s / 2
    return apply(f, np.array([[-h, -h, z], [h, -h, z], [h, h, z], [-h, h, z]]))


def grid3(f, s, n=5, z=0.0):
    t = np.linspace(-s / 2, s / 2, n)
    return apply(f, np.array([[a, b, z] for a in t for b in t]))


def proj(pts):
    return MultiPoint([tuple(p[:2]) for p in pts]).convex_hull


class Layout:
    def __init__(self, half_gap, splay):
        self.splay, self.half_gap = splay, half_gap
        loc = half_local()
        ytop = max(f[1, 3] for f, _ in loc) + U / 2
        H = T(-half_gap, 0, 0) @ Ry(-TENT)
        piv = (-half_gap, ytop)
        S = T(*piv, 0) @ Rz(-splay) @ T(-piv[0], -piv[1], 0)
        # 엄지도 텐팅하되, 사용자 쪽 기울기(THUMB_TILT)는 월드 x축 기준 → 좌우 엄지가 가운데서 완만하게 만남
        left = [(S @ H @ f, g + "L") for f, g in loc]
        right = [(MIRROR @ f @ MIRROR, g[:-1] + "R") for f, g in left]
        self.keys = left + right
        self.regions = {}
        for f, g in self.keys:
            self.regions.setdefault(g, []).append(f)

    def caps2d(self, f):
        return proj(apply(f, CAP_HULL))

    def valid(self):
        caps = [self.caps2d(f).buffer(-0.5) for f, _ in self.keys]
        if unary_union(caps[:N_HALF]).intersects(unary_union(caps[N_HALF:])):
            return False
        # 좌우 스위치 몸통(투영)끼리
        sws = [proj(apply(f, SW_HULL)) for f, _ in self.keys]
        if unary_union(sws[:N_HALF]).intersects(unary_union(sws[N_HALF:])):
            return False
        return self.worst_sag() >= FLANGE_SAG

    # 표면: min(영역) max(평면)
    def surface(self, x, y, off=0.0):
        x, y = np.asarray(x, float), np.asarray(y, float)
        out = np.full(x.shape, np.inf)
        for fs in self.regions.values():
            fa = np.array(fs)
            n, c = fa[:, :3, 2], fa[:, :3, 3] + fa[:, :3, 2] * off
            z = c[:, 2, None] - (n[:, 0, None] * (x.ravel() - c[:, 0, None])
                                 + n[:, 1, None] * (y.ravel() - c[:, 1, None])) / n[:, 2, None]
            out = np.minimum(out, z.max(axis=0).reshape(x.shape))
        return out if out.shape else float(out)

    def seat_pts(self):
        return np.concatenate([grid3(f, SEAT - 1.0) for f, _ in self.keys])

    def worst_sag(self):
        p = self.seat_pts()
        return float((self.surface(p[:, 0], p[:, 1]) - p[:, 2]).min())

    def outline(self):
        pts = [p for f, _ in self.keys for p in apply(f, CAP_HULL)]
        pts += [p for f, _ in self.keys for p in apply(f, SW_HULL)]
        return proj(pts)


def bed_fit(poly):
    best = (-1e9, 0)
    for a2 in range(360):
        b = affinity.rotate(poly, a2 / 2).bounds
        w, h = b[2] - b[0], b[3] - b[1]
        m = max(min(BED[0] - w, BED[1] - h), min(BED[1] - w, BED[0] - h))
        best = max(best, (m, a2 / 2))
    return best


def make_outline(lay, pico_y1=None):
    hull = lay.outline()
    shapes = [hull]
    if pico_y1 is not None:
        shapes.append(box(-PICO_W / 2 - 4, pico_y1 - PICO_L, PICO_W / 2 + 4, pico_y1 + 1.0 + WALL - MARGIN))
    return unary_union(shapes).convex_hull.buffer(MARGIN - CORNER_R).buffer(CORNER_R, quad_segs=6).simplify(0.05)


def solve(splay):
    for hg in [h / 2 for h in range(-30, 80)]:
        lay = Layout(hg, splay)
        if lay.valid():
            return lay
    return None


best = None
for splay in range(SPLAY_MIN, SPLAY_MAX + 1):
    lay = solve(splay)
    if lay is None:
        continue
    fit, ang = bed_fit(make_outline(lay))
    print(f"  splay={splay} half_gap={lay.half_gap} fit={fit:.1f}")
    if best is None or fit > best[0]:
        best = (fit, ang, lay)
assert best, "유효한 배치 없음"
_, _, lay = best
keys = lay.keys

# ---- 높이: 가장 낮은 스위치 부분이 하판 + WIRE_GAP 위 ----
zmin_sw = min(apply(f, SW_HULL)[:, 2].min() for f, _ in keys)
b = BOT_T + WIRE_GAP - zmin_sw
keys = [(T(0, 0, b) @ f, g) for f, g in keys]
lay.keys = keys
lay.regions = {}
for f, g in keys:
    lay.regions.setdefault(g, []).append(f)

# ---- 피코 + 외곽 ----
sw_proj = unary_union([proj(apply(f, SW_HULL)) for f, _ in keys])
y1 = make_outline(lay).bounds[3] - WALL - 1.0


def mounts_clear(y1):
    y = y1 - (PICO_L - PICO_HOLE_DY) / 2
    return all(Point(sx * PICO_HOLE_DX / 2, y).distance(sw_proj) >= PEG_SHOULDER_R + 0.6 for sx in (-1, 1))


while not mounts_clear(y1):
    y1 += 0.25
outline = make_outline(lay, y1)
fit, fit_angle = bed_fit(outline)
assert fit >= BED_MARGIN, f"출력판에 안 들어감: 여유 {fit:.1f}"
pico = box(-PICO_W / 2, y1 - PICO_L, PICO_W / 2, y1)


def roof(x, y):
    return lay.surface(x, y)


def under(x, y):
    return lay.surface(x, y, -PLATE_T)


all_keys = keys

sag = lay.worst_sag()
_sp = lay.seat_pts()
intr = float((lay.surface(_sp[:, 0], _sp[:, 1]) - _sp[:, 2]).max())

_edge = outline.exterior
edge_z = [roof(*_edge.interpolate(_edge.length * i / 1500).coords[0]) for i in range(1500)]
Z_MIN, Z_MAX = min(edge_z), max(max(edge_z), max(apply(f, CAP_HULL)[:, 2].max() for f, _ in all_keys))
assert Z_MIN > BOT_T + 4, f"벽이 너무 낮음 {Z_MIN:.1f}"

# 피코 높이: 지붕 밑면 / 위에 걸친 스위치 아래
pico_keep = pico.buffer(1.0)
over = [p[2] for f, _ in all_keys for p in apply(f, SW_HULL) if pico_keep.contains(Point(p[0], p[1]))]
grid_pico = [(x, y) for x in np.linspace(-PICO_W / 2, PICO_W / 2, 5) for y in np.linspace(y1 - PICO_L, y1, 11)]
PCB_TOP = round(min([min(under(*p) for p in grid_pico)] + [z - WIRE_GAP for z in over]) - STANDOFF_H, 3)
PCB_BOT = PCB_TOP - PICO_T
assert PCB_BOT - BOT_T >= 4.0, f"피코 납땜 여유 부족 {PCB_BOT - BOT_T:.2f}"
hole_y = [y1 - (PICO_L - PICO_HOLE_DY) / 2, y1 - PICO_L + (PICO_L - PICO_HOLE_DY) / 2]
pegs = [(sx * PICO_HOLE_DX / 2, hole_y[0]) for sx in (-1, 1)]
far = [(sx * PICO_HOLE_DX / 2, hole_y[1]) for sx in (-1, 1)]

# ---- 하판 보스 ----
cavity = outline.buffer(-WALL, join_style="mitre").simplify(0.05)
keepout = unary_union([sw_proj, pico.buffer(1.0)])
ring_ = outline.buffer(-(WALL + 0.9)).exterior   # 보스가 바깥면에 접하지 않게
L = ring_.length
bosses = []
for i in range(SCREW_N * 12):
    p = ring_.interpolate(L * i / (SCREW_N * 12))
    if p.x > 0.5 or p.distance(keepout) < BOSS_R + 0.5 or under(p.x, p.y) < BOT_T + BOSS_PILOT_L + 1.0:
        continue
    if all(p.distance(q) > L / SCREW_N * 0.8 for q in bosses):
        bosses.append(p)
bosses = [Point(0, p.y) if p.x > -8 else p for p in bosses]
bosses += [Point(-p.x, p.y) for p in bosses if p.x < 0]
assert len(bosses) >= 6, f"보스 자리 부족: {len(bosses)}"
bxy = [(p.x, p.y) for p in bosses]
for x, y in bxy:
    assert BOT_T + BOSS_PILOT_L + 0.5 < under(x, y), f"보스 파일럿이 너무 김 @({x:.0f},{y:.0f})"

# ---- 고무발 홈: 반쪽마다 뒤-바깥, 바깥 꼭짓점, 앞-바깥(시프트 아래), 앞-안쪽(엄지 아래) ----
# 타자 하중이 지지 다각형 밖으로 나가지 않도록 외곽 꼭짓점 가까이 둔다. 나사 카운터싱크는 피한다.
FOOT_TARGETS = [(-105, 80), (-140, 14), (-115, -30), (-28, -70)]
foot_ring = outline.buffer(-(FOOT_RECESS_R + 2.5)).exterior.segmentize(1.0)
foot_ok = [Point(c) for c in foot_ring.coords
           if all(Point(c).distance(Point(b)) > FOOT_RECESS_R + CSK_R + 1.5 for b in bxy)]
fxy = [(q.x, q.y) for q in (min(foot_ok, key=lambda c: c.distance(Point(t))) for t in FOOT_TARGETS)]
fxy += [(-x, y) for x, y in fxy]


# ---- Sculta 출력 ----
def ring(poly, nd=3):
    return "[" + ", ".join(f"({x:.{nd}f}, {y:.{nd}f})" for x, y in list(poly.exterior.coords)[:-1]) + "]"


def at(pts, z):
    return "[" + ", ".join(f"({p[0]:.3f}, {p[1]:.3f}, {z:.3f})" for p in pts) + "]"


def fargs(f):
    a, bb, g = euler(f)
    x, y, z = f[:3, 3]
    return f"{a:.4f}, {bb:.4f}, {g:.4f}, {x:.4f}, {y:.4f}, {z:.4f}"


ZTOP = Z_MAX + 20
region_air = {}
for g, fs in lay.regions.items():
    for name, off in (("_air", 0.0), ("_oair", -PLATE_T)):
        expr = " | ".join([f"hs({fargs(fs[0])}, {off})"] + [f"intersect(hs({fargs(f)}, {off}))" for f in fs[1:]])
        region_air[name + g] = expr

ob = outline.bounds
lines = [
    "# 자동 생성: gen_concave.py — 직접 수정하지 말고 생성기 파라미터를 바꾸세요",
    'units("mm")',
    f"# 키 {len(all_keys)}개, 스플레이 ±{lay.splay}°, 텐팅 {TENT}°, 행 곡률 {ALPHA}°, 열 곡률 {BETA}°",
    f"# 외곽 {ob[2] - ob[0]:.1f} x {ob[3] - ob[1]:.1f} mm → 출력판 {fit_angle}° 회전 시 여유 {fit:.1f}mm",
    f"# 벽 높이 {Z_MIN:.1f}..{max(edge_z):.1f} mm, 키캡 포함 최고 {Z_MAX:.1f} mm",
    # 반공간(키 평면 위쪽) / 키 프레임 기준 상자
    "def hs(ax, ay, az, px, py, pz, o) = box(1200, 1200, 600, z0=o) | rot(ax, 0, 0) | rot(0, ay, 0) | rot(0, 0, az) | move(px, py, pz)",
    "def kb(s, z0, h, ax, ay, az, px, py, pz) = box(s, s, h, z0=z0) | rot(ax, 0, 0) | rot(0, ay, 0) | rot(0, 0, az) | move(px, py, pz)",
    f"_proj = {ring(outline)}",
    f"_cavity = {ring(cavity)}",
    *[f"{k} = {v}" for k, v in region_air.items()],
    f"_cav = extrude2d(_cavity, {BOT_T - 1}, {ZTOP:.1f})",
    *[f"  | cut(_oair{g})" for g in lay.regions],
    f"housing = extrude2d(_proj, {BOT_T}, {ZTOP:.1f})",
    "  | cut(_cav)",
    f"  | add(cyl({BOSS_R}, {ZTOP - BOT_T:.3f}, segs=32), at={at(bxy, (ZTOP + BOT_T) / 2)})",
    f"  | add(cyl({PEG_SHOULDER_R}, {ZTOP - PCB_TOP:.3f}, segs=24), at={at(pegs, (ZTOP + PCB_TOP) / 2)})",
    *[f"  | cut(_air{g})" for g in lay.regions],
    f"  | cut(cyl({BOSS_PILOT_R}, {BOSS_PILOT_L * 2}, segs=24), at={at(bxy, BOT_T)})",
    f"  | add(cyl({PEG_R}, {PEG_L + 0.2}, segs=24), at={at(pegs, PCB_TOP - PEG_L / 2 + 0.1)})",
]
for i, (f, g) in enumerate(all_keys):
    a = fargs(f)
    lines.append(f"  | cut(kb({SHIFT_SEAT if i % N_HALF == SHIFT_IDX else SEAT}, 0, 40, {a}))")
    lines.append(f"  | cut(kb({HOLE}, {-PLATE_T - 3}, 60, {a}))")
    lines.append(f"  | cut(kb({POCKET}, {-PLATE_T - 3}, {PLATE_T + 3 - LIP_T}, {a}))")
lines += [
    f"  | cut(box({USB_W}, {WALL * 8}, {USB_H}, at=(0, {ob[3]:.2f}, {PCB_TOP + 1.6:.2f})))",
    '  | mat("pla_white", color=(0.92, 0.92, 0.90), roughness=0.6)',
    f"bottom = extrude2d(_proj, 0, {BOT_T})",
    f"  | cut(cyl({SCREW_R}, 10, segs=24), at={at(bxy, 0)})",
    f"  | cut(cone({CSK_R + 0.3}, {SCREW_R - 0.3}, {CSK_R - SCREW_R + 0.6:.2f}, segs=24), at={at(bxy, (CSK_R - SCREW_R + 0.6) / 2 - 0.3)})",
    f"  | cut(cyl({FOOT_RECESS_R}, {FOOT_RECESS_D * 2}, segs=48), at={at(fxy, 0)})",
    f"  | add(cyl({POST_R}, {PCB_BOT - BOT_T + 0.1:.3f}, segs=32), at={at(pegs + far, (PCB_BOT + BOT_T - 0.1) / 2)})",
    f"  | add(cyl({PEG_R}, {PICO_T + 1.1:.3f}, segs=24), at={at(far, PCB_BOT + (PICO_T + 1) / 2 - 0.05)})",
    f"  | cut(cyl({PEG_R + 0.2}, 3, segs=24), at={at(pegs, PCB_BOT)})",
    '  | mat("pla_grey", color=(0.35, 0.36, 0.38), roughness=0.7)',
    f"pico_ref = box({PICO_W}, {PICO_L}, {PICO_T}, at=(0, {y1 - PICO_L / 2:.3f}, {PCB_TOP - PICO_T / 2:.3f}))",
    f"  | cut(cyl(1.05, 4, segs=24), at={at(pegs + far, PCB_TOP - PICO_T / 2)})",
    f"  | add(box(8, 5.5, 2.8, at=(0, {y1 - 2.75 + 1.3:.2f}, {PCB_TOP + 1.4:.3f})))",
    '  | mat("pico_green", color=(0.1, 0.45, 0.2))',
    "clearance(housing, pico_ref)",
    "clearance(bottom, pico_ref)",
    "clearance(housing, bottom)",
]
(HERE / "case.sculta").write_text("\n".join(lines) + "\n", encoding="utf-8")
(HERE / "poses.json").write_text(json.dumps({
    "plate_z_in_switch_model": _PLATE_Z,
    "keys": [{"region": g, "frame": f.round(6).tolist()} for f, g in all_keys],
    "pico": {"y0": y1 - PICO_L, "y1": y1, "pcb_top": PCB_TOP},
}, indent=1), encoding="utf-8")
print(f"splay={lay.splay} half_gap={lay.half_gap} keys={len(all_keys)} bosses={len(bosses)} "
      f"outline={ob[2] - ob[0]:.1f}x{ob[3] - ob[1]:.1f} bed_fit={fit:.1f}mm@{fit_angle}deg "
      f"wall_z={Z_MIN:.1f}..{max(edge_z):.1f} cap_top_max={Z_MAX:.1f} "
      f"seat_sag={sag:.2f} seat_intrusion={intr:.2f} "
      f"pico_solder_gap={PCB_BOT - BOT_T:.1f} R_row={R_ROW:.1f} R_col={R_COL:.1f} "
      f"feet={[(round(x, 1), round(y, 1)) for x, y in fxy]}")
