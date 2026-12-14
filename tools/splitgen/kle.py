"""KLE(keyboard-layout-editor.com) JSON → splitgen 설정(TOML). pcbnew 불필요 (아무 파이썬).

- 회전 묶음(r, rx, ry), 키 크기(w, h), x/y 이동을 KLE 규칙대로 풀어 키 중심(mm)과 각도를 구한다.
- 키 위 왼쪽 글자가 "행,열" (VIA/QMK 식)이면 그대로 매트릭스. 아니면 키 수가 --max-direct 이하면 직결,
  넘으면 y 줄·x 순서로 행·열을 추정한 매트릭스.
- 양손이 다 있으면(가로로 가장 큰 빈틈이 1u 이상) 왼손만 쓴다 (--all 이면 전부 = 유니바디).
- 키 글자(레전드)는 키마다 label (1층) / label2 (앞면 글자 = 2층) 로 남긴다 → ZMK·QMK 기본 키맵 (keycodes.py).
  양손이면 오른손 글자는 거울 자리 왼손 키의 label_r / label2_r.
- MCU·부품 위치는 키 오른쪽 위 빈 곳에 임시로 둔다 — 설정에서 옮겨 쓰면 된다.

실행: python kle.py layout.json -o board.toml [--name 이름] [--mcu supermini_nrf52840] [--unit 19.05] [--all]
"""
import tomlw
import argparse
import html
import json
import math
import re
from pathlib import Path


def parse(data):
    """KLE 행 배열 → [{x, y, w, h, r, label}] (단위 u, 키 중심, 화면 기준 y 아래, r = KLE 각도(시계 +))."""
    rows = [r for r in data if isinstance(r, list)]
    keys = []
    r = rx = ry = 0.0
    x = y = 0.0
    w = h = 1.0
    for row in rows:
        for it in row:
            if isinstance(it, dict):
                if "r" in it:
                    r = float(it["r"])
                if "rx" in it:
                    rx = float(it["rx"])
                    x, y = rx, ry
                if "ry" in it:
                    ry = float(it["ry"])
                    x, y = rx, ry
                x += float(it.get("x", 0))
                y += float(it.get("y", 0))
                w = float(it.get("w", w))
                h = float(it.get("h", h))
                continue
            cx, cy = x + w / 2, y + h / 2
            a = math.radians(r)              # rx, ry 둘레로 시계 방향 회전 (화면 y 아래)
            dx, dy = cx - rx, cy - ry
            keys.append(dict(x=rx + dx * math.cos(a) - dy * math.sin(a), y=ry + dx * math.sin(a) + dy * math.cos(a),
                             w=w, h=h, r=r, label=str(it)))
            x += w
            w = h = 1.0
        y += 1
        x = rx
    return keys


def left_half(keys):
    """키캡 가장자리(x ± w/2) 사이 가로 빈틈이 1u 이상이면 (사이에 키 하나 이상 빈 자리) 양손으로 보고 왼손만.
    넓은 키(스페이스바 등)는 중심이 아니라 가장자리로 재야 빈틈을 잘못 보지 않는다."""
    if len(keys) < 2:
        return keys, None
    span = sorted((k["x"] - k["w"] / 2, k["x"] + k["w"] / 2) for k in keys)
    gaps, right = [], span[0][1]
    for x0, x1 in span[1:]:
        gaps.append((x0 - right, (x0 + right) / 2))
        right = max(right, x1)
    g, mid = max(gaps)
    if g < 1.0 + 1e-6:
        return keys, None
    return [k for k in keys if k["x"] < mid], mid


