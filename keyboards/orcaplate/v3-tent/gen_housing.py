"""Orca Echo 풍 45키 유니바디 스플릿 텐팅 케이스 → Sculta-Pipe 스크립트 생성기.

- housing: 상판 + 벽 일체형. 좌우 반쪽 상판이 각각 열 방향 축을 기준으로 TENT만큼 기울어
  검지 쪽(안쪽)이 새끼 쪽(바깥)보다 높다 → 가운데가 용마루인 지붕형. 벽은 수직, 바닥은 수평.
  중앙 키는 용마루 위에 걸치므로 그 자리만 지붕을 수평으로 얕게 파낸 자리(recess)에 올린다.
- bottom:  평판 하판. 벽 안쪽 수직 보스에 M2 접시머리 나사로 고정.
- Pi Pico: 가운데 위쪽, USB 끝이 뒷벽에 닿게. 텐팅으로 높아진 안쪽 스위치 밑에 수평으로 두고
  USB 쪽은 지붕의 숄더+위치 핀, 반대쪽은 하판 받침 기둥(위치 핀)이 받친다.
- SPLAY는 출력판(BED) 여유가 가장 큰 각도로, HALF_GAP은 키캡이 겹치지 않고 각 반쪽 키가
  용마루를 넘지 않는 최소 간격으로 자동 탐색한다.
- 출력: 윗면이 평면이 아니므로 하우징은 바닥(열린 면)을 베드에 두고 지붕 밑에 서포트를 넣어 출력.
  출력 판정은 수평 투영 외곽으로 한다.

사용: uv run --with shapely python gen_housing.py
출력: case.sculta (같은 폴더)
"""
import math
from pathlib import Path

from shapely import affinity
from shapely.geometry import Point, Polygon, box
from shapely.ops import unary_union

# ---- 레이아웃 파라미터 (mm, 도) ----
U = 19.05                 # 키 피치
SPLAY_MIN, SPLAY_MAX = 15.0, 30.0   # 한쪽 회전각 탐색 범위 (왼손 시계, 오른손 반시계)
STAGGER = [0.0, 0.0, 5.0, 9.0, 5.0, 2.5]   # 바깥 새끼(0) → 안쪽 검지(5)
PINKY_BOTTOM = False      # 새끼 아래 보조키 2개 (True면 49키, False면 45키)

# ---- 출력판 ----
BED = (240.0, 190.0)
BED_MARGIN = 2.0          # 출력판 대비 최소 여유 (폭·깊이 중 빡빡한 쪽, 양쪽 합)

# ---- 스위치 / 상판 ----
HOLE = 14.0               # MX 스위치 컷아웃
POCKET = 15.0             # 스위치 클립 여유 (상판 밑면 포켓)
SW_BODY = 15.6            # 상판 아래 스위치 몸통 + 다이오드 다리 여유 (간섭 검사용)
FLAT_ZONE = 16.0          # 스위치 하나가 평면 위에 있어야 하는 영역 (용마루 경계 검사용)
RECESS = 18.4             # 중앙 키 수평 자리 (키캡 18 + 여유)
PLATE_T = 3.0             # 상판 두께 (상판에 수직)
LIP_T = 1.5               # MX 클립이 걸리는 두께
SW_DEPTH = 8.3            # 상판 윗면 → MX 핀 끝
WIRE_GAP = 1.7            # 핀 끝 → 하판 (다이오드/전선)

# ---- 케이스 ----
TENT = 6.0                # 좌우 텐팅 각 (검지 쪽이 높음)
MARGIN = 4.0              # 키캡 외곽 → 케이스 외곽
CORNER_R = 5.0
WALL = 2.0
BOT_T = 2.0               # 하판 두께
BOSS_R = 2.6              # 하판 고정 보스
BOSS_PILOT_R = 0.8        # M2 셀프태핑
BOSS_PILOT_L = 6.0
SCREW_R = 1.1             # 하판 관통 (M2)
CSK_R = 2.1               # 접시머리 카운터싱크 반지름
SCREW_N = 10

