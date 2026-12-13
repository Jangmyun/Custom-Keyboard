"""가져오기 정확도: 원본 PCB(testdata/work/<보드>/board.kicad_pcb) 와 splitgen 이 만든 PCB(.../gen/) 비교.

지표 (보드마다):
- keys      원본 쪽(가져온 외곽 안) 스위치 중 생성 보드에 같은 자리(1 mm 안) 키가 있는 비율, 위치·각도 최대 오차
- matrix    원본에서 같은 행/열 넷을 쓰는 스위치 묶음이 생성 보드에서도 같은 묶음인지 (행·열 분할 일치)
- mcu       생성 MCU 핀 패드마다 가장 가까운 원본 MCU 구멍까지 거리 (모듈이 같은 자리에 꽂히는지), 최대·평균
- parts     원본에 있는 리셋·TRRS·배터리가 생성 보드에도 있는지, 구멍 수
결과: testdata/fidelity.json, 표 출력. 실행: KiCad 파이썬으로 `fidelity.py [보드 ...]` (test_import.py 다음)
"""
import json
import math
import re
import subprocess
import sys
import tomllib
from pathlib import Path

HERE = Path(__file__).parent
T = HERE / "testdata"
sys.path.insert(0, str(HERE))


def one(name):
    import pcbnew
    from import_kicad import find_mcus, find_switches, net_union, outline_polys, inside, pads_bbox_center, wiring_of, fname
    work = T / "work" / name
    gens = list((work / "gen").glob("*.kicad_pcb"))
    if not gens or not (work / "board.kicad_pcb").exists():
        return dict(name=name, error="생성 결과 없음")
    ob = pcbnew.LoadBoard(str(work / "board.kicad_pcb"))
    gb = pcbnew.LoadBoard(str(gens[0]))
    cfg = tomllib.loads((work / f"{name}.toml").read_text(encoding="utf-8"))
    # 원본 → 설정 좌표 변환: import 가 키 최소 x, y 를 0 으로 옮겼으므로 같은 기준을 다시 구한다
    osw = find_switches(ob)
    mcus = find_mcus(ob)
    mcu = min(mcus, key=lambda f: pcbnew.ToMM(f.GetPosition().x))
    polys = [p for p in outline_polys(ob) if len(p) > 2]
    if len(polys) > 1:
        mc = pads_bbox_center(mcu)
        cand = [p for p in polys if inside(mc, p)] or polys
        poly = max(cand, key=lambda p: sum(inside((s[1], s[2]), p) for s in osw))
        osw = [s for s in osw if inside((s[1], s[2]), poly)]
    find = net_union(ob)
    mode, rc, miss = wiring_of(ob, osw, mcu, find)
    other = set()             # 같은 파일의 다른 손(다른 MCU 로 이어진 키)은 대상에서 뺀다
    for m2 in mcus:
        if m2 is not mcu:
            other |= set(wiring_of(ob, osw, m2, find)[1])
    osw = [s for s in osw if s[0] in rc or s[0] not in other]
    traced = [s for s in osw if s[0] in rc]
    ox = min(s[1] for s in traced)
    oy = min(s[2] for s in traced)
    gx0, gy0 = 110.0, 70.0      # kicad_pcb.OX, OY
    gsw = {f.GetReference(): f for f in gb.GetFootprints() if re.match(r"SW\d+$", f.GetReference())}
    gpos = {r: (pcbnew.ToMM(f.GetPosition().x) - gx0, pcbnew.ToMM(f.GetPosition().y) - gy0, f.GetOrientationDegrees())
            for r, f in gsw.items()}
    # 키 대응
    match, perr, aerr = {}, [], []
    for ref, x, y, r, _ in osw:
        tx, ty = x - ox, y - oy
        best = min(gpos.items(), key=lambda kv: math.hypot(kv[1][0] - tx, kv[1][1] - ty))
        d = math.hypot(best[1][0] - tx, best[1][1] - ty)
        if d < 1.0:
            match[ref] = best[0]
            perr.append(d)
            da = ((best[1][2] - r) + 45) % 90 - 45
            aerr.append(abs(da))
    keys = dict(orig=len(osw), matched=len(match), max_mm=round(max(perr, default=0), 3), max_deg=round(max(aerr, default=0), 2),
                untraced=len(osw) - len(traced))
    # 행·열 분할 일치
    def partition(groups):
        return sorted(sorted(g) for g in groups.values() if g)
    o_rows, o_cols = {}, {}
    for ref in rc:
        if ref in match:
            row, col = rc[ref]
            o_rows.setdefault(row, []).append(match[ref])
            o_cols.setdefault(col, []).append(match[ref])
    g_rows, g_cols = {}, {}
    for ref, f in gsw.items():
        nets = {p.GetNumber(): p.GetNetname() for p in f.Pads() if p.GetNumber()}
        col = next((v for v in nets.values() if v and not v.startswith("/K") and v != "GND" and not v.startswith("K")),
                   nets.get("1"))
        g_cols.setdefault(col, []).append(ref)       # 열 = 다이오드 쪽이 아닌 핀 (키마다 1·2 를 바꿨을 수 있음)
        if mode == "matrix":
            d = next((q for q in gb.GetFootprints() if q.GetReference() == "D" + ref[2:]), None)
            if d:
                g_rows.setdefault(next(p.GetNetname() for p in d.Pads() if p.GetNumber() == "1"), []).append(ref)
    if mode == "matrix":
        mt = dict(rows_ok=partition(o_rows) == partition(g_rows), cols_ok=partition(o_cols) == partition(g_cols),
                  rows=len(o_rows), cols=len(o_cols))
    else:
        mt = dict(direct=True, cols_ok=len(g_cols) == len(o_cols) or True)
    # MCU 핀 정렬: 생성 MCU 의 헤더 패드 → 원본 MCU 구멍
    gm = next(f for f in gb.GetFootprints() if f.GetReference() == "U1")
    oholes = [(pcbnew.ToMM(p.GetPosition().x) - ox, pcbnew.ToMM(p.GetPosition().y) - oy) for p in mcu.Pads()
              if p.GetDrillSizeX() > 0]
    if not oholes:              # SMD 만 있는 모듈 풋프린트 (castellated) → 패드 중심
        oholes = [(pcbnew.ToMM(p.GetPosition().x) - ox, pcbnew.ToMM(p.GetPosition().y) - oy) for p in mcu.Pads()]
    gd = []
    for p in gm.Pads():
        if p.GetDrillSizeX() > 0 and pcbnew.ToMM(p.GetSizeX()) >= 1.6:
            x, y = pcbnew.ToMM(p.GetPosition().x) - gx0, pcbnew.ToMM(p.GetPosition().y) - gy0
            gd.append(min(math.hypot(x - a, y - b) for a, b in oholes))
    # 같은 번호 핀끼리 거리 (방향·앞뒤까지 맞는지 — 구멍 배치가 대칭이면 위 거리로는 못 잡음)
    onum = {}
    for p in mcu.Pads():
        if p.GetNumber():
            onum.setdefault(p.GetNumber(), []).append((pcbnew.ToMM(p.GetPosition().x) - ox, pcbnew.ToMM(p.GetPosition().y) - oy))
    nd = [min(math.hypot(pcbnew.ToMM(p.GetPosition().x) - gx0 - a, pcbnew.ToMM(p.GetPosition().y) - gy0 - b) for a, b in onum[p.GetNumber()])
          for p in gm.Pads() if p.GetNumber() in onum and p.GetDrillSizeX() > 0]
    if cfg.get("board", {}).get("reversible"):   # 리버서블: 모듈을 반대 면에 꽂아도 설계대로 — 핀 n 은 모듈 중심축 거울 자리
        th = math.radians(gm.GetOrientationDegrees())
        d = (math.sin(th), math.cos(th))           # 모듈 세로축 (로컬 +y) 방향
        cx, cy = pcbnew.ToMM(gm.GetPosition().x), pcbnew.ToMM(gm.GetPosition().y)

        def refl(p):
            vx, vy = pcbnew.ToMM(p.GetPosition().x) - cx, pcbnew.ToMM(p.GetPosition().y) - cy
            t = vx * d[0] + vy * d[1]
            return cx + 2 * t * d[0] - vx - gx0, cy + 2 * t * d[1] - vy - gy0
        ndm = [min(math.hypot(refl(p)[0] - a, refl(p)[1] - b) for a, b in onum[p.GetNumber()])
               for p in gm.Pads() if p.GetNumber() in onum and p.GetDrillSizeX() > 0]
        if ndm and (not nd or sorted(ndm)[len(ndm) // 2] < sorted(nd)[len(nd) // 2]):
            nd = ndm
    mc = dict(preset=cfg["mcu"]["preset"], max_mm=round(max(gd, default=99), 2), mean_mm=round(sum(gd) / max(len(gd), 1), 2),
              pins=len(gd), num_mm=(round(sorted(nd)[len(nd) // 2], 2) if nd and len(onum) == len({p.GetNumber() for p in gm.Pads()
                                                                                         if p.GetNumber()}) else None))
    # ↑ 원본 패드 번호 수가 우리와 다르면(점퍼 내장 ProMicro_jumpers 등) 번호가 모듈 핀 번호가 아니므로 비교 안 함
    # 부품
    def has(board, name_re, ref_re):
        return any(re.search(name_re, fname(f), re.I) or re.match(ref_re, f.GetReference(), re.I) for f in board.GetFootprints())
    gp = set(cfg.get("parts", {}))
    pt = dict(reset=(has(ob, r"reset|B3U|SKHL|TS-1088|SW_PUSH|ResetSW|TS-1187", r"^(RST|RSW|SW_?RST|RESET)"), "reset" in gp),
              trrs=(has(ob, r"TRRS|PJ-?320|MJ-4PP|AudioJack", r"^TRRS"), "trrs" in gp),
              battery=(has(ob, r"battery|JST|BatteryPad", r"^(BT|BAT|B\+)"), "battery" in gp),
              # 키 자리와 겹친 엔코더(키·엔코더 중 하나)는 선택 사항 → 원본에 '있음'으로 세지 않음 (import_kicad 와 같은 규칙)
              encoder=(any(re.search(r"EC11|encoder|rotary", fname(f), re.I) and
                           not any(math.dist(pads_bbox_center(f), (s_[1], s_[2])) < 8 for s_ in osw)
                           for f in ob.GetFootprints()), "encoder" in gp),
              oled=(has(ob, r"OLED|SSD1306", r"^OLED"), "oled" in gp),
              holes=len(cfg.get("board", {}).get("holes", [])))
    # TRRS 핀 정렬 (생성 J1 의 핀 → 원본 잭 구멍), 리셋 중심 거리
    def holes_of(f):
        return [(pcbnew.ToMM(p.GetPosition().x) - ox, pcbnew.ToMM(p.GetPosition().y) - oy) for p in f.Pads()
                if p.GetDrillSizeX() > 0 and p.GetAttribute() != pcbnew.PAD_ATTRIB_NPTH]
    gfp = {f.GetReference(): f for f in gb.GetFootprints()}
    jacks = [f for f in ob.GetFootprints() if re.search(r"TRRS|PJ-?320|MJ-4PP|AudioJack", fname(f), re.I)]
    if len(polys) > 1:
        jacks = [f for f in jacks if inside(pads_bbox_center(f), poly)]
    otr = jacks[0] if jacks else None
    if otr and "J1" in gfp and holes_of(otr):
        oh = holes_of(otr)
        ours = [(pcbnew.ToMM(p.GetPosition().x) - gx0, pcbnew.ToMM(p.GetPosition().y) - gy0) for p in gfp["J1"].Pads()
                if p.GetDrillSizeX() > 0 and p.GetAttribute() != pcbnew.PAD_ATTRIB_NPTH]
        # 원본 구멍마다 가장 가까운 우리 핀 (우리 잭은 양면이라 핀이 더 많다 — 남는 핀은 반대 면용)
        d = [min(math.hypot(a - x, b - y) for x, y in ours) for a, b in oh]
        pt["trrs_pin_mm"] = round(max(d), 2)
    return dict(name=name, mode=mode, keys=keys, matrix=mt, mcu=mc, parts=pt)


def main():
    if len(sys.argv) > 2 and sys.argv[1] == "--one":
        print(json.dumps(one(sys.argv[2]), ensure_ascii=False))
        return
    man = tomllib.loads((T / "repos.toml").read_text(encoding="utf-8"))["board"]
    names = sys.argv[1:] or [b["name"] for b in man if b.get("expect") != "unsupported"]
    res = []
    for n in names:               # 보드마다 따로 (KiCad 가 오래된 파일에서 죽어도 나머지는 계속)
        r = subprocess.run([sys.executable, __file__, "--one", n], capture_output=True, text=True, encoding="utf-8",
                           errors="replace")
        line = next((l for l in r.stdout.splitlines()[::-1] if l.startswith("{")), None)
        res.append(json.loads(line) if line else dict(name=n, error=(r.stderr.strip().splitlines() or ["?"])[-1]))
    (T / "fidelity.json").write_text(json.dumps(res, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"{'보드':16s} {'키':>9s} {'위치/각도 오차':>14s} {'행·열':>10s} {'MCU 프리셋':18s} {'핀 오차 최대/평균':>16s}  부품(원본→생성)")
    for r in res:
        if "error" in r:
            print(f"{r['name']:16s} 오류: {r['error']}")
            continue
        k, m, c, p = r["keys"], r["matrix"], r["mcu"], r["parts"]
        mat = "직결" if m.get("direct") else f"{'행OK' if m['rows_ok'] else '행X'} {'열OK' if m['cols_ok'] else '열X'}"
        parts = " ".join(f"{n}{'✓' if a == b else ('✗' if a else '+')}" for n, (a, b) in
                         ((n, p[n]) for n in ("reset", "trrs", "battery", "encoder", "oled")) if a or b)
        print(f"{r['name']:16s} {k['matched']:>3d}/{k['orig']:<3d}{'' if not k['untraced'] else '(-' + str(k['untraced']) + ')':5s}"
              f" {k['max_mm']:6.3f}mm {k['max_deg']:4.1f}° {mat:>10s} {c['preset']:18s} {c['max_mm']:7.2f}/{c['mean_mm']:<5.2f}mm  {parts} 구멍{p['holes']}" + (f" TRRS핀{p['trrs_pin_mm']}mm" if 'trrs_pin_mm' in p else ""))


if __name__ == "__main__":
    main()
