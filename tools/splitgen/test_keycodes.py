"""키 글자 → 키코드 (keycodes.py) 와 KLE 글자 → ZMK/QMK 키맵 끝까지 시험. pcbnew 는 끝까지 시험(splitgen.py)에만.

실행: "C:/Program Files/KiCad/10.0/bin/python.exe" test_keycodes.py [--no-e2e]
"""
import json
import re
import subprocess
import sys
import tomllib
from pathlib import Path

HERE = Path(__file__).parent
sys.path.insert(0, str(HERE))
import keycodes  # noqa: E402
import kle  # noqa: E402

OUT = HERE / "examples" / "build" / "keymap"
# (글자, 오른쪽 키?, ZMK, QMK)
CASES = [
    ("Q", False, "&kp Q", "KC_Q"), ("q", False, "&kp Q", "KC_Q"), ("7", False, "&kp N7", "KC_7"),
    ("F5", False, "&kp F5", "KC_F5"), ("f12", False, "&kp F12", "KC_F12"),
    (",", False, "&kp COMMA", "KC_COMM"), ("/", False, "&kp FSLH", "KC_SLSH"), ("'", False, "&kp SQT", "KC_QUOT"),
    ("!", False, "&kp EXCL", "KC_EXLM"), ("! 1", False, "&kp N1", "KC_1"), ("!\n1", False, "&kp N1", "KC_1"),
    ("<\n,", False, "&kp COMMA", "KC_COMM"), ("_", False, "&kp UNDER", "KC_UNDS"),
    ("Shift", False, "&kp LSHIFT", "KC_LSFT"), ("Shift", True, "&kp RSHIFT", "KC_RSFT"), ("⇧", False, "&kp LSHIFT", "KC_LSFT"),
    ("RShift", False, "&kp RSHIFT", "KC_RSFT"), ("Ctrl", False, "&kp LCTRL", "KC_LCTL"), ("Alt", False, "&kp LALT", "KC_LALT"),
    ("Opt", True, "&kp RALT", "KC_RALT"), ("AltGr", False, "&kp RALT", "KC_RALT"), ("Cmd", False, "&kp LGUI", "KC_LGUI"),
    ("Win", False, "&kp LGUI", "KC_LGUI"), ("Super", False, "&kp LGUI", "KC_LGUI"), ("GUI", True, "&kp RGUI", "KC_RGUI"),
    ("Enter", False, "&kp RET", "KC_ENT"), ("Return", False, "&kp RET", "KC_ENT"), ("Esc", False, "&kp ESC", "KC_ESC"),
    ("Tab", False, "&kp TAB", "KC_TAB"), ("Backspace", False, "&kp BSPC", "KC_BSPC"), ("Bksp", False, "&kp BSPC", "KC_BSPC"),
    ("Del", False, "&kp DEL", "KC_DEL"), ("Space", False, "&kp SPACE", "KC_SPC"), ("↑", False, "&kp UP", "KC_UP"),
    ("Left", False, "&kp LEFT", "KC_LEFT"), ("PgUp", False, "&kp PG_UP", "KC_PGUP"), ("Page Down", False, "&kp PG_DN", "KC_PGDN"),
    ("Home", False, "&kp HOME", "KC_HOME"), ("End", False, "&kp END", "KC_END"), ("Caps Lock", False, "&kp CAPS", "KC_CAPS"),
    ("한/영", False, "&kp LANG1", "KC_LNG1"), ("한자", False, "&kp LANG2", "KC_LNG2"),
    ("Fn", False, "&mo 1", "MO(1)"), ("Lower", False, "&mo 1", "MO(1)"), ("Raise", False, "&mo 1", "MO(1)"),
    ("Fn2", False, "&mo 2", "MO(2)"), ("MO(1)", False, "&mo 1", "MO(1)"),
    ("KC_MUTE", False, "&kp C_MUTE", "KC_MUTE"), ("&kp C_MUTE", False, "&kp C_MUTE", "KC_MUTE"), ("C_VOL_UP", False, "&kp C_VOL_UP", "KC_VOLU"),
    ("&trans", False, "&trans", "KC_TRNS"), ("▽", False, "&trans", "KC_TRNS"), ("_______", False, "&trans", "KC_TRNS"),
    ("KC_NO", False, "&none", "KC_NO"), ("XXXXXXX", False, "&none", "KC_NO"), ("Reset", False, "&bootloader", "QK_BOOT"),
    ("&bt BT_CLR", False, "&bt BT_CLR", None),
]