# ---- Raspberry Pi Pico (데이터시트 기준) ----
PICO_W, PICO_L, PICO_T = 21.0, 51.0, 1.0
PICO_HOLE_DX, PICO_HOLE_DY = 11.4, 47.0      # 마운트 홀 간격, 홀 지름 2.1
PICO_CLEAR = 2.0          # 피코 외곽 ↔ 스위치 몸통 최소 거리 (배선 여유)
STANDOFF_H = 3.5          # PCB 윗면 위 부품 여유 (USB 커넥터·BOOTSEL 높이)
POST_R = 2.4              # 하판 받침 기둥 (4개 홀 아래)
PEG_SHOULDER_R = 1.5      # USB 쪽: 커넥터(폭 8)가 두 홀 사이에 있어 가는 숄더 + 위치 핀
PEG_R = 0.9
PEG_L = 2.0
USB_W, USB_H = 12.5, 7.0  # 케이블 플러그 컷아웃

CASE_H = SW_DEPTH + WIRE_GAP                 # 상판 윗면 → 하판 윗면 (상판에 수직)
K = math.tan(math.radians(TENT))
CT = math.cos(math.radians(TENT))


def half_keys():
    """왼손 기준 (x, y, rot) 리스트. x는 바깥→안쪽 증가, 안쪽 열 중심이 x=0."""
    keys = []
    for c in range(6):
        x = (c - 5) * U
        for r in range(3):                      # 상/중/하 3행
            keys.append((x, -r * U + STAGGER[c], 0.0))
    for c in ((0, 1) if PINKY_BOTTOM else ()):  # 새끼 아래 보조키 2개
        keys.append(((c - 5) * U, -3 * U + STAGGER[c], 0.0))
    # 엄지 4키: 검지 열 아래에서 안쪽으로 부채꼴
    ty = -3 * U - 4.0
    for dx, dy, a in [(-2.75, 2.5, 0), (-1.66, 0.8, -8),
                      (-0.57, -2.4, -16), (0.5, -6.8, -24)]:
        keys.append((dx * U, ty + dy, a))
    return keys


N_HALF = len(half_keys())


def normal(splay, right):
    """반쪽 상판의 안쪽(오르막) 방향 수평 단위벡터."""
    s, c = math.sin(math.radians(splay)), math.cos(math.radians(splay))
    return (-c, -s) if right else (c, -s)


def place(keys, mirror, half_gap, splay):
    out = []
    for x, y, a in keys:
        x = x - half_gap - U / 2                # 안쪽 열 중심을 중앙에서 띄움
        # 안쪽-위 꼭짓점 기준 회전 → 위쪽이 모이고 아래가 벌어지는 앨리스형
        px, py = -half_gap, U / 2 + 9.0
        th = math.radians(-splay)
        dx, dy = x - px, y - py
        rx = px + dx * math.cos(th) - dy * math.sin(th)
        ry = py + dx * math.sin(th) + dy * math.cos(th)
        ang = a - splay
        if mirror:
            rx, ang = -rx, -ang
        out.append((rx, ry, ang))
    return out


def tent_proj(poly, splay, right):
    """기울어진 상판 위 도형을 수평 투영: 오르막 방향 성분을 cos(TENT)로 압축."""
    nx, ny = normal(splay, right)
    return Polygon([(x - nx * (x * nx + y * ny) * (1 - CT), y - ny * (x * nx + y * ny) * (1 - CT))
                    for x, y in poly.exterior.coords])


def sq(cx, cy, ang, s):
    return affinity.rotate(box(cx - s / 2, cy - s / 2, cx + s / 2, cy + s / 2),
                           ang, origin=(cx, cy))


def ring(poly, nd=3):
    pts = list(poly.exterior.coords)[:-1]
    return "[" + ", ".join(f"({x:.{nd}f}, {y:.{nd}f})" for x, y in pts) + "]"


def verts(poly):
    return list(poly.exterior.coords)[:-1]


