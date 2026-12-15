"""모델 → QMK 키보드 폴더(qmk/<name>/: keyboard.json + keymaps/default/keymap.json). 유선 MCU 용.

- keyboard.json (QMK data-driven): 프로세서·부트로더, 매트릭스(행·열) 또는 직결 핀, 다이오드 방향 COL2ROW.
- 스플릿(리버서블): split.enabled, 시리얼 = TRRS DATA 핀(양손 같은 GPIO), 오른손 핀은 split.matrix_pins.right
  (같은 PCB를 뒤집은 것이라 핀 이름이 다르다). 왼손·오른손 판정은 EE_HANDS (각각 한 번 handedness 를 굽는다).
- LAYOUT 은 왼손 그대로 + 오른손 거울 배치. 키맵은 키 글자(label/label2, 오른손 label_r/label2_r)를 keycodes.py 로,
  글자가 하나도 없으면 시험용 A–Z, 1–0.
컴파일은 test_firmware.py (WSL qmk_firmware) 로 확인.
"""
import json
import re

import keycodes
from model import fw_split

TARGETS = {
    "pro_micro": ("atmega32u4", "caterina", "bitbang"),
    "rp2040_pro_micro": ("RP2040", "rp2040", "vendor"),
    "xiao_rp2040": ("RP2040", "rp2040", "vendor"),
    "pico": ("RP2040", "rp2040", "vendor"),
    "rp2040_zero": ("RP2040", "rp2040", "vendor"),
    "blackpill": ("STM32F411", "stm32-dfu", "bitbang"),   # usart 는 TX 핀(A9·B6·A2·A11·C6)만 — 배정 핀(B12 등)은 아님
}
FILL = [f"KC_{c}" for c in "QWERTYUIOPASDFGHJKLZXCVBNM"] + [f"KC_{d}" for d in "1234567890"]


def pin(f):
    return f[1:] if f.startswith("P") and f[1] in "ABC" else f      # STM32 PB12 → B12 (QMK 표기)


