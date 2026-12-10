"""Orca Echo 풍 49키 유니바디 스플릿 로우프로파일 케이스 → Sculta-Pipe 스크립트 생성기.

- housing: 상판 + 벽 일체형. 스위치 아래 깊이(핀 + 배선 여유)만큼만 높이를 둔다.
- bottom:  평판 하판. 벽 안쪽 보스에 M2 접시머리 나사로 고정.
- Pi Pico: 가운데 웨지, 상판 밑면에 부품면을 위로 매단다(스위치 깊이 안에 수납).
  양 반쪽 간격(HALF_GAP)은 피코 + 여유가 스위치 몸통과 겹치지 않는 최소값으로 자동 탐색.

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
SPLAY = 15.0              # 한쪽 회전각 (좌우 합 30°)
STAGGER = [0.0, 0.0, 5.0, 9.0, 5.0, 2.5]   # 바깥 새끼(0) → 안쪽 검지(5)

# ---- 스위치 / 상판 ----
HOLE = 14.0               # MX 스위치 컷아웃
POCKET = 15.0             # 스위치 클립 여유 (상판 밑면 포켓)
SW_BODY = 15.6            # 상판 아래 스위치 몸통 + 다이오드 다리 여유 (간섭 검사용)
PLATE_T = 3.0             # 상판 두께
LIP_T = 1.5               # MX 클립이 걸리는 두께
SW_DEPTH = 8.3            # 상판 윗면 → MX 핀 끝
WIRE_GAP = 1.7            # 핀 끝 → 하판 (다이오드/전선)

# ---- 케이스 ----
MARGIN = 6.0              # 키캡 외곽 → 케이스 외곽
CORNER_R = 5.0
WALL = 2.0
BOT_T = 2.0               # 하판 두께
BOSS_R = 2.6              # 하판 고정 보스
BOSS_PILOT_R = 0.8        # M2 셀프태핑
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

CASE_H = SW_DEPTH + WIRE_GAP                 # 하우징 높이 (하판 윗면 → 상판 윗면)
Z_TOP = BOT_T + CASE_H
PLATE_BOT = Z_TOP - PLATE_T
PCB_TOP = PLATE_BOT - STANDOFF_H
assert PCB_TOP - PICO_T - BOT_T >= 2.0, "피코 뒷면 납땜 여유 부족"


def half_keys():
    """왼손 기준 (x, y, rot) 리스트. x는 바깥→안쪽 증가, 안쪽 열 중심이 x=0."""
    keys = []
    for c in range(6):
        x = (c - 5) * U
        for r in range(3):                      # 상/중/하 3행
            keys.append((x, -r * U + STAGGER[c], 0.0))
    for c in (0, 1):                            # 새끼 아래 보조키 2개
        keys.append(((c - 5) * U, -3 * U + STAGGER[c], 0.0))
    # 엄지 4키: 검지 열 아래에서 안쪽으로 부채꼴
    ty = -3 * U - 4.0
    for dx, dy, a in [(-2.75, 2.5, 0), (-1.66, 0.8, -8),
                      (-0.57, -2.4, -16), (0.5, -6.8, -24)]:
        keys.append((dx * U, ty + dy, a))
    return keys                                 # 24키


def place(keys, mirror, half_gap):
    out = []
    for x, y, a in keys:
        x = x - half_gap - U / 2                # 안쪽 열 중심을 중앙에서 띄움
        # 안쪽-위 꼭짓점 기준 회전 → 위쪽이 모이고 아래가 벌어지는 앨리스형
        px, py = -half_gap, U / 2 + 9.0
        th = math.radians(-SPLAY)
        dx, dy = x - px, y - py
        rx = px + dx * math.cos(th) - dy * math.sin(th)
        ry = py + dx * math.sin(th) + dy * math.cos(th)
        ang = a - SPLAY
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


def build(half_gap):
    keys = place(half_keys(), False, half_gap) + place(half_keys(), True, half_gap)
    # 중앙 키(49번째): 양쪽 마지막 엄지키 사이, 피코 아래
    tl, tr = keys[23], keys[47]
    keys.append((0.0, (tl[1] + tr[1]) / 2 - 2.0, 0.0))
    caps = unary_union([sq(x, y, a, U) for x, y, a in keys])
    outline = caps.convex_hull.buffer(MARGIN - CORNER_R).buffer(CORNER_R, quad_segs=6).simplify(0.05)
    # 피코: 뒤쪽 벽 중앙, USB 끝이 벽 안쪽면에서 0.3mm
    back_in = outline.bounds[3] - WALL
    y1 = back_in - 0.3
    pico = box(-PICO_W / 2, y1 - PICO_L, PICO_W / 2, y1)
    bodies = unary_union([sq(x, y, a, SW_BODY) for x, y, a in keys])
    return keys, outline, pico, bodies


# 피코가 들어가는 최소 간격 탐색
for half_gap in [h / 4 for h in range(0, 120)]:
    keys, outline, pico, bodies = build(half_gap)
    if pico.distance(bodies) >= PICO_CLEAR:
        break
else:
    raise SystemExit("피코 자리를 찾지 못함")

cavity = outline.buffer(-WALL, join_style="mitre").simplify(0.05)
holes14 = [sq(x, y, a, HOLE) for x, y, a in keys]
holes15 = [sq(x, y, a, POCKET) for x, y, a in keys]
minx, miny, maxx, maxy = outline.bounds
px0, py0, px1, py1 = pico.bounds

hole_y = [py1 - (PICO_L - PICO_HOLE_DY) / 2, py0 + (PICO_L - PICO_HOLE_DY) / 2]
pegs = [(sx * PICO_HOLE_DX / 2, hole_y[0]) for sx in (-1, 1)]
standoffs = [(sx * PICO_HOLE_DX / 2, hole_y[1]) for sx in (-1, 1)]

# 하판 보스: 벽에 반쯤 묻히게 외곽에서 (WALL + 0.6) 안쪽 링을 따라, 스위치 몸통·피코와 떨어진 곳만
keepout = unary_union([bodies, pico.buffer(1.0)])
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


def at(pts, z):
    return "[" + ", ".join(f"({p[0]:.2f}, {p[1]:.2f}, {z:.2f})" for p in pts) + "]"


bxy = [(p.x, p.y) for p in bosses]
lines = [
    "# 자동 생성: gen_housing.py — 직접 수정하지 말고 생성기 파라미터를 바꾸세요",
    'units("mm")',
    f"# 키 {len(keys)}개, 스플레이 ±{SPLAY}°, 중앙 반간격 {half_gap}mm, "
    f"외곽 {maxx - minx:.1f} x {maxy - miny:.1f} x {Z_TOP:.1f} mm",
    "def sqcut(pts, z0, z1) = extrude2d(pts, z0, z1)",
    f"_outline = {ring(outline)}",
    f"_cavity = {ring(cavity)}",
    # 홀 49개를 한 번에 합쳐 자르면 큰 n-gon 윗면이 non-manifold가 되므로 하나씩 순차 컷
    f"housing = extrude2d(_outline, {BOT_T}, {Z_TOP:.2f})",
    f"  | cut(extrude2d(_cavity, {BOT_T - 1}, {PLATE_BOT:.2f}))",
    *[f"  | cut(sqcut({ring(h)}, {Z_TOP - LIP_T - 1:.2f}, {Z_TOP + 1:.2f}))" for h in holes14],
    *[f"  | cut(sqcut({ring(h)}, {PLATE_BOT - 1:.2f}, {Z_TOP - LIP_T:.2f}))" for h in holes15],
    # 하판 고정 보스 (상판 밑면 → 하판 윗면, M2 파일럿)
    f"  | add(cyl({BOSS_R}, {CASE_H - PLATE_T + 0.5:.2f}, segs=32), at={at(bxy, BOT_T + (CASE_H - PLATE_T + 0.5) / 2)})",
    f"  | cut(cyl({BOSS_PILOT_R}, 12, segs=24), at={at(bxy, BOT_T)})",
    # 피코: 반대쪽 끝은 M2 나사 스탠드오프, USB 쪽은 숄더 + 위치 핀
    f"  | add(cyl({STANDOFF_R}, {STANDOFF_H + 0.5}, segs=32), at={at(standoffs, PLATE_BOT - STANDOFF_H / 2 + 0.25)})",
    f"  | cut(cyl({BOSS_PILOT_R}, {2 * (STANDOFF_H + 1.5):.1f}, segs=24), at={at(standoffs, PCB_TOP)})",
    f"  | add(cyl({PEG_SHOULDER_R}, {STANDOFF_H + 0.5}, segs=24), at={at(pegs, PLATE_BOT - STANDOFF_H / 2 + 0.25)})",
    f"  | add(cyl({PEG_R}, {PEG_L + 0.2}, segs=24), at={at(pegs, PCB_TOP - PEG_L / 2 + 0.1)})",
    # USB 컷아웃 (뒤쪽 벽 관통, 커넥터 중심 = PCB 윗면 + 1.6)
    f"  | cut(box({USB_W}, {WALL * 4}, {USB_H}), at=(0, {maxy:.2f}, {PCB_TOP + 1.6:.2f}))",
    '  | mat("pla_white", color=(0.92, 0.92, 0.90), roughness=0.6)',
    # 하판: 관통 구멍 + 바닥면 카운터싱크
    f"bottom = extrude2d(_outline, 0, {BOT_T})",
    f"  | cut(cyl({SCREW_R}, 10, segs=24), at={at(bxy, 0)})",
    f"  | cut(cone({CSK_R + 0.3}, {SCREW_R - 0.3}, {CSK_R - SCREW_R + 0.6:.2f}, segs=24), at={at(bxy, (CSK_R - SCREW_R + 0.6) / 2 - 0.3)})",
    '  | mat("pla_grey", color=(0.35, 0.36, 0.38), roughness=0.7)',
    # 확인용 Pico 더미 (출력 대상 아님)
    f"pico_ref = box({PICO_W}, {PICO_L}, {PICO_T}, at=(0, {(py0 + py1) / 2:.2f}, {PCB_TOP - PICO_T / 2:.2f}))",
    f"  | cut(cyl(1.05, 4, segs=24), at={at(pegs + standoffs, PCB_TOP - PICO_T / 2)})",
    f"  | add(box(8, 5.5, 2.8, at=(0, {py1 - 2.75 + 1.3:.2f}, {PCB_TOP + 1.4:.2f})))",
    '  | mat("pico_green", color=(0.1, 0.45, 0.2))',
    "clearance(housing, pico_ref)",
    "clearance(bottom, pico_ref)",
    "clearance(housing, bottom)",
]
Path(__file__).with_name("case.sculta").write_text("\n".join(lines) + "\n", encoding="utf-8")
print(f"half_gap={half_gap} keys={len(keys)} bosses={len(bosses)} "
      f"size={maxx - minx:.1f}x{maxy - miny:.1f}x{Z_TOP:.1f} pico_gap={pico.distance(bodies):.2f}")