def bed_fit(poly):
    """출력판 위에서 0.5° 단위로 돌려 가장 큰 여유(mm)와 그 각도."""
    best = (-1e9, 0.0)
    for a2 in range(360):
        b = affinity.rotate(poly, a2 / 2).bounds
        w, h = b[2] - b[0], b[3] - b[1]
        m = max(min(BED[0] - w, BED[1] - h), min(BED[1] - w, BED[0] - h))
        best = max(best, (m, a2 / 2))
    return best


class Layout:
    """키 배치(수평 투영) + 외곽 + 피코 위치."""

    def __init__(self, half_gap, splay):
        self.splay, self.half_gap = splay, half_gap
        raw = place(half_keys(), False, half_gap, splay) + place(half_keys(), True, half_gap, splay)
        tl, tr = raw[N_HALF - 1], raw[2 * N_HALF - 1]
        self.center = (0.0, (tl[1] + tr[1]) / 2 - 2.0, 0.0)   # 중앙 키 (수평 자리)
        self.side = [False] * N_HALF + [True] * N_HALF + [None]

        def shapes(s):
            out = [tent_proj(sq(x, y, a, s), splay, self.side[i]) for i, (x, y, a) in enumerate(raw)]
            return out + [sq(*self.center, s)]

        self.shape = shapes
        self.bodies = unary_union(shapes(SW_BODY))
        self.pockets = unary_union(shapes(POCKET))
        # 피코: 가운데 위쪽, USB 끝이 뒤쪽 벽에 닿게. 텐팅으로 안쪽 스위치가 높으므로 그 밑으로
        # 들어갈 수 있다(높이는 PCB_TOP에서 검사). 평면에서는 마운트 기둥만 스위치를 피하면 된다.
        caps = unary_union(shapes(U))
        y1 = caps.convex_hull.buffer(MARGIN).bounds[3] - WALL - 1.0     # 돌출 없이 벽에 닿는 위치
        while not self._mounts_clear(y1):
            y1 += 0.25
        self.pico = box(-PICO_W / 2, y1 - PICO_L, PICO_W / 2, y1)
        bump = box(-PICO_W / 2 - 4, y1 - PICO_L, PICO_W / 2 + 4, y1 + 1.0 + WALL - MARGIN)
        self.outline = unary_union([caps, bump]).convex_hull.buffer(MARGIN - CORNER_R) \
            .buffer(CORNER_R, quad_segs=6).simplify(0.05)

    def _mounts_clear(self, y1):
        """지붕에서 내려오는 USB 쪽 숄더가 스위치 몸통과 겹치지 않는지.
        USB 반대쪽 끝은 스위치 밑이라 지붕에 매달 수 없으므로 하판 받침 기둥이 받친다."""
        y = y1 - (PICO_L - PICO_HOLE_DY) / 2
        return all(Point(sx * PICO_HOLE_DX / 2, y).distance(self.bodies) >= PEG_SHOULDER_R + 0.6
                   for sx in (-1, 1))

    def valid(self):
        caps = self.shape(18.0)
        if unary_union(caps[:N_HALF]).intersects(unary_union(caps[N_HALF:])) or caps[-2].intersects(caps[-1]):
            return False
        # 각 반쪽 스위치 영역이 용마루(x=0)를 넘지 않아야 함
        return unary_union(self.shape(FLAT_ZONE)[:N_HALF]).bounds[2] <= -0.3


def solve(splay):
    for half_gap in [h / 4 for h in range(-240, 120)]:
        lay = Layout(half_gap, splay)
        if lay.valid():
            return lay
    raise SystemExit("간격을 찾지 못함")


# 출력판 여유가 가장 큰 스플레이 탐색
best = None
for splay in [SPLAY_MIN + i for i in range(0, int(SPLAY_MAX - SPLAY_MIN) + 1)]:
    lay = solve(splay)
    fit, fit_angle = bed_fit(lay.outline)
    if best is None or fit > best[0]:
        best = (fit, fit_angle, lay)
