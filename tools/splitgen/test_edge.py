"""엣지 케이스 시험: 흔치 않은 설정에서 죽거나 잘못 만들지 않는지. 각 경우 = (이름, 설정 dict, 기대)
기대 = "PASS" (생성·전기 검사·ERC·DRC·패리티 통과) 또는 오류 메시지에 들어 있어야 할 글자 (친절한 거부).

실행: "C:/Program Files/KiCad/10.0/bin/python.exe" test_edge.py [이름 ...]
"""
import tomlw
import copy
import shutil
import subprocess
import zlib
import sys
import tomllib
from pathlib import Path

HERE = Path(__file__).parent
PY = sys.executable
OUT = HERE / "examples" / "build" / "edge"
sys.path.insert(0, str(HERE))
BASE = tomllib.loads((HERE / "examples" / "split36_matrix.toml").read_text(encoding="utf-8"))


tv = tomlw.value


def to_toml(cfg):
    out = [f"{k} = {tv(v)}" for k, v in cfg.items() if not isinstance(v, (dict, list)) or (isinstance(v, list) and v and not isinstance(v[0], dict))]
    for k, v in cfg.items():
        if isinstance(v, dict):
            out += ["", f"[{k}]"] + [f"{kk} = {tv(vv)}" for kk, vv in v.items()]
    for k, v in cfg.items():
        if isinstance(v, list) and v and isinstance(v[0], dict):
            for it in v:
                out += ["", f"[[{k}]]"] + [f"{kk} = {tv(vv)}" for kk, vv in it.items()]
    return "\n".join(out) + "\n"


def base(**over):
    c = copy.deepcopy(BASE)
    c.pop("silk", None)
    for path, v in over.items():
        d = c
        ks = path.split("__")
        for k in ks[:-1]:
            d = d.setdefault(k, {})
        if v is None:
            d.pop(ks[-1], None)
        else:
            d[ks[-1]] = v
    return c


def kle_cfg(name):
    """examples/<name>.json (KLE) → kle.py 로 바꾼 설정 dict (전부, 키 18개 넘으면 매트릭스)."""
    import json
    import kle
    text, _ = kle.convert(json.loads((HERE / "examples" / f"{name}.json").read_text(encoding="utf-8")), "kle", "supermini_nrf52840",
                          19.05, True, 18)
    return tomllib.loads(text)


def outline_size(cfg, **over):
    """키캡 외곽(board.outline_boxes 없이)·플레이트 크기 (mm). over = base() 와 같은 '__' 경로 바꿈."""
    import kicad_pcb
    import model
    import plate
    c = copy.deepcopy(cfg)
    for path, v in dict(board__outline_boxes=[], **over).items():
        d = c
        ks = path.split("__")
        for k in ks[:-1]:
            d = d.setdefault(k, {})
        d[ks[-1]] = v
    m = model.build(c)
    bb = kicad_pcb.outline_of(m).BBox()
    import pcbnew
    tmp = OUT / "_size"
    tmp.mkdir(parents=True, exist_ok=True)
    _, psize, _, _ = plate.write(m, tmp)
    return (pcbnew.ToMM(bb.GetWidth()), pcbnew.ToMM(bb.GetHeight())), psize


def near(a, b, tol=0.05):
    return all(abs(x - y) <= tol for x, y in zip(a, b))


# 크기 검사: 이름 → (설정 → 오류 글자 또는 None). 외곽 = 키캡 합집합 + outline_round [4, 3] (둘레 1 mm), 플레이트 = 여백 0.5 mm
def chk_kle_mixed(cfg):
    ks = cfg["layout"]["keys"]
    got = sorted((k.get("w", 1.0), k.get("h", 1.0)) for k in ks if (k.get("w", 1.0), k.get("h", 1.0)) != (1.0, 1.0))
    want = sorted([(1.5, 1.0), (1.75, 1.0), (1.0, 2.0), (2.0, 1.0)] + [(1.25, 1.0)] * 4)
    if got != want:
        return f"키 크기 {got} ≠ {want}"
    (bw, bh), (pw, ph) = outline_size(cfg)
    if not near((bw, bh), (6.75 * 19.05 + 2, 4 * 19.05 + 2)) or not near((pw, ph), (6.75 * 19.05 + 1, 4 * 19.05 + 1)):
        return f"외곽 {bw:.2f}×{bh:.2f}, 플레이트 {pw:.2f}×{ph:.2f} (6.75u × 4u 이어야)"
    return None


