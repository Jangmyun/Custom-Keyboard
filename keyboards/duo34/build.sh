#!/usr/bin/env bash
# duo34 전체 재생성: PCB → 검증 → 회로도 → ERC/DRC(회로도 패리티 포함) → 거버 zip → 렌더 → 케이스
set -euo pipefail
cd "$(dirname "$0")"
KP="C:/Program Files/KiCad/10.0/bin/python.exe"
K="C:/Program Files/KiCad/10.0/bin/kicad-cli.exe"

"$KP" gen_pcb.py > run.log 2>&1 && tail -1 run.log
"$KP" check_pcb.py | tail -1
"$KP" gen_sch.py
"$K" sch erc --severity-error --severity-warning --exit-code-violations -o erc.rpt duo34.kicad_sch | tail -1
"$K" pcb drc --schematic-parity --severity-error --severity-warning --exit-code-violations -o drc.rpt duo34.kicad_pcb | tail -1
"$K" sch export pdf -o duo34_schematic.pdf duo34.kicad_sch > /dev/null

rm -rf gerber && mkdir gerber
"$K" pcb export gerbers --layers F.Cu,B.Cu,F.Silkscreen,B.Silkscreen,F.Mask,B.Mask,Edge.Cuts -o gerber/ duo34.kicad_pcb > /dev/null
"$K" pcb export drill --format excellon --excellon-separate-th -o gerber/ duo34.kicad_pcb > /dev/null
rm -f duo34_jlcpcb_gerber.zip
(cd gerber && powershell -NoProfile -Command "Compress-Archive -Path * -DestinationPath ../duo34_jlcpcb_gerber.zip -Force")

"$K" pcb render --side top -w 1400 -h 1200 --background opaque -o render_top.png duo34.kicad_pcb > /dev/null
"$K" pcb render --side bottom -w 1400 -h 1200 --background opaque -o render_bottom.png duo34.kicad_pcb > /dev/null
"$K" pcb render --side top --quality high --rotate '-40,0,20' --zoom 0.85 -w 1600 -h 1200 --background opaque -o render_iso.png duo34.kicad_pcb > /dev/null

uv run --with shapely --with numpy --with trimesh --with manifold3d python gen_case.py
B="C:/Program Files/Blender Foundation/Blender 5.3/blender.exe"
[ -x "$B" ] && "$B" -b -P render_case.py 2>/dev/null | grep -q rendered && echo "case renders ok"
PYTHONUTF8=1 uv run --with keymap-drawer keymap parse -c 10 -z zmk-config/config/duo34.keymap -o keymap.yaml
sed -i 's/^layout: {zmk_keyboard: duo34}/layout: {ortho_layout: {split: true, rows: 3, columns: 5, thumbs: 2}}/' keymap.yaml
PYTHONUTF8=1 uv run --with keymap-drawer keymap draw keymap.yaml -o keymap.svg
echo "build ok"
