"""duo34 3D 프린팅 케이스: 하판 트레이 + (선택) 스위치 보강판. 왼손/오른손(거울상) 각각.

- 트레이: 바닥 2.0 mm, PCB 밑 공간 8.5 mm(두께 4 mm 배터리 위로 스위치 핀이 지나갈 수 있게), 벽은 PCB 윗면 높이까지.
  M2 장착 구멍 5곳에 받침 기둥(Ø5, 자가 탭 구멍 Ø1.7). USB 쪽 벽은 플러그가 닿지 않게 낮춘다.
  밑면에 고무발 홈(Ø13.3 × 0.8) 4개.
- 보강판: 1.5 mm, 윗면 = PCB 윗면 + 5.0 mm (MX 규격). 14 mm 사각 구멍. 스위치가 붙잡으므로 나사 없음.
  MCU · 리셋 · 전원 스위치 구역은 비우고, 나사 자리엔 드라이버 구멍.
- 오른손은 같은 PCB를 뒤집으므로 모든 부품이 x 거울상.

실행: uv run --with shapely --with numpy --with trimesh --with manifold3d python gen_case.py
입력: pinmap.json (gen_pcb.py 가 기록한 외곽·구멍·부품 위치)
"""
import json
from pathlib import Path

import numpy as np
import trimesh
from shapely.affinity import scale
from shapely.geometry import Point, Polygon, box
from shapely.ops import unary_union

HERE = Path(__file__).parent
L = json.loads((HERE / "pinmap.json").read_text(encoding="utf-8"))

FLOOR, CAVITY, PCB_T = 2.0, 8.5, 1.6     # 공간 8.5 = 배터리 4 + 스위치 핀 3.5 + 여유
GAP, WALL = 0.4, 2.0
PCB_Z0 = FLOOR + CAVITY                 # PCB 밑면
PCB_Z1 = PCB_Z0 + PCB_T                 # PCB 윗면 = 벽 높이
PLATE_T, PLATE_TOP = 1.5, PCB_Z1 + 5.0
CUT = 14.0
STANDOFF_R, PILOT_R = 2.5, 0.85
FOOT_R, FOOT_D = 6.65, 0.8
U = 19.05

pcb = Polygon(L["outline"]).buffer(0)
keys = [tuple(k["pos"]) for k in L["keys"]]
holes = [tuple(h) for h in L["holes"]]
mcx, mcy, mlen, mw = L["mcu"]


def prism(poly, z0, z1):
    """shapely 다각형(구멍 포함 가능) → z0..z1 기둥 메쉬."""
    polys = poly.geoms if poly.geom_type == "MultiPolygon" else [poly]
    parts = [trimesh.creation.extrude_polygon(p, z1 - z0) for p in polys if p.area > 1e-6]
    m = trimesh.util.concatenate(parts)
    m.apply_translation([0, 0, z0])
    return m


def mirror(m):
    m = m.copy()
    m.apply_transform(np.diag([-1, 1, 1, 1]))     # trimesh가 반사 변환 시 면 방향을 뒤집어 준다
    return m


# ---------------- 트레이
outer = pcb.buffer(GAP + WALL, join_style="round")
inner = pcb.buffer(GAP, join_style="round")
tray = prism(outer, 0, FLOOR)
wall = prism(outer.difference(inner), FLOOR - 0.01, PCB_Z1)
# USB 쪽(외곽 -x 끝, MCU 중심 높이 ±7) 벽을 PCB 밑면 높이까지 낮춤
usb_notch = prism(box(mcx - mlen / 2 - GAP - WALL - 1, mcy - 7, mcx - mlen / 2 + 1, mcy + 7), PCB_Z0, PCB_Z1 + 1)
wall = wall.difference(usb_notch)
posts = [prism(Point(h).buffer(STANDOFF_R, 48), FLOOR - 0.01, PCB_Z0) for h in holes]
tray = trimesh.boolean.union([tray, wall] + posts)
pilots = [prism(Point(h).buffer(PILOT_R, 32), PCB_Z0 - 6.0, PCB_Z0 + 1) for h in holes]
tray = tray.difference(trimesh.util.concatenate(pilots))

# 고무발: 바깥 모서리 근처, 안쪽으로 들인 링 위에서 목표점에 가장 가까운 곳
ring = pcb.buffer(-(FOOT_R + 1.5)).exterior
minx, miny, maxx, maxy = pcb.bounds
targets = [(minx, miny), (maxx, miny), (minx, maxy), (maxx, maxy)]
feet = [ring.interpolate(ring.project(Point(t))) for t in targets]
foot_cut = trimesh.util.concatenate([prism(f.buffer(FOOT_R, 48), -1, FOOT_D) for f in feet])
tray = tray.difference(foot_cut)

# ---------------- 보강판
plate_area = unary_union([box(x - U / 2 - 0.5, y - U / 2 - 0.5, x + U / 2 + 0.5, y + U / 2 + 0.5) for x, y in keys])
plate_area = plate_area.intersection(pcb.buffer(-0.3))
plate_area = plate_area.difference(box(minx - 5, mcy - mw / 2 - 0.8, 47.0, maxy + 5))   # MCU·리셋·전원 구역 비움
cuts = [box(x - CUT / 2, y - CUT / 2, x + CUT / 2, y + CUT / 2) for x, y in keys]
cuts += [Point(h).buffer(2.4, 32) for h in holes]                                      # 나사 드라이버 구멍
plate_poly = plate_area.difference(unary_union(cuts))
plate = prism(plate_poly, PLATE_TOP - PLATE_T, PLATE_TOP)

# ---------------- 출력
out = {}
for side in ("left", "right"):
    t = tray if side == "left" else mirror(tray)
    p = plate if side == "left" else mirror(plate)
    for name, m in (("tray", t), ("plate", p)):
        assert m.is_watertight, f"{name}_{side} 비수밀"
        f = HERE / f"case_{name}_{side}.stl"
        mm = m.copy()
        mm.apply_translation([0, 0, -mm.bounds[0][2]])      # 출력판 위에 놓기
        mm.export(f)
        out[f.name] = [round(v, 1) for v in (mm.extents)] + [round(mm.volume / 1000, 1)]

# PCB 모형(미리보기용)
pcb_m = prism(pcb, PCB_Z0, PCB_Z1)
pcb_m.export(HERE / "preview_pcb_left.stl")
plate_pos = plate.copy()
plate_pos.export(HERE / "preview_plate_left.stl")
for k, v in out.items():
    print(f"{k}: {v[0]} x {v[1]} x {v[2]} mm, {v[3]} cm3")
print("feet", [(round(f.x, 1), round(f.y, 1)) for f in feet])
