"""Orca Echo 풍 45키 유니바디 스플릿 틸트 케이스 → Sculta-Pipe 스크립트 생성기.

- housing: 상판 + 벽 일체형. 상판은 앞뒤로 TILT만큼 기울고(뒤가 높음) 벽은 수직, 바닥은 수평.
- bottom:  평판 하판. 벽 안쪽 수직 보스에 M2 접시머리 나사로 고정.
- Pi Pico: 가운데 웨지, 상판 밑면에 부품면을 위로 매단다(스위치 깊이 안에 수납).
- SPLAY는 출력판(BED) 여유가 가장 큰 각도로, HALF_GAP은 키캡이 겹치지 않는
  최소 간격으로 자동 탐색한다. 피코는 가운데 위쪽 웨지에 올리고 외곽을 그만큼 넓힌다.
  하우징은 상판 윗면을 베드에 두고 출력하므로 외곽 실치수로 판정.

사용: uv run --with shapely python gen_housing.py
출력: case.sculta (같은 폴더)
"""
import math
from pathlib import Path

from shapely import affinity
from shapely.geometry import Point, box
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
PLATE_T = 3.0             # 상판 두께
LIP_T = 1.5               # MX 클립이 걸리는 두께
SW_DEPTH = 8.3            # 상판 윗면 → MX 핀 끝
WIRE_GAP = 1.7            # 핀 끝 → 하판 (다이오드/전선)

# ---- 케이스 ----
TILT = 5.0                # 앞뒤 타이핑 경사 (뒤가 높음)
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
STANDOFF_H = 3.5          # 상판 밑면 → PCB 윗면 (USB 커넥터·BOOTSEL 높이)
STANDOFF_R = 2.4          # 반대쪽 끝: M2 나사 스탠드오프
PEG_SHOULDER_R = 1.5      # USB 쪽: 커넥터(폭 8)가 두 홀 사이에 있어 가는 숄더 + 위치 핀
PEG_R = 0.9
PEG_L = 2.0
USB_W, USB_H = 12.5, 7.0  # 케이블 플러그 컷아웃

# 상판 좌표계(plate frame): 상판 윗면 z=0, 아래로 음수. 최종 좌표계로는 X축 TILT 회전 후 DZ 이동.
CASE_H = SW_DEPTH + WIRE_GAP                 # 상판 윗면 → 하판 윗면 (상판에 수직)
PLATE_BOT = -PLATE_T
PCB_TOP = PLATE_BOT - STANDOFF_H
assert CASE_H + PCB_TOP - PICO_T >= 2.0, "피코 뒷면 납땜 여유 부족"
S, C = math.sin(math.radians(TILT)), math.cos(math.radians(TILT))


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


def sq(cx, cy, ang, s):
    return affinity.rotate(box(cx - s / 2, cy - s / 2, cx + s / 2, cy + s / 2),
                           ang, origin=(cx, cy))


def ring(poly, nd=3):
    pts = list(poly.exterior.coords)[:-1]
    return "[" + ", ".join(f"({x:.{nd}f}, {y:.{nd}f})" for x, y in pts) + "]"


def bed_fit(poly):
    """출력판 위에서 0.5° 단위로 돌려 가장 큰 여유(mm)와 그 각도."""
    best = (-1e9, 0.0)
    for a2 in range(360):
        b = affinity.rotate(poly, a2 / 2).bounds
        w, h = b[2] - b[0], b[3] - b[1]
        m = max(min(BED[0] - w, BED[1] - h), min(BED[1] - w, BED[0] - h))
        best = max(best, (m, a2 / 2))
    return best


def build(half_gap, splay):
    keys = place(half_keys(), False, half_gap, splay) + place(half_keys(), True, half_gap, splay)
    # 중앙 키: 양쪽 마지막 엄지키 사이
    tl, tr = keys[N_HALF - 1], keys[2 * N_HALF - 1]
    keys.append((0.0, (tl[1] + tr[1]) / 2 - 2.0, 0.0))
    bodies = unary_union([sq(x, y, a, SW_BODY) for x, y, a in keys])
    # 피코: 가운데 위쪽 웨지(양 반쪽 안쪽 열 위의 삼각형 공간)에 세로로, 스위치 몸통에서 PICO_CLEAR 위.
    # 외곽은 피코 + 뒤쪽 벽을 포함하도록 볼록 껍질에 넣는다.
    y0 = min(y for _, y, _ in keys)
    while box(-PICO_W / 2, y0, PICO_W / 2, y0 + PICO_L).distance(bodies) < PICO_CLEAR             or box(-PICO_W / 2, y0, PICO_W / 2, y0 + PICO_L).intersects(bodies):
        y0 += 0.25
    pico = box(-PICO_W / 2, y0, PICO_W / 2, y0 + PICO_L)
    # 상판 좌표계에서 PCB 깊이의 수직 벽 두께 + 틸트 기울기 + 여유 1mm
    back = y0 + PICO_L + 1.0 + WALL / C - PCB_TOP * S / C - MARGIN
    bump = box(-PICO_W / 2 - 4, y0, PICO_W / 2 + 4, back)
    caps = unary_union([sq(x, y, a, U) for x, y, a in keys] + [bump])
    outline = caps.convex_hull.buffer(MARGIN - CORNER_R).buffer(CORNER_R, quad_segs=6).simplify(0.05)
    return keys, outline, pico, bodies