def unit():
    bad = 0
    for lab, right, z, q in CASES:
        got = keycodes.resolve(lab, right)
        if got != (z, q):
            print(f"  틀림 {lab!r} right={right}: {got} (기대 {(z, q)})")
            bad += 1
    if keycodes.resolve("Hyperdrive") is not None:
        print("  틀림: 모르는 글자는 None")
        bad += 1
    # 층: label2 → 1층, Fn 은 1층에서 trans, 모르는 글자는 none + 목록, MO(2) 면 2층까지
    ls, miss = keycodes.layers([("Q", "1", False), ("Fn", "", False), ("Wat", "", False), ("", "", False), None], "zmk")
    want = [["&kp Q", "&mo 1", "&none", "&none", "&none"], ["&kp N1", "&trans", "&trans", "&trans", "&trans"]]
    if ls != want or miss != ["Wat"]:
        print(f"  틀림 layers: {ls} {miss}")
        bad += 1
    ls, _ = keycodes.layers([("MO(2)", "", False), ("A", "", False)], "qmk")
    if len(ls) != 3 or ls[0] != ["MO(2)", "KC_A"] or ls[2] != ["KC_TRNS", "KC_TRNS"]:
        print(f"  틀림 MO(2) 층 수: {ls}")
        bad += 1
    if keycodes.layers([("", "", False), None], "zmk") is not None:
        print("  틀림: 글자 없으면 None (시험용 채우기)")
        bad += 1
    # KLE 글자 고르기
    for raw, want in [("!\n1", ("1", "")), ("Q", ("Q", "")), ("Shift", ("Shift", "")), ("<i class='kb kb-Arrows-Up'></i>", ("Up", "")),
                      ("Caps<br>Lock", ("Caps Lock", "")), ("1,2", ("", "")), ("Q\n\n\n\n1", ("Q", "1")), ("&amp;\n7", ("7", ""))]:
        got = kle.legends({"label": raw})
        if got != want:
            print(f"  틀림 KLE 글자 {raw!r}: {got} (기대 {want})")
            bad += 1
    print(f"keycodes 단위: {len(CASES) + 12 - bad}/{len(CASES) + 12} 맞음")
    return bad


# 3x5+3 스플릿 (양손, 오른손은 거울) — 앞면 글자 = 2층. 그리고 60% 한 줄짜리 유니바디 (Shift/Space/Fn)
SPLIT = [
    [{"a": 4}, "Q\n\n\n\n1", "W\n\n\n\n2", "E\n\n\n\n3", "R\n\n\n\n4", "T\n\n\n\n5", {"x": 3}, "Y\n\n\n\n6", "U\n\n\n\n7", "I\n\n\n\n8", "O\n\n\n\n9", "P\n\n\n\n0"],
    ["A", "S", "D", "F", "G", {"x": 3}, "H", "J", "K", "L", ":\n;"],
    ["Z", "X", "C", "V", "B", {"x": 3}, "N", "M", "<\n,", ">\n.", "?\n/"],
    [{"x": 2}, "Ctrl", "Fn", "Space", {"x": 3}, "Enter", "Lower", "Bksp"],
]
ROW60 = [
    [{"w": 2.25}, "Shift", "Z", "X", "C", "V", "B", "N", "M", "<\n,", ">\n.", "?\n/", {"w": 2.75}, "Shift"],
    [{"w": 1.25}, "Ctrl", {"w": 1.25}, "Win", {"w": 1.25}, "Alt", {"w": 6.25}, "", {"w": 1.25}, "Alt", {"w": 1.25}, "Fn",
     {"w": 1.25}, "Menu", {"w": 1.25}, "Ctrl"],
]


def zmk_layers(text):
    out = []
    for body in re.findall(r"bindings = <\n(.*?)\n\s*>;", text, re.S):
        out.append(re.findall(r"&\w+(?: [A-Z0-9_]+)?", body))
    return out