fit, fit_angle, lay = best
if fit < BED_MARGIN:
    raise SystemExit(f"출력판에 안 들어감: 최대 여유 {fit:.1f}mm")
splay, half_gap, outline, pico = lay.splay, lay.half_gap, lay.outline, lay.pico
nL, nR = normal(splay, False), normal(splay, True)


# ---- 높이: 지붕 z(x, y) = b + min(K·(p·nL), K·(p·nR)) ----
def plane_rel(x, y):
    return min(K * (x * nL[0] + y * nL[1]), K * (x * nR[0] + y * nR[1]))


# 가장 낮은 외곽에서도 스위치 깊이 확보 → b
b = BOT_T + CASE_H / CT - min(plane_rel(x, y) for x, y in verts(outline))


def roof(x, y, off=0.0):
    return b + off + plane_rel(x, y)


def under(x, y):
    return roof(x, y, -PLATE_T / CT)


# 중앙 키 자리: 자리 영역의 지붕 최저점 높이로 수평. 파인 깊이가 클립 립보다 얕아야 함
recess = sq(*lay.center, RECESS)
Z_C = min(roof(x, y) for x, y in verts(recess))
recess_depth = max(roof(x, y) for x, y in verts(recess)) - Z_C
assert Z_C - LIP_T - max(under(x, y) for x, y in verts(sq(*lay.center, POCKET))) >= 0, "중앙 키 립 두께 부족"
Z_MIN = min(roof(x, y) for x, y in verts(outline))
_edge = outline.exterior
Z_MAX = max(roof(*_edge.interpolate(_edge.length * i / 2000).coords[0]) for i in range(2000))

# ---- 피코: 지붕 밑면·위에 걸친 스위치 핀 아래 STANDOFF_H에 수평 ----
px0, py0, px1, py1 = pico.bounds
# 피코 위(부품면)에 걸치는 스위치: 핀 끝 - 배선 여유 아래로 부품 높이(STANDOFF_H)만큼 띄운다
_over = [min(roof(x, y) for x, y in verts(bd)) - SW_DEPTH / CT - WIRE_GAP
         for bd in lay.shape(SW_BODY) if bd.intersects(pico.buffer(1.0))]
PCB_TOP = round(min([min(under(x, y) for x, y in verts(pico))] + _over) - STANDOFF_H, 3)
assert PCB_TOP - PICO_T - BOT_T >= 2.0, f"피코 뒷면 납땜 여유 부족 ({PCB_TOP - PICO_T - BOT_T:.2f})"
hole_y = [py1 - (PICO_L - PICO_HOLE_DY) / 2, py0 + (PICO_L - PICO_HOLE_DY) / 2]
pegs = [(sx * PICO_HOLE_DX / 2, hole_y[0]) for sx in (-1, 1)]
far = [(sx * PICO_HOLE_DX / 2, hole_y[1]) for sx in (-1, 1)]
PCB_BOT = PCB_TOP - PICO_T

# ---- 하판 보스 ----
cavity = outline.buffer(-WALL, join_style="mitre").simplify(0.05)
keepout = unary_union([lay.bodies, pico.buffer(1.0)])
boss_ring = outline.buffer(-(WALL + 0.6)).exterior
L = boss_ring.length
bosses = []
for i in range(SCREW_N * 12):
    p = boss_ring.interpolate(L * i / (SCREW_N * 12))
    if p.x > 0.5 or p.distance(keepout) < BOSS_R + 0.5:
        continue
    if all(p.distance(q) > L / SCREW_N * 0.8 for q in bosses):
        bosses.append(p)
bosses = [Point(0, p.y) if p.x > -8 else p for p in bosses]   # 중앙 근처는 x=0으로 스냅
bosses += [Point(-p.x, p.y) for p in bosses if p.x < 0]
assert len(bosses) >= 6, f"보스 자리 부족: {len(bosses)}"
bxy = [(p.x, p.y) for p in bosses]
for x, y in bxy:
    assert BOT_T + BOSS_PILOT_L / 2 < under(x, y), f"보스 파일럿이 너무 김 @({x:.0f},{y:.0f})"