def solve(splay):
    """두 반쪽을 안쪽으로 최대한 당긴다(음수 간격 허용): 키캡이 겹치지 않는 최소 간격."""
    for half_gap in [h / 4 for h in range(-240, 120)]:
        keys, outline, pico, bodies = build(half_gap, splay)
        # 피코는 build()에서 웨지 위로 올리므로 키캡 비간섭만 본다
        left = unary_union([sq(x, y, a, 18.0) for x, y, a in keys[:N_HALF]])
        rest = unary_union([sq(x, y, a, 18.0) for x, y, a in keys[N_HALF:]])
        center = sq(*keys[-1], 18.0)
        right = unary_union([sq(x, y, a, 18.0) for x, y, a in keys[N_HALF:-1]])
        if left.intersects(rest) or right.intersects(center):
            continue
        return half_gap, keys, outline, pico, bodies
    raise SystemExit("간격을 찾지 못함")


# 출력판 여유가 가장 큰 스플레이 탐색 (SPLAY_MIN ~ SPLAY_MAX)
best = None
for splay in [SPLAY_MIN + i for i in range(0, int(SPLAY_MAX - SPLAY_MIN) + 1)]:
    half_gap, keys, outline, pico, bodies = solve(splay)
    fit, fit_angle = bed_fit(outline)
    if best is None or fit > best[0]:
        best = (fit, fit_angle, splay)
fit, fit_angle, splay = best
if fit < BED_MARGIN:
    raise SystemExit(f"출력판에 안 들어감: 최대 여유 {fit:.1f}mm @ 스플레이 {splay}°")
half_gap, keys, outline, pico, bodies = solve(splay)

holes14 = [sq(x, y, a, HOLE) for x, y, a in keys]
holes15 = [sq(x, y, a, POCKET) for x, y, a in keys]
minx, miny, maxx, maxy = outline.bounds

# 최종 좌표계 변환: z' = y·S + z·C + DZ, y' = y·C − z·S
# 상판 앞쪽 끝에서도 하판까지 수직 거리가 CASE_H/C 이상 되도록 DZ 결정
DZ = BOT_T + CASE_H / C - miny * S
Z_FRONT, Z_BACK = miny * S + DZ, maxy * S + DZ


def T(x, y, z):
    return x, y * C - z * S, y * S + z * C + DZ


xf = f"rot({TILT}, 0, 0) | move(0, 0, {DZ:.3f})"
proj = affinity.scale(outline, yfact=C, origin=(0, 0))       # 상판 윗면 외곽의 바닥 투영
cavity = proj.buffer(-WALL, join_style="mitre").simplify(0.05)

px0, py0, px1, py1 = pico.bounds
hole_y = [py1 - (PICO_L - PICO_HOLE_DY) / 2, py0 + (PICO_L - PICO_HOLE_DY) / 2]
pegs = [(sx * PICO_HOLE_DX / 2, hole_y[0]) for sx in (-1, 1)]
standoffs = [(sx * PICO_HOLE_DX / 2, hole_y[1]) for sx in (-1, 1)]

# 하판 보스: 최종 좌표계(수직)에서 배치. 스위치 몸통·피코는 투영해서 피한다.
keepout = affinity.scale(unary_union([bodies, pico.buffer(1.0)]), yfact=C, origin=(0, 0)).buffer(0.6)
boss_ring = proj.buffer(-(WALL + 0.6)).exterior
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
# 파일럿이 상판 윗면을 뚫지 않는지 확인 (보스 위치의 상판 밑면 높이)
for x, y in bxy:
    z_under = DZ + y * S / C - PLATE_T / C
    assert BOT_T + BOSS_PILOT_L / 2 < z_under, f"보스 파일럿이 너무 김 @({x:.0f},{y:.0f})"


def at(pts, z):
    return "[" + ", ".join(f"({p[0]:.2f}, {p[1]:.2f}, {z:.2f})" for p in pts) + "]"