def matrix_of(keys):
    """'행,열' 글자 또는 추정. 반환 [(row, col)] 또는 None(직결)."""
    rc = []
    for k in keys:
        m = re.match(r"\s*(\d+)\s*,\s*(\d+)", k["label"].split("\n")[0])
        if not m:
            break
        rc.append((int(m.group(1)), int(m.group(2))))
    else:
        return rc
    # 추정: 회전 없는 키는 y 줄로 행, 행 안에서 x 순서로 열. 회전 키(엄지)는 마지막 행
    # 세로로 긴 키(h > 1, 숫자패드 Enter 등)는 윗줄 기준 (키 위 가장자리 + 0.5u)
    top = lambda k: k["y"] - (k["h"] - 1) / 2
    plain = [k for k in keys if abs(k["r"]) < 1e-6]
    ys = sorted({round(top(k) * 2) / 2 for k in plain})
    out = []
    for k in keys:
        if abs(k["r"]) < 1e-6:
            row = min(range(len(ys)), key=lambda i: abs(ys[i] - top(k)))
        else:
            row = len(ys)
        out.append([row, None, k["x"]])
    for row in {o[0] for o in out}:
        same = sorted((o for o in out if o[0] == row), key=lambda o: o[2])
        for c, o in enumerate(same):
            o[1] = c
    return [(o[0], o[1]) for o in out]


def corners(cx, cy, w, h, deg):
    """회전 사각형 꼭짓점 (KiCad 방향: 화면 반시계 +)."""
    a = math.radians(deg)
    c, s_ = math.cos(a), math.sin(a)
    return [(cx + x * c + y * s_, cy - x * s_ + y * c) for x, y in ((-w / 2, -h / 2), (w / 2, -h / 2), (w / 2, h / 2), (-w / 2, h / 2))]


def overlap(p, q):
    """두 볼록 다각형이 겹치는지 (분리축 정리)."""
    for poly in (p, q):
        for (x1, y1), (x2, y2) in zip(poly, poly[1:] + poly[:1]):
            nx, ny = y2 - y1, x1 - x2
            a = [nx * x + ny * y for x, y in p]
            b = [nx * x + ny * y for x, y in q]
            if max(a) < min(b) or max(b) < min(a):
                return False
    return True


def place_mcu(keys, unit, preset, gap=1.5):
    """MCU 자리 자동: 1 mm 격자·0/90° 후보 중 키 사각형과 겹치지 않는 곳에서 보드 테두리 상자가 가장 덜 커지는 곳
    (같으면 키 무리 안쪽 가장자리, 즉 엄지·검지 쪽에 가까운 곳). 반환 (x, y, 각도, 외곽 추가 상자)."""
    try:
        from mcu import PRESETS
        x0, y0, x1, y1 = PRESETS[preset]["silk"]
        w, h = x1 - x0, y1 - y0
    except (ImportError, KeyError):
        w, h = 18.0, 33.0
    ux, uy = unit if isinstance(unit, (list, tuple)) else (unit, unit)     # Choc = [18, 17] (가로·세로 간격이 다름)
    sq = [corners(k["x"], k["y"], k.get("w", 1) * ux, k.get("h", 1) * uy, k["rot"]) for k in keys]
    pts = [p for c in sq for p in c]
    bx0, by0 = min(p[0] for p in pts), min(p[1] for p in pts)
    bx1, by1 = max(p[0] for p in pts), max(p[1] for p in pts)
    inner_x = max(k["x"] for k in keys)          # 왼손 기준 안쪽(검지) = x 큰 쪽
    best = None
    for rot in (0, 90):
        ww, hh = (w, h) if rot == 0 else (h, w)
        for ix in range(int(bx0 - ww), int(bx1 + ww) + 1):
            for iy in range(int(by0 - hh), int(by1 + hh) + 1):
                r = corners(ix, iy, ww + 2 * gap, hh + 2 * gap, 0)
                if any(overlap(r, s_) for s_ in sq):
                    continue
                nx0, ny0 = min(bx0, ix - ww / 2), min(by0, iy - hh / 2)
                nx1, ny1 = max(bx1, ix + ww / 2), max(by1, iy + hh / 2)
                grow = (nx1 - nx0) * (ny1 - ny0) - (bx1 - bx0) * (by1 - by0)
                score = (round(grow / 50), abs(ix - inner_x) + abs(iy - (by0 + by1) / 2) * 0.5)
                if best is None or score < best[0]:
                    best = (score, ix, iy, rot, ww, hh)
    _, ix, iy, rot, ww, hh = best
    return float(ix), float(iy), float(rot), (ix - ww / 2 - 2, iy - hh / 2 - 2, ix + ww / 2 + 2, iy + hh / 2 + 2)