def chk_choc_unit(cfg):
    (bw, bh), (pw, ph) = outline_size(cfg, layout__thumbs=[])      # 본체 5열 × 3행만, 엇갈림 0 ~ 7 mm
    if not near((bw, bh), (5 * 18 + 2, 3 * 17 + 7 + 2)) or not near((pw, ph), (5 * 18 + 1, 3 * 17 + 7 + 1)):
        return f"Choc 외곽 {bw:.2f}×{bh:.2f}, 플레이트 {pw:.2f}×{ph:.2f} (간격 18 × 17 이어야)"
    return None


WIDE = [[-10.5, 54.0, 40.0, 73.5], [-60.0, 0.0, -9.0, 120.0], [85.0, 0.0, 125.0, 60.0]]
GEOM = {"KLE_넓은키_1.25u줄_2u_세로2u": chk_kle_mixed, "Choc_간격_기본": chk_choc_unit}


def wide_keys(rows):
    """넓은 키 배치: rows = [[(가운데 u, w, h, 열), ...] 행마다] → layout.keys (가운데 y = 행 + 0.5u, h 가 2 면 아래 행까지)."""
    u = 19.05
    keys = []
    for r, row in enumerate(rows):
        for cx, w, h, col in row:
            k = {"x": round((cx - 0.5) * u, 3), "y": round((r + h / 2 - 0.5) * u, 3), "row": r, "col": col}
            k.update({a: v for a, v in (("w", w), ("h", h)) if v != 1})
            keys.append(k)
    return {"unit": u, "keys": keys}


# 2u / 2.25u / 1.75u / 세로 2u (6열 위아래 두 칸) — 스탭 구멍이 이웃 키·다이오드와 안 겹치는지
STAB_A = wide_keys([[(0.5, 1, 1, 0), (1.5, 1, 1, 1), (2.5, 1, 1, 2), (3.5, 1, 1, 3), (4.5, 1, 1, 4), (5.5, 1, 1, 5)],
                    [(1.125, 2.25, 1, 0), (2.75, 1, 1, 1), (4.125, 1.75, 1, 2), (5.5, 1, 2, 5)],
                    [(1.0, 2, 1, 0), (2.5, 1, 1, 1), (4.0, 2, 1, 2)]])