def e2e():
    bad = 0
    OUT.mkdir(parents=True, exist_ok=True)
    for name, data, mcu, extra in [("kmsplit", SPLIT, "supermini_nrf52840", []), ("kmsplitq", SPLIT, "rp2040_pro_micro", ["--max-direct", "10"]),
                                   ("km60", ROW60, "rp2040_pro_micro", ["--all"]), ("km60z", ROW60, "supermini_nrf52840", ["--all"])]:
        js = OUT / f"{name}.json"
        js.write_text(json.dumps(data), encoding="utf-8")
        toml = OUT / f"{name}.toml"
        subprocess.run([sys.executable, str(HERE / "kle.py"), str(js), "-o", str(toml), "--name", name, "--mcu", mcu] + extra, check=True)
        cfg = tomllib.loads(toml.read_text(encoding="utf-8"))
        if name.startswith("km60"):         # 유선 단면 유니바디: 배터리 없이, 리버서블 끔
            cfg_text = toml.read_text(encoding="utf-8").replace("reversible = true", "reversible = false")
            toml.write_text(cfg_text, encoding="utf-8")
        if name == "kmsplitq":              # 유선 스플릿: 양손 연결(TRRS) 이 있어야 QMK 가 양손 배열 (없으면 한 손용)
            cfg_text = toml.read_text(encoding="utf-8")
            if "trrs" not in cfg_text:
                trrs = "trrs = { at = [-30.0, 20.0] }\n"
                cfg_text = cfg_text.replace("[parts]\n", "[parts]\n" + trrs) if "[parts]\n" in cfg_text \
                    else cfg_text + "\n[parts]\n" + trrs
            toml.write_text(cfg_text, encoding="utf-8")
        r = subprocess.run([sys.executable, str(HERE / "splitgen.py"), str(toml), "-o", str(OUT / name)], capture_output=True, text=True,
                           encoding="utf-8", errors="replace")
        print(f"--- {name}: splitgen 종료 {r.returncode}")
        print("\n".join(l for l in r.stdout.splitlines() if "ZMK" in l or "QMK" in l or "못 바꾼" in l))
        zk = list((OUT / name).rglob("*.keymap"))
        qk = list((OUT / name).rglob("keymap.json"))
        if zk:
            text = zk[0].read_text(encoding="utf-8")
            dtsi = next((OUT / name).rglob(f"{name}.dtsi")).read_text(encoding="utf-8")
            ntr = len(re.findall(r"RC\(\d+,\d+\)", dtsi))
            ls = zmk_layers(text)
            print(f"  ZMK {zk[0].name}: 층 {len(ls)}, 바인딩 {[len(x) for x in ls]}, transform 키 {ntr}")
            print("  " + text.split("bindings = <\n")[1].split(">;")[0].replace("\n", "\n  "))
            if any(len(x) != ntr for x in ls):
                print("  틀림: 바인딩 수 ≠ transform 키 수")
                bad += 1
            yield name, "zmk", ls
        if qk:
            km = json.loads(qk[0].read_text(encoding="utf-8"))
            kb = json.loads((qk[0].parents[2] / "keyboard.json").read_text(encoding="utf-8"))
            nl = len(kb["layouts"]["LAYOUT"]["layout"])
            print(f"  QMK keymap.json: 층 {len(km['layers'])}, 키 {[len(x) for x in km['layers']]}, LAYOUT {nl}")
            print("  " + " ".join(km["layers"][0]))
            if any(len(x) != nl for x in km["layers"]):
                print("  틀림: keymap.json 키 수 ≠ LAYOUT")
                bad += 1
            yield name, "qmk", km["layers"]
    if bad:
        yield None, "bad", bad


def check_e2e():
    bad = 0
    res = {}
    for name, fw, ls in e2e():
        if name is None:
            bad += ls
            continue
        res[(name, fw)] = ls
    # 손으로 고른 자리 (화면 순서: 줄마다 왼손 왼→오, 그다음 오른손 왼→오)
    exp = {("kmsplit", "zmk"): {0: "&kp Q", 5: "&kp Y", 9: "&kp P", 19: "&kp SEMI", 27: "&kp COMMA", 29: "&kp FSLH",
                                30: "&kp LCTRL", 31: "&mo 1", 32: "&kp SPACE", 33: "&kp RET", 34: "&mo 1", 35: "&kp BSPC"},
           ("kmsplitq", "qmk"): {0: "KC_Q", 9: "KC_P", 19: "KC_SCLN", 30: "KC_LCTL", 31: "MO(1)", 32: "KC_SPC",
                                 33: "KC_ENT", 35: "KC_BSPC"},
           ("km60", "qmk"): {0: "KC_LSFT", 1: "KC_Z", 11: "KC_RSFT", 12: "KC_LCTL", 13: "KC_LGUI", 14: "KC_LALT",
                             15: "KC_SPC", 16: "KC_RALT", 17: "MO(1)", 18: "KC_APP", 19: "KC_RCTL"}}
    exp1 = {("kmsplit", "zmk"): {0: "&kp N1", 5: "&kp N6", 9: "&kp N0", 10: "&trans", 31: "&trans"},
            ("kmsplitq", "qmk"): {0: "KC_1", 9: "KC_0", 10: "KC_TRNS"}}
    for key, want in exp.items():
        ls = res.get(key)
        for i, c in want.items():
            if not ls or ls[0][i] != c:
                print(f"  틀림 {key} 0층 [{i}] = {ls[0][i] if ls else None} (기대 {c})")
                bad += 1
    for key, want in exp1.items():
        ls = res.get(key)
        for i, c in want.items():
            if not ls or len(ls) < 2 or ls[1][i] != c:
                print(f"  틀림 {key} 1층 [{i}] = {ls[1][i] if ls and len(ls) > 1 else None} (기대 {c})")
                bad += 1
    print(f"끝까지 시험: 틀림 {bad}")
    return bad


if __name__ == "__main__":
    b = unit()
    if "--no-e2e" not in sys.argv:
        b += check_e2e()
    print("OK" if not b else f"FAIL {b}")
    sys.exit(1 if b else 0)
