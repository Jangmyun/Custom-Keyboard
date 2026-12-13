"""회귀 검사: examples/duo34.toml 로 만든 PCB가 keyboards/duo34/duo34.kicad_pcb 와 같은 배치·넷인지.

비교: 풋프린트(참조번호·라이브러리 ID·위치·각도·면), 패드별 넷, 보드 외곽 크기. 배선(트랙·비아·GND 면)은 원본에만 있으므로 제외.
실행: "C:/Program Files/KiCad/10.0/bin/python.exe" regress_duo34.py   (splitgen.py examples/duo34.toml 다음)
"""
import sys
from pathlib import Path

import pcbnew

HERE = Path(__file__).parent
ORIG = HERE.parents[1] / "keyboards" / "duo34" / "duo34.kicad_pcb"
GEN = HERE / "examples" / "build" / "duo34" / "duo34.kicad_pcb"


def summary(path):
    b = pcbnew.LoadBoard(str(path))
    fps = {}
    for f in b.GetFootprints():
        pos = f.GetPosition()
        pads = sorted((p.GetNumber(), round(pcbnew.ToMM(p.GetPosition().x), 3), round(pcbnew.ToMM(p.GetPosition().y), 3),
                       p.GetNetname()) for p in f.Pads())
        fps[f.GetReference()] = dict(
            fpid=f"{f.GetFPID().GetLibNickname().wx_str()}:{f.GetFPID().GetLibItemName().wx_str()}",
            pos=(round(pcbnew.ToMM(pos.x), 3), round(pcbnew.ToMM(pos.y), 3)),
            rot=round(f.GetOrientation().Normalize180().AsDegrees(), 3) % 360, back=f.IsFlipped(), pads=pads)
    bb = b.GetBoardEdgesBoundingBox()
    return fps, (round(pcbnew.ToMM(bb.GetWidth()), 2), round(pcbnew.ToMM(bb.GetHeight()), 2))


a, sa = summary(ORIG)
g, sg = summary(GEN)
diffs = []
for ref in sorted(set(a) | set(g)):
    if ref not in a or ref not in g:
        diffs.append(f"{ref}: {'생성본에 없음' if ref in a else '원본에 없음'}")
        continue
    for k in ("fpid", "pos", "rot", "back", "pads"):
        if a[ref][k] != g[ref][k]:
            diffs.append(f"{ref} {k}: 원본 {a[ref][k]} / 생성 {g[ref][k]}")
if sa != sg:
    diffs.append(f"외곽 원본 {sa} / 생성 {sg}")
print(f"풋프린트 {len(a)} / {len(g)}, 패드 {sum(len(v['pads']) for v in a.values())}, 외곽 {sa}")
print("SAME" if not diffs else "DIFF\n  " + "\n  ".join(diffs[:40]))
sys.exit(1 if diffs else 0)