def at(pts, z):
    return "[" + ", ".join(f"({p[0]:.3f}, {p[1]:.3f}, {z:.3f})" for p in pts) + "]"


BIG, ZTOP = 400, Z_MAX + 20


def halfspace(offset, right):
    """반쪽 지붕 평면(b + offset) 위쪽 반공간. (u, z) 단면을 X축 90°로 세우고 Z축으로 돌려 u를 오르막 방향에 맞춘다."""
    h0 = b + offset
    prof = f"[({-BIG}, {h0 - K * BIG:.3f}), ({BIG}, {h0 + K * BIG:.3f}), ({BIG}, {BIG}), ({-BIG}, {BIG})]"
    ang = 180 + splay if right else -splay
    return f"extrude2d({prof}, {-BIG}, {BIG}) | rot(90, 0, 0) | rot(0, 0, {ang})"


shapes14, shapes15 = lay.shape(HOLE), lay.shape(POCKET)
hole_lines = []
for side, h14, h15 in zip(lay.side, shapes14, shapes15):
    z_lo = min(under(x, y) for x, y in verts(h15)) - 1
    if side is None:                            # 중앙 키: 수평으로 파낸 자리
        hole_lines.append(f"  | cut(extrude2d({ring(recess)}, {Z_C:.3f}, {ZTOP:.1f}))")
        hole_lines.append(f"  | cut(extrude2d({ring(h14)}, {Z_C - LIP_T - 1:.2f}, {ZTOP:.1f}))")
        hole_lines.append(f"  | cut(extrude2d({ring(h15)}, {z_lo:.2f}, {Z_C - LIP_T:.2f}))")
    else:                                       # 반쪽 키: 포켓 윗면은 립 두께 아래 기울어진 평면
        z_hole = min(roof(x, y) for x, y in verts(h14)) - LIP_T / CT - 1
        z_hi = max(roof(x, y) for x, y in verts(h15))
        lip = "_lipR" if side else "_lipL"
        hole_lines.append(f"  | cut(extrude2d({ring(h14)}, {z_hole:.2f}, {ZTOP:.1f}))")
        hole_lines.append(f"  | cut(extrude2d({ring(h15)}, {z_lo:.2f}, {z_hi:.2f}) | cut({lip}))")

