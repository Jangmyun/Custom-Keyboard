"""KLE(keyboard-layout-editor.com) JSON → splitgen 설정(TOML). pcbnew 불필요 (아무 파이썬).

- 회전 묶음(r, rx, ry), 키 크기(w, h), x/y 이동을 KLE 규칙대로 풀어 키 중심(mm)과 각도를 구한다.
- 키 위 왼쪽 글자가 "행,열" (VIA/QMK 식)이면 그대로 매트릭스. 아니면 키 수가 --max-direct 이하면 직결,
  넘으면 y 줄·x 순서로 행·열을 추정한 매트릭스.
- 양손이 다 있으면(가로로 가장 큰 빈틈이 1u 이상) 왼손만 쓴다 (--all 이면 전부 = 유니바디).
- MCU·부품 위치는 키 오른쪽 위 빈 곳에 임시로 둔다 — 설정에서 옮겨 쓰면 된다.

실행: python kle.py layout.json -o board.toml [--name 이름] [--mcu supermini_nrf52840] [--unit 19.05] [--all]
"""
import argparse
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
    xs = sorted(k["x"] for k in keys)
    gaps = [(b - a, (a + b) / 2) for a, b in zip(xs, xs[1:])]
    if not gaps:
        return keys, None
    g, mid = max(gaps)
    if g < 1.0 + 1e-6 + 1.0:        # 키 중심 사이 2u 이상 벌어져야 (사이에 키 하나 이상 빈 자리) 양손으로 본다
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
    plain = [k for k in keys if abs(k["r"]) < 1e-6]
    ys = sorted({round(k["y"] * 2) / 2 for k in plain})
    out = []
    for k in keys:
        if abs(k["r"]) < 1e-6:
            row = min(range(len(ys)), key=lambda i: abs(ys[i] - k["y"]))
        else:
            row = len(ys)
        out.append([row, None, k["x"]])
    for row in {o[0] for o in out}:
        same = sorted((o for o in out if o[0] == row), key=lambda o: o[2])
        for c, o in enumerate(same):
            o[1] = c
    return [(o[0], o[1]) for o in out]


def toml_value(v):
    if isinstance(v, bool):
        return "true" if v else "false"
    if isinstance(v, str):
        return f'"{v}"'
    if isinstance(v, float):
        return f"{round(v, 3)}"
    if isinstance(v, (list, tuple)):
        return "[" + ", ".join(toml_value(x) for x in v) + "]"
    if isinstance(v, dict):
        return "{ " + ", ".join(f"{k} = {toml_value(x)}" for k, x in v.items()) + " }"
    return repr(v)


def convert(data, name, mcu, unit, use_all, max_direct):
    keys = parse(data)
    notes = []
    if not use_all:
        keys, mid = left_half(keys)
        if mid is not None:
            notes.append(f"양손 레이아웃 → 왼손만 (x < {mid:.2f}u)")
    rc = matrix_of(keys)
    labeled = all(re.match(r"\s*\d+\s*,\s*\d+", k["label"].split("\n")[0]) for k in keys)
    mode = "matrix" if labeled or len(keys) > max_direct else "direct"
    ox = min(k["x"] for k in keys)
    oy = min(k["y"] for k in keys)
    out_keys = []
    for k, (row, col) in zip(keys, rc):
        e = {"x": (k["x"] - ox) * unit, "y": (k["y"] - oy) * unit, "rot": -k["r"]}
        if mode == "matrix":
            e.update(row=row, col=col)
        out_keys.append(e)
    xmax = max(e["x"] for e in out_keys)
    mx, my = xmax + unit / 2 + 14, 20.0
    lines = [f"# KLE 에서 kle.py 로 변환. MCU·부품 위치는 임시 — 옮겨 쓰세요.", f'name = "{name}"', 'version = "kle"', ""]
    lines += [f"# {n}" for n in notes] + ([""] if notes else [])
    lines += ["[layout]", f"unit = {unit}", "keys = ["] + [f"  {toml_value(e)}," for e in out_keys] + ["]", ""]
    lines += ["[wiring]", f'mode = "{mode}"', "", "[mcu]", f'preset = "{mcu}"', f"at = [{mx:.2f}, {my:.2f}]", "rotation = 0", ""]
    lines += ["[board]", "reversible = true", f"outline_boxes = [[{xmax:.2f}, -9.5, {mx + 10:.2f}, {my + 20:.2f}]]"]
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