def write(m, out_dir):
    preset = m["mcu"]["preset"]
    if preset not in TARGETS:
        return None
    proc, boot, serial = TARGETS[preset]
    n = m["name"].lower().replace("-", "_")
    keys = m["keys"]
    K = len(keys)
    split, m = fw_split(m)              # 리버서블 또는 거울 스플릿 (board.split = "mirror")
    if split and "DATA" not in m["signals"]:    # 양손 연결이 없으면 키 배열·핀부터 한 손용 (배열이 2배로 남지 않게)
        print("QMK: 리버서블이지만 양손 연결(TRRS)이 없어 스플릿 설정 없이 한 손용으로 만듦")
        split = False
    u = m["layout"].get("unit", 19.05)
    ux, uy = (u, u) if isinstance(u, (int, float)) else u      # QMK 배열 1u = 키 간격 (Choc 는 18 × 17)
    matrix = m["mode"] == "matrix"
    sig = m["signals"]       # 행·열은 신호에서 (엔코더 누름만 쓰는 행·열도 포함)
    rows = sorted(int(n[3:]) for n in sig if re.match(r"ROW\d+$", n)) if matrix else [0]
    cols = sorted(int(n[3:]) for n in sig if re.match(r"COL\d+$", n)) if matrix else list(range(K))
    R = len(rows)
    side_pins = {}
    for side in ("left", "right") if split else ("left",):
        f = lambda net: pin(m["signals"][net][side])
        if matrix:
            side_pins[side] = {"rows": [f(f"ROW{r}") for r in rows], "cols": [f(f"COL{c}") for c in cols]}
        else:
            side_pins[side] = {"direct": [[f(f"K{k}") for k in range(K)]]}
    # QMK 배열 x·y = 키 왼쪽 위 모서리 (키 단위), 1u 가 아니면 w·h (KLE 와 같은 약속)
    x0 = min(k["x"] - k.get("w", 1) * ux / 2 for k in keys)
    y0 = min(k["y"] - k.get("h", 1) * uy / 2 for k in keys)
    width = max((k["x"] - x0) / ux + k.get("w", 1) / 2 for k in keys)

    def place(key, mirror=False):
        w, h = key.get("w", 1), key.get("h", 1)
        x = (key["x"] - x0) / ux - w / 2
        if mirror:                      # 오른손 = 왼손 거울, 양손 사이 1.5u
            x = 2 * width + 1.5 - x - w
        e = {"x": round(x, 3), "y": round((key["y"] - y0) / uy - h / 2, 3)}
        if w != 1:
            e["w"] = w
        if h != 1:
            e["h"] = h
        if key["rot"]:
            e.update(r=key["rot"] if mirror else -key["rot"], rx=round(x + w / 2, 3), ry=round(e["y"] + h / 2, 3))
        return e
    layout = []
    slot = {}                           # id(layout 항목) → 키 글자 자리 (keycodes.slot)
    cx = (min(k["x"] for k in keys) + max(k["x"] for k in keys)) / 2
    for k, key in enumerate(keys):
        rc = [rows.index(key["row"]), cols.index(key["col"])] if matrix else [0, k]
        e = {"matrix": rc, **place(key)}
        layout.append(e)
        slot[id(e)] = keycodes.slot(key, False if split else key["x"] > cx)
    if split:
        for k, key in enumerate(keys):
            rc = [R + rows.index(key["row"]), cols.index(key["col"])] if matrix else [1, k]
            e = {"matrix": rc, **place(key, mirror=True)}
            layout.append(e)
            slot[id(e)] = keycodes.slot(key, True, mirrored=True)
    layout.sort(key=lambda e: (round(e["y"] * 2), e["x"]))
    encs = [q for q in m["parts"] if q["kind"] == "encoder"]
    for q in encs:                   # 엔코더 누름: 매트릭스면 그 [행, 열], 직결이면 직결 핀 줄 끝
        if q["nets"]["S1"].startswith("COL"):
            d = next(x for x in m["parts"] if x["kind"] == "diode" and x["nets"].get("2") == q["nets"]["S2"])
            rc = [rows.index(int(d["nets"]["1"][3:])), cols.index(int(q["nets"]["S1"][3:]))]
        else:
            for side in side_pins:
                side_pins[side]["direct"][0].append(pin(m["signals"][q["nets"]["S1"]][side]))
            rc = [0, len(side_pins["left"]["direct"][0]) - 1]
        ek = dict(x=q["at"][0], y=q["at"][1], rot=0)          # 엔코더 누름 = 1u 키 자리
        layout.append({"matrix": rc, **place(ek)})
        if split:
            layout.append({"matrix": [rc[0] + (R if matrix else 1), rc[1]], **place(ek, mirror=True)})
    layout.sort(key=lambda e: (round(e["y"] * 2), e["x"]))
    for a in ("x", "y"):            # QMK 는 음수 좌표를 거부 (키보다 바깥에 있는 엔코더 등) → 전체를 밀어 0 이상으로
        lo = min(e[a] for e in layout)
        if lo < 0:
            for e in layout:
                e[a] = round(e[a] - lo, 3)
                if "r" + a in e:
                    e["r" + a] = round(e["r" + a] - lo, 3)
    kb = {
        "manufacturer": "splitgen", "keyboard_name": m["name"], "maintainer": "splitgen",
        "processor": proc, "bootloader": boot, "usb": {"vid": "0xFEED", "pid": "0x0001", "device_version": "0.0.1"},
        "features": {"bootmagic": True, "extrakey": True, "mousekey": True},
        "matrix_pins": side_pins["left"],
        "layouts": {"LAYOUT": {"layout": layout}},
    }
    if matrix:
        kb["diode_direction"] = "COL2ROW"
    if encs:
        kb["features"]["encoder"] = True
        kb["encoder"] = {"rotary": [{"pin_a": pin(m["signals"][q["nets"]["A"]]["left"]),
                                     "pin_b": pin(m["signals"][q["nets"]["B"]]["left"])} for q in encs]}
    if "SDA" in m["signals"]:
        kb["features"]["oled"] = True
    nled = sum(q["kind"] == "led" for q in m["parts"])
    if nled:                  # 키마다 RGB (WS2812 호환 SK6812MINI-E)
        kb["features"]["rgblight"] = True
        kb["ws2812"] = {"pin": pin(m["signals"]["RGB"]["left"])}
        kb["rgblight"] = {"led_count": nled * (2 if split else 1), "animations": {"all": True}}
        if split:
            kb["rgblight"]["split_count"] = [nled, nled]
            kb["rgblight"]["split"] = True
    if split:
        kb["split"] = {"enabled": True, "bootmagic": {"matrix": [R, 0]}, "matrix_pins": {"right": side_pins["right"]},
                       "usb_detect": {"enabled": True}}
        if "DATA" in m["signals"]:
            kb["split"]["serial"] = {"driver": serial, "pin": pin(m["signals"]["DATA"]["left"])}
        if encs:
            kb["split"]["encoder"] = {"right": {"rotary": [{"pin_a": pin(m["signals"][q["nets"]["A"]]["right"]),
                                                           "pin_b": pin(m["signals"][q["nets"]["B"]]["right"])} for q in encs]}}
    d = out_dir / "qmk" / n
    (d / "keymaps" / "default").mkdir(parents=True, exist_ok=True)
    cfg_h = ["#pragma once", ""]
    if split:     # 같은 PCB 양손이라 핀으로 손을 가릴 수 없음 → EEPROM 에 손 정보 (처음 한 번 각각 굽기)
        cfg_h += ["// 양손 같은 PCB: 처음에 왼손은 :uf2-split-left / :dfu-split-left 등으로 한 번 굽는다", "#define EE_HANDS"]
    if "SDA" in m["signals"] and proc == "RP2040":     # RP2040 I2C 핀 (ATmega 는 D1/D0 고정)
        cfg_h += ["#define I2C_DRIVER I2CD1", f"#define I2C1_SDA_PIN {pin(m['signals']['SDA']['left'])}",
                  f"#define I2C1_SCL_PIN {pin(m['signals']['SCL']['left'])}"]
    if split and "DATA" in m["signals"] and proc.startswith("STM32"):    # ChibiOS bitbang 시리얼: PAL 이벤트·대기
        (d / "halconf.h").write_text("#pragma once\n\n#define PAL_USE_CALLBACKS TRUE\n#define PAL_USE_WAIT TRUE\n\n"
                                     "#include_next <halconf.h>\n", encoding="utf-8")
    if len(cfg_h) > 2:
        (d / "config.h").write_text("\n".join(cfg_h) + "\n", encoding="utf-8")
    (d / "keyboard.json").write_text(json.dumps(kb, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    got = keycodes.layers([slot.get(id(e)) for e in layout], "qmk")     # LAYOUT 순서 그대로 (엔코더 누름 = 글자 없음)
    if got:
        layer_codes, bad = got
        keycodes.unmapped_note("QMK", bad)
    else:                               # 키 글자 없음: 시험용
        layer_codes = [[FILL[i] if i < len(FILL) else "KC_NO" for i in range(len(layout))]]
    keymap = {"keyboard": n, "keymap": "default", "layout": "LAYOUT", "layers": layer_codes}
    (d / "keymaps" / "default" / "keymap.json").write_text(json.dumps(keymap, indent=2) + "\n", encoding="utf-8")
    return n
