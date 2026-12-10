"""스위치·키캡 실물 모델을 키 자리마다 배치해 하우징/하판/피코/서로 간 충돌을 검사한다.

- 모델: models/mx_switch_raw.stl (Cherry MX, ScottoKeebs MX_CAD.step 변환),
        models/keycap_1u_raw.stl (ScottoKeebs 1u CAD 키캡, 18.05 × 18.05 × 7 mm 상자형 외곽)
  배치 기준은 KiCad 풋프린트 CAD_MX_1.00u 와 같다 (스위치 플랜지 밑면 = 상판 윗면, 키캡 y축 180° + z 11.9).
- 키캡은 안 눌림 / 끝까지 눌림(4.0 mm) 두 상태를 본다.
- 스위치 ↔ 하우징은 원래 맞닿는 부품이므로(플랜지가 상판 위, 몸통이 구멍 안) 표면 점의
  하우징 침투 깊이로 판정한다. 나머지는 최소 거리(FCL)로 판정한다.

사용: uv run --with trimesh --with numpy --with scipy --with networkx --with python-fcl --with rtree python check_collision.py
"""
import json
from pathlib import Path

import numpy as np
import trimesh
from trimesh.collision import CollisionManager

HERE = Path(__file__).parent
MODELS = HERE.parent / "v4-concave" / "models"   # 스위치·키캡 모델은 v4와 공유
TRAVEL = 4.0
PEN_TOL = 0.2             # 스위치 ↔ 하우징 허용 침투 (구멍 공차 · 모델 공차)

poses = json.loads((HERE / "poses.json").read_text(encoding="utf-8"))
frames = [np.array(k["frame"]) for k in poses["keys"]]
regions = [k["region"] for k in poses["keys"]]
N = len(frames)

sw = trimesh.load(MODELS / "mx_switch_raw.stl")
plate_z = poses["plate_z_in_switch_model"]
sw.apply_translation([0, 0, -plate_z])
cap = trimesh.load(MODELS / "keycap_1u_raw.stl")
cap.apply_transform(trimesh.transformations.rotation_matrix(np.pi, [0, 1, 0]))
cap.apply_translation([0, 0, 11.9 - (plate_z - 5.1)])
cap_dn = cap.copy()
cap_dn.apply_translation([0, 0, -TRAVEL])

housing = trimesh.load(HERE / "housing.stl")
bottom = trimesh.load(HERE / "bottom.stl")
pc = poses["pico"]
pico = trimesh.creation.box(extents=[21.0, pc["y1"] - pc["y0"], 1.0])
pico.apply_translation([0, (pc["y0"] + pc["y1"]) / 2, pc["pcb_top"] - 0.5])
assert housing.is_watertight, "housing.stl 비수밀"


def key_name(i):
    return f"{regions[i]}#{i}"


def placed(mesh, f):
    m = mesh.copy()
    m.apply_transform(f)
    return m


report = {"switch_housing": [], "case": [], "pairs": []}

# 1) 스위치 ↔ 하우징: 스위치 표면 점의 하우징 내부 침투 깊이
rng = np.random.default_rng(0)
pts_local, _ = trimesh.sample.sample_surface_even(sw, 6000, seed=0)
pts_local = np.vstack([pts_local, sw.vertices[rng.choice(len(sw.vertices), 3000, replace=False)]])
pq = trimesh.proximity.ProximityQuery(housing)
worst_pen = 0.0
for i, f in enumerate(frames):
    p = pts_local @ f[:3, :3].T + f[:3, 3]
    inside = housing.contains(p)
    if not inside.any():
        continue
    d = pq.signed_distance(p[inside])           # 양수 = 내부 깊이
    dmax = float(d.max())
    worst_pen = max(worst_pen, dmax)
    if dmax > PEN_TOL:
        q = p[inside][int(d.argmax())]
        report["switch_housing"].append((key_name(i), round(dmax, 2), np.round(q, 1).tolist()))

# 2) 케이스 부품(하우징·하판·피코) ↔ 키캡(위/아래), 스위치 ↔ 하판·피코
case = CollisionManager()
case.add_object("housing", housing)
case.add_object("bottom", bottom)
case.add_object("pico", pico)
low = CollisionManager()
low.add_object("bottom", bottom)
low.add_object("pico", pico)
mins = {"cap_up-case": 1e9, "cap_down-case": 1e9, "switch-bottom/pico": 1e9}
for i, f in enumerate(frames):
    for tag, mesh, mgr in (("cap_up-case", cap, case), ("cap_down-case", cap_dn, case),
                           ("switch-bottom/pico", sw, low)):
        m = placed(mesh, f)
        hit, names = mgr.in_collision_single(m, return_names=True)
        if hit:
            report["case"].append((key_name(i), tag, sorted(names)))
            mins[tag] = min(mins[tag], 0.0)
        else:
            mins[tag] = min(mins[tag], mgr.min_distance_single(m))

# 3) 키 사이: 키캡(위/위, 아래/위), 키캡 ↔ 이웃 스위치, 스위치 ↔ 스위치
caps_up = [placed(cap, f) for f in frames]
caps_dn = [placed(cap_dn, f) for f in frames]
sws = [placed(sw, f) for f in frames]
pair_min = {"cap_up-cap_up": 1e9, "cap_down-cap_up": 1e9, "cap-switch": 1e9, "switch-switch": 1e9}
centers = np.array([f[:3, 3] for f in frames])
for i in range(N):
    for j in range(N):
        if i == j or np.linalg.norm(centers[i] - centers[j]) > 40:
            continue
        tests = [("cap_down-cap_up", caps_dn[i], caps_up[j]), ("cap-switch", caps_dn[i], sws[j])]
        if i < j:
            tests += [("cap_up-cap_up", caps_up[i], caps_up[j]), ("switch-switch", sws[i], sws[j])]
        for tag, a, b in tests:
            m = CollisionManager()
            m.add_object("b", b)
            if m.in_collision_single(a):
                report["pairs"].append((tag, key_name(i), key_name(j)))
                pair_min[tag] = min(pair_min[tag], 0.0)
            else:
                pair_min[tag] = min(pair_min[tag], m.min_distance_single(a))

ok = not (report["switch_housing"] or report["case"] or report["pairs"])
lines = [f"keys={N}  result={'PASS' if ok else 'FAIL'}",
         f"switch->housing max penetration {worst_pen:.2f} mm (tolerance {PEN_TOL})"]
lines += [f"min distance {k}: {v:.2f} mm" for k, v in {**mins, **pair_min}.items()]
lines += [f"  switch-housing {r}" for r in report["switch_housing"]]
lines += [f"  case {r}" for r in report["case"]]
lines += [f"  pair {r}" for r in report["pairs"]]
out = "\n".join(lines)
print(out)
(HERE / "collision_report.txt").write_text(out + "\n", encoding="utf-8")
