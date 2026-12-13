"""케이스 미리보기 렌더 (Blender 백그라운드). gen_case.py 가 만든 preview_*.stl (왼손 조립 상태)을 읽는다.

실행: "C:/Program Files/Blender Foundation/Blender 5.3/blender.exe" -b -P render_case.py
출력: case_preview.png (조립), case_preview_bottom.png (밑면 소켓 노출), case_preview_open.png (덮개 들어올림)
"""
import math
from pathlib import Path

import bpy
from mathutils import Vector

HERE = Path(bpy.data.filepath).parent if bpy.data.filepath else Path(__file__).parent
COLORS = {
    "tray": (0.55, 0.58, 0.62, 1), "lid": (0.85, 0.82, 0.75, 1), "plate": (0.35, 0.42, 0.6, 1),
    "pcb": (0.12, 0.35, 0.18, 1), "sockets": (0.05, 0.05, 0.05, 1), "switches": (0.1, 0.1, 0.1, 1),
    "keycaps": (0.93, 0.92, 0.88, 1), "mcu": (0.08, 0.08, 0.1, 1), "battery": (0.75, 0.6, 0.2, 1),
    "parts": (0.9, 0.9, 0.9, 1),
}

bpy.ops.wm.read_factory_settings(use_empty=True)
scene = bpy.context.scene
objs = {}
for name, col in COLORS.items():
    bpy.ops.wm.stl_import(filepath=str(HERE / f"preview_{name}.stl"))
    o = bpy.context.selected_objects[0]
    o.name = name
    m = bpy.data.materials.new(name)
    m.diffuse_color = col
    o.data.materials.append(m)
    objs[name] = o

scene.render.engine = "BLENDER_WORKBENCH"
sh = scene.display.shading
sh.light = "STUDIO"
sh.color_type = "MATERIAL"
sh.show_shadows = True
sh.show_cavity = True
sh.cavity_type = "BOTH"
scene.render.resolution_x, scene.render.resolution_y = 1800, 1200
scene.render.film_transparent = False
scene.world = bpy.data.worlds.new("w")
scene.display.shading.background_type = "VIEWPORT"

cam_data = bpy.data.cameras.new("cam")
cam_data.type = "ORTHO"
cam = bpy.data.objects.new("cam", cam_data)
scene.collection.objects.link(cam)
scene.camera = cam
center = Vector((38.0, -37.0, 6.0))


def shot(fname, direction, scale=150, hide=(), offset=None):
    for n, o in objs.items():
        o.hide_render = n in hide
    if offset:
        for n, d in offset.items():
            objs[n].location = Vector(d)
    d = Vector(direction).normalized()
    cam.location = center + d * 300
    cam.rotation_euler = (center - cam.location).to_track_quat("-Z", "Y").to_euler()
    cam_data.ortho_scale = scale
    scene.render.filepath = str(HERE / fname)
    bpy.ops.render.render(write_still=True)
    for o in objs.values():
        o.location = (0, 0, 0)


shot("case_preview.png", (-0.55, -0.75, 0.75))
shot("case_preview_bottom.png", (-0.45, -0.6, -0.8), hide=("plate",))
shot("case_preview_open.png", (-0.55, -0.75, 0.75), scale=110, hide=("keycaps", "switches", "plate"),
     offset={"lid": (0, 0, 22), "battery": (0, 0, 22)})
print("rendered")