big, zmax = 1000, Z_BACK + 20
lines = [
    "# 자동 생성: gen_housing.py — 직접 수정하지 말고 생성기 파라미터를 바꾸세요",
    'units("mm")',
    f"# 키 {len(keys)}개, 스플레이 ±{splay}°, 틸트 {TILT}°, 중앙 반간격 {half_gap}mm",
    f"# 하우징 외곽(출력 실치수) {maxx - minx:.1f} x {maxy - miny:.1f} mm → 출력판 {BED[0]:.0f}x{BED[1]:.0f}에 "
    f"{fit_angle}° 회전 시 여유 {fit:.1f}mm",
    f"# 높이: 앞 {Z_FRONT:.1f} / 뒤 {Z_BACK:.1f} mm (하판 포함, 키캡 제외)",
    f"def sqcut(pts, z0, z1) = extrude2d(pts, z0, z1) | {xf}",
    f"_proj = {ring(proj)}",
    f"_cavity = {ring(cavity)}",
    f"_above_top = box({big}, {big}, {big}, at=(0, 0, {big / 2})) | {xf}",
    f"_above_under = box({big}, {big}, {big}, at=(0, 0, {PLATE_BOT + big / 2})) | {xf}",
    f"_cav = extrude2d(_cavity, {BOT_T - 1}, {zmax:.1f}) | cut(_above_under)",
    f"housing = extrude2d(_proj, {BOT_T}, {zmax:.1f})",
    "  | cut(_cav)",
    # 수직 보스를 위까지 세운 뒤 상판 윗면 위를 한꺼번에 잘라 평평하게
    f"  | add(cyl({BOSS_R}, {zmax - BOT_T:.1f}, segs=32), at={at(bxy, (zmax + BOT_T) / 2)})",
    "  | cut(_above_top)",
    f"  | cut(cyl({BOSS_PILOT_R}, {BOSS_PILOT_L * 2}, segs=24), at={at(bxy, BOT_T)})",
    # 홀 49개를 한 번에 합쳐 자르면 큰 n-gon 윗면이 non-manifold가 되므로 하나씩 순차 컷
    *[f"  | cut(sqcut({ring(h)}, {-LIP_T - 1}, 1))" for h in holes14],
    *[f"  | cut(sqcut({ring(h)}, {PLATE_BOT - 1}, {-LIP_T}))" for h in holes15],
    # 피코: 반대쪽 끝은 M2 나사 스탠드오프, USB 쪽은 숄더 + 위치 핀 (상판에 수직)
    f"  | add(cyl({STANDOFF_R}, {STANDOFF_H + 0.5}, segs=32, at={at(standoffs, PLATE_BOT - STANDOFF_H / 2 + 0.25)}) | {xf})",
    f"  | cut(cyl({BOSS_PILOT_R}, {2 * (STANDOFF_H + 1.5):.1f}, segs=24, at={at(standoffs, PCB_TOP)}) | {xf})",
    f"  | add(cyl({PEG_SHOULDER_R}, {STANDOFF_H + 0.5}, segs=24, at={at(pegs, PLATE_BOT - STANDOFF_H / 2 + 0.25)}) | {xf})",
    f"  | add(cyl({PEG_R}, {PEG_L + 0.2}, segs=24, at={at(pegs, PCB_TOP - PEG_L / 2 + 0.1)}) | {xf})",
    # USB 컷아웃 (뒤쪽 벽 관통, 커넥터 중심 = PCB 윗면 + 1.6)
    f"  | cut(box({USB_W}, {WALL * 8}, {USB_H}, at=(0, {maxy:.2f}, {PCB_TOP + 1.6:.2f})) | {xf})",
    '  | mat("pla_white", color=(0.92, 0.92, 0.90), roughness=0.6)',
    # 하판: 관통 구멍 + 바닥면 카운터싱크
    f"bottom = extrude2d(_proj, 0, {BOT_T})",
    f"  | cut(cyl({SCREW_R}, 10, segs=24), at={at(bxy, 0)})",
    f"  | cut(cone({CSK_R + 0.3}, {SCREW_R - 0.3}, {CSK_R - SCREW_R + 0.6:.2f}, segs=24), at={at(bxy, (CSK_R - SCREW_R + 0.6) / 2 - 0.3)})",
    '  | mat("pla_grey", color=(0.35, 0.36, 0.38), roughness=0.7)',
    # 확인용 Pico 더미 (출력 대상 아님)
    f"pico_ref = box({PICO_W}, {PICO_L}, {PICO_T}, at=(0, {(py0 + py1) / 2:.2f}, {PCB_TOP - PICO_T / 2:.2f}))",
    f"  | cut(cyl(1.05, 4, segs=24), at={at(pegs + standoffs, PCB_TOP - PICO_T / 2)})",
    f"  | add(box(8, 5.5, 2.8, at=(0, {py1 - 2.75 + 1.3:.2f}, {PCB_TOP + 1.4:.2f})))",
    f"  | {xf}",
    '  | mat("pico_green", color=(0.1, 0.45, 0.2))',
    "clearance(housing, pico_ref)",
    "clearance(bottom, pico_ref)",
    "clearance(housing, bottom)",
]
Path(__file__).with_name("case.sculta").write_text("\n".join(lines) + "\n", encoding="utf-8")
print(f"splay={splay} half_gap={half_gap} keys={len(keys)} bosses={len(bosses)} "
      f"outline={maxx - minx:.1f}x{maxy - miny:.1f} bed_fit={fit:.1f}mm@{fit_angle}deg "
      f"height front={Z_FRONT:.1f} back={Z_BACK:.1f} pico_gap={pico.distance(bodies):.2f}")