STAB_A_BOX = [[-10.5, 54.0, 40.0, 73.5], [-9.525, -9.525, 104.775, 47.625]]
# 6.25u 스페이스바 (7열 × 2행 + 스페이스바)
STAB_B = wide_keys([[(c + 0.5, 1, 1, c) for c in range(7)], [(c + 0.5, 1, 1, c) for c in range(7)], [(3.125, 6.25, 1, 3)]])
STAB_B_BOX = [[-10.5, 54.0, 40.0, 73.5], [-9.525, -9.525, 123.825, 47.625]]
CASES = [
    ("기본_split36", base(), "PASS"),
    ("엔코더2_직결_GPIO부족", base(wiring__mode="direct", layout__rows=2,
                                   parts__encoder=[{"at": [102.0, 12.0]}, {"at": [102.0, 40.0]}],
                                   board__outline_boxes=WIDE), "GPIO 부족"),
    ("엔코더2_직결_리버서블", base(wiring__mode="direct", layout__rows=1,
                                   parts__encoder=[{"at": [102.0, 12.0]}, {"at": [102.0, 40.0]}],
                                   board__outline_boxes=WIDE), "PASS"),
    ("OLED_TRRS_ProMicro_리버서블_거부", base(mcu__preset="pro_micro", parts__battery=None, parts__power=None,
                                         parts__trrs={"at": [-35.0, 60.0]}, parts__oled={"at": [-45.0, 90.0]},
                                         board__outline_boxes=WIDE), "리버서블 보드에서 OLED"),
    ("OLED_ProMicro_단면", base(mcu__preset="pro_micro", parts__battery=None, parts__power=None, board__reversible=False,
                               parts__trrs={"at": [-35.0, 60.0]}, parts__oled={"at": [-45.0, 90.0]},
                               board__outline_boxes=WIDE), "PASS"),
    ("Choc_XIAO_배터리패드_MSK", base(mcu__preset="xiao_ble", layout__unit=[18.0, 17.0], switch__footprint="choc_hotswap_reversible",
                                      wiring__diode_offset=None, board__holes=[],
                                      parts__battery={"at": [33.0, 66.0], "footprint": "pads", "pitch": 5.0},
                                      parts__power={"at": [28.0, 71.0], "footprint": "msk12c02"}), "PASS"),
    ("단면_SOD123_뒷면다이오드", base(board__reversible=False, switch__footprint="mx_hotswap",
                                     wiring__diode_footprint="sod123"), "PASS"),
    ("45도_엄지", base(layout__thumbs=[{"x": 49.0, "y": 62.5, "rot": 45.0, "matrix": [3, 2]},
                                      {"x": 70.0, "y": 70.0, "rot": -45.0, "matrix": [3, 3]}]), "PASS"),
    ("지름_구멍", base(board__holes=[[9.525, 12.0, 3.2], [8.9, 38.0, 2.2], [47.625, 12.0]]), "PASS"),
    ("부품_없음_무선", base(parts__reset=None, parts__battery=None, parts__power=None), "PASS"),
    ("전원만_배터리없음", base(parts__battery=None), "battery 와 함께"),
    ("유선MCU에_배터리", base(mcu__preset="pico"), "bat"),
    ("GPIO_부족_직결", base(wiring__mode="direct", mcu__preset="xiao_ble", parts__battery=None, parts__power=None), "GPIO 부족"),
    ("없는_프리셋", base(mcu__preset="esp32"), "알 수 없는 MCU 프리셋"),
    ("Pico_유니바디_단면", base(mcu__preset="pico", board__reversible=False, parts__battery=None, parts__power=None,
                               parts__trrs={"at": [-35.0, 70.0]}, mcu__at=[-35.0, 30.0], board__outline_boxes=WIDE), "PASS"),
    ("RGB_리버서블_nicenano", base(rgb={"per_key": True}, wiring__diode_offset=None, board__holes=[]), "PASS"),
    ("RGB_ProMicro_단면_TRRS", base(rgb={"per_key": True}, wiring__diode_offset=None, board__holes=[], mcu__preset="pro_micro",
                                    board__reversible=False, parts__battery=None, parts__power=None,
                                    parts__trrs={"at": [-35.0, 60.0]}, board__outline_boxes=WIDE), "PASS"),
    ("거울스플릿_ProMicro_TRRS", base(mcu__preset="pro_micro", board__reversible=False, board__split="mirror", board__holes=[],
                                   parts__battery=None, parts__power=None, parts__trrs={"at": [-35.0, 60.0]},
                                   board__outline_boxes=WIDE), "PASS"),
    ("거울스플릿_무선", base(board__reversible=False, board__split="mirror"), "PASS"),
    ("잘못된_split", base(board__split="left"), "board.split"),
    ("RGB_Choc", base(rgb={"per_key": True}, wiring__diode_offset=None, board__holes=[], layout__unit=[18.0, 17.0],
                      switch__footprint="choc_hotswap_reversible"), "PASS"),
    ("RP2040Zero_엔코더_매트릭스", base(mcu__preset="rp2040_zero", parts__battery=None, parts__power=None, parts__reset=None,
                                        parts__encoder={"at": [102.0, 30.0]}, board__outline_boxes=WIDE), "PASS"),
    ("KLE_넓은키_1.25u줄_2u_세로2u", kle_cfg("kle_mixed"), "PASS"),
    ("Choc_간격_기본", base(switch__footprint="choc_hotswap_reversible", layout__unit=None, wiring__diode_offset=None,
                           board__holes=[]), "PASS"),
    ("행렬_자리_겹침", base(layout__thumbs=[{"x": 49.0, "y": 62.5, "matrix": [0, 0]}]), "같은 행·열"),
    ("키크기_범위밖",base(layout__thumbs=[{"x": 49.0, "y": 62.5, "w": 0, "matrix": [3, 2]}]), "키 크기"),
    ("자동구멍_split36", base(board__holes="auto"), "PASS"),
    ("자동구멍_Pico_유니바디", base(board__holes="auto", mcu__preset="pico", board__reversible=False, parts__battery=None,
                                  parts__power=None, parts__trrs={"at": [-35.0, 70.0]}, mcu__at=[-35.0, 30.0],
                                  board__outline_boxes=WIDE), "PASS"),
    ("자동구멍_Choc_RGB", base(board__holes="auto", board__hole_count=5, rgb={"per_key": True}, wiring__diode_offset=None,
                              layout__unit=[18.0, 17.0], switch__footprint="choc_hotswap_reversible"), "PASS"),
    ("잘못된_holes", base(board__holes="many"), "board.holes"),
    ("전원폭_0.5", base(route={"power_width": 0.5}), "PASS"),
    ("전원폭_범위밖", base(route={"power_width": 5}), "route.power_width"),
    ("금지영역_층선호", base(route={"keepout": [{"rect": [20.0, 10.0, 28.0, 16.0]}, {"poly": [[0.0, 40.0], [6.0, 40.0], [3.0, 45.0]],
                                                 "layers": "B", "vias": False}], "prefer": {"COL*": "B", "K1?": "F"}}), "PASS"),
    ("금지영역_사각형_뒤집힘", base(route={"keepout": [{"rect": [28.0, 10.0, 20.0, 16.0]}]}), "x0 < x1"),
    ("금지영역_rect_poly_둘다", base(route={"keepout": [{"rect": [0, 0, 5, 5], "poly": [[0, 0], [1, 0], [0, 1]]}]}), "중 하나"),
    ("금지영역_층_잘못", base(route={"keepout": [{"rect": [0, 0, 5, 5], "layers": "top"}]}), "layers"),
    ("금지영역_막는게없음", base(route={"keepout": [{"rect": [0, 0, 5, 5], "tracks": False, "vias": False, "pour": False}]}), "모두 false"),
    ("층선호_잘못", base(route={"prefer": {"COL*": "bottom"}}), "route.prefer"),
    ("스탭_2u_리버서블", base(layout=STAB_A, board__holes=[], board__outline_boxes=STAB_A_BOX), "PASS"),
    ("스탭_2u_단면", base(layout=STAB_A, board__holes=[], board__outline_boxes=STAB_A_BOX, board__reversible=False,
                         switch__footprint="mx_hotswap"), "PASS"),
    ("스탭_2u_납땜", base(layout=STAB_A, board__holes=[], board__outline_boxes=STAB_A_BOX,
                         switch__footprint="mx_solder_reversible"), "PASS"),
    ("스탭_6.25u_리버서블", base(layout=STAB_B, board__holes=[], board__outline_boxes=STAB_B_BOX), "PASS"),
    ("스탭_6.25u_단면_SOD123", base(layout=STAB_B, board__holes=[], board__outline_boxes=STAB_B_BOX, board__reversible=False,
                                   switch__footprint="mx_hotswap", wiring__diode_footprint="sod123"), "PASS"),
    ("스탭_Choc_건너뜀", base(layout=STAB_A, board__holes=[], board__outline_boxes=STAB_A_BOX,
                             switch__footprint="choc_hotswap_reversible", wiring__diode_offset=None), "PASS"),
]