ob = outline.bounds
lines = [
    "# 자동 생성: gen_housing.py — 직접 수정하지 말고 생성기 파라미터를 바꾸세요",
    'units("mm")',
    f"# 키 {len(shapes14)}개, 스플레이 ±{splay}°, 텐팅 {TENT}°, 중앙 반간격 {half_gap}mm",
    f"# 외곽 {ob[2] - ob[0]:.1f} x {ob[3] - ob[1]:.1f} mm → 출력판 {BED[0]:.0f}x{BED[1]:.0f}에 "
    f"{fit_angle}° 회전 시 여유 {fit:.1f}mm (바닥면 출력)",
    f"# 높이: 바깥 최저 {Z_MIN:.1f} / 용마루 최고 {Z_MAX:.1f} mm (하판 포함, 키캡 제외), 중앙 키 자리 깊이 최대 {recess_depth:.2f}mm",
    f"_proj = {ring(outline)}",
    f"_cavity = {ring(cavity)}",
    f"_lipL = {halfspace(-LIP_T / CT, False)}",
    f"_lipR = {halfspace(-LIP_T / CT, True)}",
    f"_cav = extrude2d(_cavity, {BOT_T - 1}, {ZTOP:.1f})",
    f"  | cut({halfspace(-PLATE_T / CT, False)})",
    f"  | cut({halfspace(-PLATE_T / CT, True)})",
    f"housing = extrude2d(_proj, {BOT_T}, {ZTOP:.1f})",
    "  | cut(_cav)",
    # 수직 보스·스탠드오프를 위까지 세운 뒤 지붕 위를 한꺼번에 잘라 낸다
    f"  | add(cyl({BOSS_R}, {ZTOP - BOT_T:.3f}, segs=32), at={at(bxy, (ZTOP + BOT_T) / 2)})",
    f"  | add(cyl({PEG_SHOULDER_R}, {ZTOP - PCB_TOP:.3f}, segs=24), at={at(pegs, (ZTOP + PCB_TOP) / 2)})",
    f"  | cut({halfspace(0, False)})",
    f"  | cut({halfspace(0, True)})",
    f"  | cut(cyl({BOSS_PILOT_R}, {BOSS_PILOT_L * 2}, segs=24), at={at(bxy, BOT_T)})",
    f"  | add(cyl({PEG_R}, {PEG_L + 0.2}, segs=24), at={at(pegs, PCB_TOP - PEG_L / 2 + 0.1)})",
    # 홀은 하나씩 순차 컷 (한 번에 합쳐 자르면 non-manifold)
    *hole_lines,
    # USB 컷아웃 (뒤쪽 벽 관통, 커넥터 중심 = PCB 윗면 + 1.6)
    f"  | cut(box({USB_W}, {WALL * 8}, {USB_H}, at=(0, {ob[3]:.2f}, {PCB_TOP + 1.6:.2f})))",
    '  | mat("pla_white", color=(0.92, 0.92, 0.90), roughness=0.6)',
    # 하판: 관통 구멍 + 바닥면 카운터싱크
    f"bottom = extrude2d(_proj, 0, {BOT_T})",
    f"  | cut(cyl({SCREW_R}, 10, segs=24), at={at(bxy, 0)})",
    f"  | cut(cone({CSK_R + 0.3}, {SCREW_R - 0.3}, {CSK_R - SCREW_R + 0.6:.2f}, segs=24), at={at(bxy, (CSK_R - SCREW_R + 0.6) / 2 - 0.3)})",
    # 피코 받침 기둥: 하판을 닫으면 PCB를 USB 쪽 숄더에 눌러 고정. 반대쪽은 위치 핀, USB 쪽은 핀 끝 자리
    f"  | add(cyl({POST_R}, {PCB_BOT - BOT_T + 0.1:.3f}, segs=32), at={at(pegs + far, (PCB_BOT + BOT_T - 0.1) / 2)})",
    f"  | add(cyl({PEG_R}, {PICO_T + 1.1:.3f}, segs=24), at={at(far, PCB_BOT + (PICO_T + 1) / 2 - 0.05)})",
    f"  | cut(cyl({PEG_R + 0.2}, 3, segs=24), at={at(pegs, PCB_BOT)})",
    '  | mat("pla_grey", color=(0.35, 0.36, 0.38), roughness=0.7)',
    # 확인용 Pico 더미 (출력 대상 아님)
    f"pico_ref = box({PICO_W}, {PICO_L}, {PICO_T}, at=(0, {(py0 + py1) / 2:.2f}, {PCB_TOP - PICO_T / 2:.3f}))",
    f"  | cut(cyl(1.05, 4, segs=24), at={at(pegs + far, PCB_TOP - PICO_T / 2)})",
    f"  | add(box(8, 5.5, 2.8, at=(0, {py1 - 2.75 + 1.3:.2f}, {PCB_TOP + 1.4:.3f})))",
    '  | mat("pico_green", color=(0.1, 0.45, 0.2))',
    "clearance(housing, pico_ref)",
    "clearance(bottom, pico_ref)",
    "clearance(housing, bottom)",
]
Path(__file__).with_name("case.sculta").write_text("\n".join(lines) + "\n", encoding="utf-8")
print(f"splay={splay} half_gap={half_gap} keys={len(shapes14)} bosses={len(bosses)} "
      f"outline={ob[2] - ob[0]:.1f}x{ob[3] - ob[1]:.1f} bed_fit={fit:.1f}mm@{fit_angle}deg "
      f"z_min={Z_MIN:.1f} z_max={Z_MAX:.1f} recess_depth={recess_depth:.2f} "
      f"pico_solder_gap={PCB_TOP - PICO_T - BOT_T:.1f}")
