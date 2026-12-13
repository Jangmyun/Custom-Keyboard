"""duo34 3D 프린팅 케이스 (v2, 핫스왑 저상형): 하판 트레이 + MCU 덮개 + 스위치 보강판. 왼손/오른손(거울상).

- 트레이: 바닥 2.4 mm 위에 PCB를 바로 올린다. 핫스왑 소켓(PCB 밑으로 약 2.0 mm)·스위치 가운데 기둥 자리는
  바닥을 뚫어 소켓이 바닥 안에 들어가게 했다 → 소켓 밑면은 케이스 밑면보다 0.4 mm 위 (책상에 닿지 않음).
  고무발(Ø12.7 × 3 mm 범폰, 홈 0.6 mm)을 붙이면 책상에서 소켓까지 약 2.8 mm.
  THT 핀(MCU·리셋·JST·전원 스위치) 밑은 바닥에 1.2 mm 홈 (핀 꼬리는 1.0 mm 이하로 자른다). PCB는 바닥 밑에서 M2 × 6 접시머리 나사 + 위에서 M2 너트.
- MCU 덮개: MCU를 완전히 덮고 그 위에 배터리(402030, 4 × 20 × 30 mm)를 덮개 천장에 붙여 넣는다.
  USB 쪽 끝에 플러그 구멍, 안쪽 벽에 배터리 선 홈. 리셋 버튼·전원 스위치·JST 소켓은 덮개 밖에 노출.
  트레이 바깥쪽 기둥 3개에 M2 × 6 접시머리 나사로 고정.
- 보강판: 1.5 mm, 윗면 = PCB 윗면 + 5.0 mm. 핫스왑이라 사용 권장.
- 좌표: pinmap.json 은 KiCad 좌표(y 아래)라 메쉬는 y를 뒤집어 실제 모양(위에서 본 왼손)으로 만든다.
  오른손은 같은 PCB를 뒤집으므로 x 거울상.

실행: uv run --with shapely --with numpy --with trimesh --with manifold3d python gen_case.py
입력: pinmap.json (gen_pcb.py 가 기록한 외곽·구멍·부품 위치)
"""
import json
from pathlib import Path

import numpy as np
import trimesh
from shapely.geometry import LineString, Point, Polygon, box
from shapely.ops import unary_union

HERE = Path(__file__).parent
L = json.loads((HERE / "pinmap.json").read_text(encoding="utf-8"))

# ---------------------------------------------------------------- 치수 (mm)
SOCKET_H = 2.0                          # Kailh MX 소켓이 PCB 밑으로 나오는 높이 (kiswitch 모델 기준)
SOCKET_LIFT = 0.4                       # 소켓 밑면 ~ 케이스 밑면 (요청: 0.5 이하, 책상에 닿지 않게)
FLOOR = SOCKET_H + SOCKET_LIFT          # 2.4
PCB_T = 1.6
ZB, ZT = FLOOR, FLOOR + PCB_T           # PCB 밑면 / 윗면
GAP, WALL = 0.4, 2.0
TRENCH = 1.2                            # THT 핀 꼬리 홈 깊이 (핀은 1.0 mm 이하로 자른다). 고무발 홈과 0.6 mm 남음
FOOT_R, FOOT_D, FOOT_H = 6.65, 0.6, 3.0  # Ø13.3 홈 0.6 mm, 범폰 높이 3 mm
PLATE_T, PLATE_TOP = 1.5, ZT + 5.0
CUT = 14.0
U = 19.05

# MCU 덮개 (KiCad 좌표, y 아래)
MCX, MCY, MLEN, MW = L["mcu"]
LID_H = 12.7                            # PCB 윗면 위 높이: 헤더 2.5 + MCU 1.1 + USB-C 3.2 + 배터리 4.0 + 여유 0.4 + 천장 1.5
LID_TOP_T = 1.5
LID_OUT = (-17.6, 54.6, 23.6, 80.8)     # 바깥 (x0, y0, x1, y1)
LID_IN = (-12.8, 55.4, 22.3, 75.9)      # 안쪽: MCU 33 × 18 + USB 돌출, 배터리 20 × 30
LID_POSTS = [(-15.1, 55.6), (-15.1, 73.4), (19.0, 78.2)]
POST_R, PILOT_R = 2.1, 0.85
USB_Y = (MCY - 6.5, MCY + 6.5)          # USB-C 플러그 몸통(최대 약 12.5 × 7 mm)이 들어가는 구멍
USB_Z = (ZT + 1.3, ZT + 9.3)
WIRE_Y = (64.0, 67.0)                   # 배터리 선 홈 (리셋과 전원 스위치 사이로 JST까지)