toml_value = tomlw.value
ICON = {"arrows-up": "Up", "arrows-down": "Down", "arrows-left": "Left", "arrows-right": "Right", "backspace": "Backspace",
        "deleteleft": "Backspace", "return": "Enter", "enter": "Enter", "tab": "Tab", "shift": "Shift", "caps": "Caps",
        "control": "Ctrl", "command": "Cmd", "option": "Alt", "windows": "Win", "home": "Home", "end": "End",
        "pageup": "PgUp", "pagedown": "PgDn", "escape": "Esc", "space": "Space"}


def clean(s):
    """KLE 레전드 한 칸 → 글자. HTML 엔티티·<br> 풀고, 아이콘 글꼴(<i class='kb kb-Arrows-Up'>)은 이름으로."""
    def icon(m):
        c = m.group(0).lower()
        return next((v for k, v in ICON.items() if k in c), "")
    s = re.sub(r"<i\b[^>]*>\s*</i>", icon, s, flags=re.I)
    s = re.sub(r"<br\s*/?>", " ", s, flags=re.I)
    s = html.unescape(re.sub(r"<[^>]+>", "", s))
    return re.sub(r"\s+", " ", s).strip()


def legends(k):
    """키 글자 → (주 글자, 2층 글자). KLE 글자는 '\\n' 으로 자리별: 0 위왼쪽(가운데 정렬이면 가운데), 1 아래왼쪽,
    2 위오른쪽, 3 아래오른쪽, 4·5·11 앞면. 위·아래가 둘 다 한 글자면 ("!" / "1") Shift 없는 아래 글자를 쓴다.
    2층 = 앞면 글자, 없으면 아래오른쪽. 위왼쪽이 '행,열' (VIA 매트릭스) 이면 글자 없음."""
    raw = [clean(t) for t in k["label"].split("\n")]
    raw += [""] * (12 - len(raw))
    if re.match(r"\s*\d+\s*,\s*\d+\s*$", raw[0]):
        return "", ""
    main = raw[0]
    if len(raw[0]) == 1 and len(raw[1]) == 1:
        main = raw[1]
    elif not main:
        main = raw[1] or raw[2] or raw[9]
    second = next((t for t in (raw[4], raw[5], raw[11], raw[3]) if t), "")
    return main, second


def pair_right(left, right, mid):
    """오른손 키 → 거울 자리(2·mid − x)에 가장 가까운 왼손 키 (0.75u 안, 가까운 짝부터). 반환 {왼손 번호: 오른손 키}."""
    cand = sorted(((2 * mid - r["x"] - l["x"]) ** 2 + (r["y"] - l["y"]) ** 2, i, j)
                  for i, l in enumerate(left) for j, r in enumerate(right))
    out, used = {}, set()
    for d, i, j in cand:
        if d > 0.75 ** 2:
            break
        if i not in out and j not in used:
            out[i] = right[j]
            used.add(j)
    return out