def main():
    want = sys.argv[1:]
    OUT.mkdir(parents=True, exist_ok=True)
    bad = 0
    for name, cfg, expect in CASES:
        if want and name not in want:
            continue
        cfg["name"] = "e_" + str(zlib.crc32(name.encode()) % 10 ** 6)     # 실행마다 같은 이름 (hash() 는 매번 바뀜)
        shutil.rmtree(OUT / name, ignore_errors=True)                       # 지난 실행 결과가 섞이지 않게
        f = OUT / f"{name}.toml"
        f.write_text(to_toml(cfg), encoding="utf-8")
        r = subprocess.run([PY, str(HERE / "splitgen.py"), str(f), "-o", str(OUT / name)], capture_output=True, text=True,
                           encoding="utf-8", errors="replace")
        out = [l for l in (r.stdout + r.stderr).splitlines() if "image handler" not in l]
        if expect == "PASS":
            ok = r.returncode == 0
            got = "PASS" if ok else ("FAIL " + "; ".join(l.strip() for l in out if l.strip().startswith(("DRC", "ERC", "패리티",
                                                                                                         "left", "right")) and not l.startswith(("left:", "right:")))[:200]
                                     or out[-1])
        else:
            ok = r.returncode != 0 and any(expect in l for l in out)
            got = next((l.strip() for l in out[::-1] if "Error" in l or "부족" in l or "없음" in l), out[-1] if out else "?")
        if ok and name in GEOM:           # 키캡 크기·간격 → 외곽·플레이트 크기
            err = GEOM[name](cfg)
            if err:
                ok, got = False, err
        if ok and expect == "PASS":       # 펌웨어 행렬 변환: RC 중복 없음, 개수 = columns × rows 안
            import re as _re
            for dt in (OUT / name / "zmk-config").rglob("*.dtsi"):
                t = dt.read_text(encoding="utf-8")
                rcs = _re.findall(r"RC\((\d+),(\d+)\)", t)
                cols = int(_re.search(r"columns = <(\d+)>", t).group(1))
                rows_ = int(_re.search(r"rows = <(\d+)>", t).group(1))
                if len(set(rcs)) != len(rcs) or any(int(c) >= cols or int(r) >= rows_ for r, c in rcs):
                    ok, got = False, f"ZMK 행렬 변환 오류: RC {len(rcs)}개 중 중복 {len(rcs) - len(set(rcs))}, 범위 밖 있음"
        if ok and expect == "PASS" and cfg.get("board", {}).get("holes") == "auto":    # 자동 구멍: 원한 수만큼, pinmap 에 기록
            import json as _json
            pm = _json.loads((OUT / name / "pinmap.json").read_text(encoding="utf-8"))
            want_n = cfg["board"].get("hole_count", 6 if cfg["board"].get("reversible", True) else 8)
            if len(pm.get("holes_auto", [])) != want_n or len(pm["holes"]) != want_n:
                ok, got = False, f"자동 구멍 {len(pm.get('holes_auto', []))}개 ≠ {want_n}"
            else:
                got = f"PASS 구멍 {want_n}: " + " ".join(f"({x:g},{y:g})" for x, y in pm["holes"])
        if ok and name.startswith("스탭_"):      # 스탭 구멍: 넓은 키 수만큼 _Stab 풋프린트 (Choc 는 경고만)
            import re as _re
            pcb = (OUT / name / f"{cfg['name']}.kicad_pcb").read_text(encoding="utf-8")
            n_st = len(_re.findall(r'\(footprint "[^"]*_Stab[^"]*"', pcb))
            n_want = 0 if "choc" in cfg["switch"]["footprint"] else \
                sum(max(k.get("w", 1), k.get("h", 1)) >= 2 for k in cfg["layout"]["keys"])
            if n_st != n_want or (n_want == 0 and not any("경고: Choc" in l for l in out)):
                ok, got = False, f"스탭 풋프린트 {n_st}개, 예상 {n_want}"
        if ok and expect == "PASS" and cfg.get("route", {}).get("keepout"):    # 금지 영역 → 규칙 영역, 층 선호 → <이름>.route.json
            import json as _json
            pcb = (OUT / name / f"{cfg['name']}.kicad_pcb").read_text(encoding="utf-8")
            hj = OUT / name / f"{cfg['name']}.route.json"
            n_ko, want_ko = pcb.count("(keepout"), len(cfg["route"]["keepout"])
            pref = _json.loads(hj.read_text(encoding="utf-8")).get("prefer") if hj.exists() else None
            if n_ko != want_ko or pref != cfg["route"].get("prefer"):
                ok, got = False, f"규칙 영역 {n_ko}/{want_ko}, route.json prefer {pref}"
        if ok and expect == "PASS" and cfg.get("board", {}).get("split") == "mirror":   # 거울 스플릿 → 펌웨어 양손
            import json as _json
            kj = list((OUT / name / "qmk").rglob("keyboard.json"))
            zy = list((OUT / name / "zmk-config").rglob("*.zmk.yml"))
            if kj and not _json.loads(kj[0].read_text(encoding="utf-8")).get("split", {}).get("enabled"):
                ok, got = False, "QMK split 꺼짐"
            if zy and "siblings" not in zy[0].read_text(encoding="utf-8"):
                ok, got = False, "ZMK 양손 shield 없음"
            if not kj and not zy:
                ok, got = False, "펌웨어 설정 없음"
        bad += not ok
        print(f"{'OK ' if ok else 'NG '} {name:30s} 기대 {expect:16s} → {got[:150]}", flush=True)
    print(f"\n{'모두 기대대로' if not bad else f'기대와 다름 {bad}개'}")
    sys.exit(1 if bad else 0)


if __name__ == "__main__":
    main()