pcb = Polygon(L["outline"]).buffer(0)
keys = [tuple(k["pos"]) for k in L["keys"]]
holes = [tuple(h) for h in L["holes"]]


def prism(poly, z0, z1):
    """shapely 다각형(구멍 포함 가능) → z0..z1 기둥 메쉬."""
    polys = poly.geoms if poly.geom_type in ("MultiPolygon", "GeometryCollection") else [poly]
    parts = [trimesh.creation.extrude_polygon(p, z1 - z0) for p in polys if p.geom_type == "Polygon" and p.area > 1e-6]
    m = trimesh.util.concatenate(parts)
    m.apply_translation([0, 0, z0])
    return m


def reflect(m, axis):
    m = m.copy()
    d = [1, 1, 1, 1]
    d[axis] = -1
    m.apply_transform(np.diag(d))     # trimesh가 반사 변환 시 면 방향을 뒤집어 준다
    return m


def cone(r0, r1, z0, z1, x, y):
    c = trimesh.creation.cylinder(radius=1, height=1, sections=48)
    v = c.vertices.copy()
    t = v[:, 2] + 0.5
    v[:, :2] *= (r0 + (r1 - r0) * t)[:, None]
    v[:, 2] = z0 + (z1 - z0) * t
    c.vertices = v
    c.apply_translation([x, y, 0])
    return c


# ---------------------------------------------------------------- 소켓 창 (왼손: 스위치 F, 소켓 B)
SOCKET_BODY = [(-6.0, -0.8), (-2.3, -0.8), (-0.3, -2.8), (4.8, -2.8), (4.8, -6.8), (-4.0, -6.8), (-6.0, -4.8)]
SOCKET_PADS = [(-7.085, -2.54), (5.95, -5.08)]           # 소켓 다리 + 납땜


def key_window(x, y):
    parts = [Polygon([(x + a, y + b) for a, b in SOCKET_BODY])]
    parts += [box(x + px - 1.6, y + py - 1.5, x + px + 1.6, y + py + 1.5) for px, py in SOCKET_PADS]
    parts += [Point(x, y).buffer(2.0, 32), Point(x - 5.08, y).buffer(0.9, 24), Point(x + 5.08, y).buffer(0.9, 24)]
    return unary_union(parts).buffer(0.5, join_style="round")


windows = unary_union([key_window(x, y) for x, y in keys])
assert windows.within(pcb.buffer(-0.5)), "소켓 창이 PCB 밖으로 나감"

# THT 핀 꼬리 홈 (PCB 밑)
mcu_rows = [MCY - 7.62, MCY + 7.62]
trench = [box(MCX - 13.97 - 1.4, yy - 1.4, MCX + 13.97 + 1.4, yy + 1.4) for yy in mcu_rows]
rx, ry = L["rst"]
trench += [Point(rx + dx, ry + dy).buffer(1.6, 24) for dx in (0, 6.5) for dy in (0, 4.5)]
jx, jy = L["jst"]
trench += [box(jx - 1.6, jy - 1.6, jx + 2.0 + 1.6, jy + 1.6)]
px, py = L["pwr"]
trench += [box(px - 4.4, py - 1.3, px + 4.4, py + 1.3)]
trench = unary_union(trench)
assert not trench.intersects(windows)

# ---------------------------------------------------------------- 트레이
lid_box = box(*LID_OUT)
posts = [Point(p).buffer(POST_R, 48) for p in LID_POSTS]
outer = unary_union([pcb.buffer(GAP + WALL, join_style="round"), lid_box] + posts).buffer(0.8).buffer(-0.8)
inner = pcb.buffer(GAP, join_style="round")

