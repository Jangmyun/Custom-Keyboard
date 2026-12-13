"""JLCPCB 조립(SMT)용 BOM·CPL CSV. SMD 패드가 있는 부품만 (스루홀·핫스왑 소켓·모듈은 손납땜).

BOM: Comment, Designator, Footprint, LCSC — 같은 값·풋프린트끼리 묶음. LCSC 부품 번호는 비워 둔다 (직접 골라 채움).
CPL: Designator, Mid X, Mid Y, Layer, Rotation — 부품 중심(mm, KiCad 원점 기준), 뒷면은 Bottom.
JLCPCB 는 회전 기준이 부품마다 달라 업로드 화면에서 미리보기로 확인해야 한다.
"""
import csv

import pcbnew


def write(pcb_path, out_dir, name):
    b = pcbnew.LoadBoard(str(pcb_path))
    rows, groups = [], {}
    for f in b.GetFootprints():
        fp = f.GetFPID().GetLibItemName().wx_str()
        smd = [p for p in f.Pads() if p.GetAttribute() == pcbnew.PAD_ATTRIB_SMD and p.GetNumber()]
        if not smd or f.IsExcludedFromBOM() or fp.startswith("SolderJumper"):
            continue          # 스루홀만 있는 부품·BOM 제외·솔더 점퍼(부품 아님)는 뺀다. 핫스왑 소켓은 JLC 조립 가능이라 포함
        groups.setdefault((f.GetValue(), fp), []).append(f.GetReference())
        pos = f.GetPosition()
        rows.append([f.GetReference(), f"{pcbnew.ToMM(pos.x):.3f}mm", f"{-pcbnew.ToMM(pos.y):.3f}mm",
                     "Bottom" if f.IsFlipped() else "Top", f"{f.GetOrientationDegrees() % 360:.1f}"])
    with open(out_dir / f"{name}_bom.csv", "w", newline="", encoding="utf-8") as fh:
        w = csv.writer(fh)
        w.writerow(["Comment", "Designator", "Footprint", "LCSC"])
        for (val, fp), refs in sorted(groups.items()):
            w.writerow([val, ",".join(sorted(refs, key=lambda r: (len(r), r))), fp, ""])
    with open(out_dir / f"{name}_cpl.csv", "w", newline="", encoding="utf-8") as fh:
        w = csv.writer(fh)
        w.writerow(["Designator", "Mid X", "Mid Y", "Layer", "Rotation"])
        w.writerows(sorted(rows, key=lambda r: (len(r[0]), r[0])))
    return len(groups), len(rows)