def convert(data, name, mcu, unit, use_all, max_direct):
    keys = all_keys = parse(data)
    notes = []
    mid = None
    if not use_all:
        keys, mid = left_half(keys)
        if mid is not None:
            notes.append(f"양손 레이아웃 → 왼손만 (x < {mid:.2f}u)")
    # 키 글자 → label (1층), label2 (2층). 오른손 글자는 거울 자리 왼손 키의 label_r / label2_r 로 (펌웨어 오른손 키맵)
    leg = [legends(k) for k in keys]
    rleg = {}
    if mid is not None:
        right = [k for k in all_keys if k["x"] >= mid]
        rleg = {i: legends(r) + (r["w"],) for i, r in pair_right(keys, right, mid).items()}
        if len(rleg) < len(keys) or len(right) != len(keys):
            notes.append(f"오른손 글자: 왼손 {len(keys)}키 중 {len(rleg)}키만 거울 짝 (오른손 {len(right)}키)")
    if any(a or b for a, b in leg) or any(a or b for a, b, _ in rleg.values()):   # 글자 없는 넓은 키(3u+) = 스페이스
        leg = [("Space" if not a and k["w"] >= 3 else a, b) for k, (a, b) in zip(keys, leg)]
        rleg = {i: ("Space" if not a and w >= 3 else a, b) for i, (a, b, w) in rleg.items()}
    else:
        leg, rleg = [("", "")] * len(keys), {}
    rc = matrix_of(keys)
    labeled = all(re.match(r"\s*\d+\s*,\s*\d+", k["label"].split("\n")[0]) for k in keys)
    mode = "matrix" if labeled or len(keys) > max_direct else "direct"
    ux, uy = unit if isinstance(unit, (list, tuple)) else (unit, unit)     # 키 간격 mm: 수 하나 또는 [가로, 세로]
    ox = min(k["x"] for k in keys)
    oy = min(k["y"] for k in keys)
    out_keys = []
    for i, (k, (row, col)) in enumerate(zip(keys, rc)):
        e = {"x": (k["x"] - ox) * ux, "y": (k["y"] - oy) * uy, "rot": -k["r"]}
        for d in ("w", "h"):          # 1u 가 아닌 키캡 크기 (외곽·플레이트·스태빌라이저가 씀)
            if abs(k[d] - 1.0) > 1e-9:
                e[d] = k[d]
        if mode == "matrix":
            e.update(row=row, col=col)
        lab = dict(zip(("label", "label2"), leg[i])) | dict(zip(("label_r", "label2_r"), rleg.get(i, ("", ""))))
        e.update({f: v for f, v in lab.items() if v})
        out_keys.append(e)
    mx, my, mrot, box = place_mcu(out_keys, unit, mcu)
    lines = [f"# KLE 에서 kle.py 로 변환. MCU 는 키와 겹치지 않는 자리 중 보드가 가장 덜 커지는 곳 (자동)", f'name = "{name}"',
             'version = "kle"', ""]
    lines += [f"# {n}" for n in notes] + ([""] if notes else [])
    lines += ["[layout]", f"unit = {toml_value(list(unit)) if isinstance(unit, (list, tuple)) else unit}", "keys = ["] + [f"  {toml_value(e)}," for e in out_keys] + ["]", ""]
    lines += ["[wiring]", f'mode = "{mode}"', "", "[mcu]", f'preset = "{mcu}"', f"at = [{mx:.2f}, {my:.2f}]", f"rotation = {mrot}", ""]
    lines += ["[board]", "reversible = true", f"outline_boxes = [[{box[0]:.2f}, {box[1]:.2f}, {box[2]:.2f}, {box[3]:.2f}]]"]
    return "\n".join(lines) + "\n", dict(keys=len(out_keys), mode=mode, notes=notes)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("json")
    ap.add_argument("-o", "--out", required=True)
    ap.add_argument("--name", default="kle")
    ap.add_argument("--mcu", default="supermini_nrf52840")
    ap.add_argument("--unit", type=float, default=19.05)
    ap.add_argument("--all", action="store_true", help="양손 다 (유니바디)")
    ap.add_argument("--max-direct", type=int, default=18)
    a = ap.parse_args()
    data = json.loads(Path(a.json).read_text(encoding="utf-8"))
    text, s = convert(data, a.name, a.mcu, a.unit, a.all, a.max_direct)
    Path(a.out).write_text(text, encoding="utf-8")
    print(s)


if __name__ == "__main__":
    main()