tray = prism(outer, 0, FLOOR)
wall = prism(outer.difference(inner), FLOOR - 0.01, ZT)
tray = trimesh.boolean.union([tray, wall])
cuts = [prism(windows, -1, FLOOR + 1), prism(trench, FLOOR - TRENCH, FLOOR + 1)]
for hx, hy in holes:                                   # PCB 나사: 밑에서 접시머리
    cuts.append(prism(Point(hx, hy).buffer(1.15, 32), -1, FLOOR + 1))
    cuts.append(cone(2.05, 1.05, -0.01, 1.0, hx, hy))
for p in LID_POSTS:                                    # 덮개 나사 자가 탭 구멍
    cuts.append(prism(Point(p).buffer(PILOT_R, 32), 0.4, ZT + 1))

# 고무발: 소켓 창·나사 구멍을 피한 자리 중 네 모서리에 가까운 곳. 창이 촘촘한 모서리는 발 원이 케이스 밖으로
# 조금 나가도 되게 하고, 그만큼 외곽을 부풀린다 (나간 넓이 + 모서리까지 거리 최소).
avoid = unary_union([windows.buffer(0.8)] + [Point(h).buffer(3.0) for h in holes]
                    + [Point(p).buffer(1.6) for p in LID_POSTS])
base = outer.buffer(-0.6)
minx, miny, maxx, maxy = pcb.bounds
feet = []
for cx, cy in [(minx, miny), (maxx, miny), (minx, maxy), (maxx, maxy)]:
    best = None
    for fx in np.arange(cx - 6, cx + 30, 0.5) if cx == minx else np.arange(cx - 30, cx + 6, 0.5):
        for fy in np.arange(cy - 6, cy + 30, 0.5) if cy == miny else np.arange(cy - 30, cy + 6, 0.5):
            d = Point(fx, fy).buffer(FOOT_R + 0.4, 32)
            if d.intersects(avoid) or not Point(fx, fy).within(pcb.buffer(6)):
                continue
            score = d.difference(base).area * 3 + np.hypot(fx - cx, fy - cy)
            if best is None or score < best[0]:
                best = (score, Point(fx, fy))
    feet.append(best[1])

lobes = [f.buffer(FOOT_R + 1.4, 64) for f in feet]
outer = unary_union([outer] + lobes).buffer(1.0).buffer(-1.0)
tray = trimesh.boolean.union([prism(outer, 0, FLOOR), prism(outer.difference(inner), FLOOR - 0.01, ZT)])
cuts += [prism(f.buffer(FOOT_R, 64), -1, FOOT_D) for f in feet]
tray = tray.difference(trimesh.util.concatenate(cuts))

# ---------------------------------------------------------------- MCU 덮개
lid_poly = outer.intersection(lid_box)
lid = prism(lid_poly, ZT, ZT + LID_H)
lcut = [prism(box(*LID_IN), ZT - 1, ZT + LID_H - LID_TOP_T),
        prism(box(LID_OUT[0] - 1, USB_Y[0], LID_IN[0] + 0.5, USB_Y[1]), USB_Z[0], USB_Z[1]),
        prism(box(LID_IN[2] - 0.5, WIRE_Y[0], LID_OUT[2] + 1, WIRE_Y[1]), ZT - 1, ZT + 3.0)]
for p in LID_POSTS:      # 나사: 위에서 Ø4.0 카운터보어 → 바닥 1.5 mm 남기고 Ø2.3 관통
    lcut.append(prism(Point(p).buffer(1.15, 32), ZT - 1, ZT + LID_H + 1))
    lcut.append(prism(Point(p).buffer(2.0, 48), ZT + 1.5, ZT + LID_H + 1))
lid_posts = [prism(Point(p).buffer(POST_R + 0.6, 48).intersection(lid_poly), ZT, ZT + LID_H) for p in LID_POSTS]
lid = trimesh.boolean.union([lid] + lid_posts).difference(trimesh.util.concatenate(lcut))

# ---------------------------------------------------------------- 보강판
plate_area = unary_union([box(x - U / 2 - 0.5, y - U / 2 - 0.5, x + U / 2 + 0.5, y + U / 2 + 0.5) for x, y in keys])
plate_area = plate_area.intersection(pcb.buffer(-0.3))
plate_area = plate_area.difference(box(minx - 5, LID_OUT[1] - 0.2, 47.0, maxy + 5))   # 덮개·리셋·전원 구역 비움
plate_poly = plate_area.difference(unary_union([box(x - CUT / 2, y - CUT / 2, x + CUT / 2, y + CUT / 2) for x, y in keys]))
plate = prism(plate_poly, PLATE_TOP - PLATE_T, PLATE_TOP)

# ---------------------------------------------------------------- 출력 (KiCad y 아래 → 실제 모양으로 y 반전)
parts = {"tray": tray, "lid": lid, "plate": plate}
world = {k: reflect(m, 1) for k, m in parts.items()}
out = {}
for side in ("left", "right"):
    for name, m in world.items():
        mm = m if side == "left" else reflect(m, 0)
        assert mm.is_watertight, f"{name}_{side} 비수밀"
        mm = mm.copy()
        if name == "lid":                                    # 덮개는 윗면을 바닥에 놓고 출력
            mm = reflect(mm, 2)
        mm.apply_translation([0, 0, -mm.bounds[0][2]])
        f = HERE / f"case_{name}_{side}.stl"
        mm.export(f)
        out[f.name] = [round(v, 1) for v in mm.extents] + [round(mm.volume / 1000, 1)]
for k, v in out.items():
    print(f"{k}: {v[0]} x {v[1]} x {v[2]} mm, {v[3]} cm3")
print("feet", [(round(f.x, 1), round(f.y, 1)) for f in feet])
total = ZT + LID_H
print(f"높이: 케이스 {total:.1f} mm (덮개 윗면), PCB 윗면 {ZT:.1f}, 키캡 윗면 약 {ZT + 19.6:.1f}, "
      f"고무발 포함 +{FOOT_H - FOOT_D:.1f}, 소켓-책상 {SOCKET_LIFT + FOOT_H - FOOT_D:.1f} mm")

# ---------------------------------------------------------------- 미리보기용 조립 메쉬 (preview_*.stl, 왼손) → render_case.py (Blender)
def frustum(x, y, z0, z1, a0, a1):
    m = trimesh.creation.box((1, 1, 1))
    v = m.vertices.copy()
    t = v[:, 2] + 0.5
    v[:, :2] *= (a0 + (a1 - a0) * t)[:, None]
    v[:, 2] = z0 + (z1 - z0) * t
    m.vertices = v
    m.apply_translation([x, y, 0])
    return m


rx_, ry_ = L["rst"]
asm = {
    "pcb": prism(pcb, ZB, ZT),
    "sockets": prism(unary_union([Polygon([(x + a, y + b) for a, b in SOCKET_BODY]) for x, y in keys]), ZB - SOCKET_H, ZB),
    "switches": trimesh.util.concatenate([frustum(x, y, ZT, ZT + 11.6, 15.6, 11.0) for x, y in keys]),
    "keycaps": trimesh.util.concatenate([frustum(x, y, ZT + 12.0, ZT + 19.4, 18.0, 12.7) for x, y in keys]),
    "mcu": prism(box(MCX - 16.5, MCY - 9, MCX + 15.0, MCY + 9), ZT + 2.5, ZT + 3.6),
    "battery": prism(box(LID_IN[0] + 0.5, LID_IN[1] + 0.2, LID_IN[0] + 30.5, LID_IN[1] + 20.2), ZT + 6.9, ZT + 10.9),
    "parts": trimesh.util.concatenate([prism(box(rx_ - 0.25, ry_ - 1.0, rx_ + 6.75, ry_ + 5.5), ZT, ZT + 5.0),
                                       prism(box(px - 4.3, py - 2.0, px + 4.3, py + 2.0), ZT, ZT + 3.5),
                                       prism(box(px - 0.75, py - 0.8, px + 0.75, py + 0.8), ZT + 3.5, ZT + 6.0),
                                       prism(box(jx - 2.0, jy - 2.4, jx + 4.0, jy + 2.4), ZT, ZT + 6.0)]),
}
asm = {**{k: reflect(m, 1) for k, m in asm.items()}, **world}
for k, m in asm.items():
    m.export(HERE / f"preview_{k}.stl")
print("preview_*.stl", len(asm))
