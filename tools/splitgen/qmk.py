"""모델 → QMK 키보드 폴더(qmk/<name>/: keyboard.json + keymaps/default/keymap.json). 유선 MCU 용.

- keyboard.json (QMK data-driven): 프로세서·부트로더, 매트릭스(행·열) 또는 직결 핀, 다이오드 방향 COL2ROW.
- 스플릿(리버서블): split.enabled, 시리얼 = TRRS DATA 핀(양손 같은 GPIO), 오른손 핀은 split.matrix_pins.right
  (같은 PCB를 뒤집은 것이라 핀 이름이 다르다). 왼손·오른손 판정은 EE_HANDS (각각 한 번 handedness 를 굽는다).
- LAYOUT 은 왼손 그대로 + 오른손 거울 배치, 키맵은 시험용 A–Z, 1–0.
이 환경에는 QMK 빌드 도구가 없어 컴파일은 검증하지 않았다 (`qmk compile`).
"""
import json

TARGETS = {
    "pro_micro": ("atmega32u4", "caterina", "bitbang"),
    "rp2040_pro_micro": ("RP2040", "rp2040", "vendor"),
    "xiao_rp2040": ("RP2040", "rp2040", "vendor"),
    "pico": ("RP2040", "rp2040", "vendor"),
    "rp2040_zero": ("RP2040", "rp2040", "vendor"),
    "blackpill": ("STM32F411", "stm32-dfu", "usart"),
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
    split = m["reversible"]
    u = m["layout"].get("unit", 19.05)
    u = u if isinstance(u, (int, float)) else u[1]
    matrix = m["mode"] == "matrix"
    rows = sorted({k["row"] for k in keys}) if matrix else [0]
    cols = sorted({k["col"] for k in keys}) if matrix else list(range(K))
    R = len(rows)
    side_pins = {}
    for side in ("left", "right") if split else ("left",):
        f = lambda net: pin(m["signals"][net][side])
        if matrix:
            side_pins[side] = {"rows": [f(f"ROW{r}") for r in rows], "cols": [f(f"COL{c}") for c in cols]}
        else:
            side_pins[side] = {"direct": [[f(f"K{k}") for k in range(K)]]}
    x0 = min(k["x"] for k in keys)
    y0 = min(k["y"] for k in keys)
    width = (max(k["x"] for k in keys) - x0) / u + 1
    layout = []
    for k, key in enumerate(keys):
        rc = [rows.index(key["row"]), cols.index(key["col"])] if matrix else [0, k]
        e = {"matrix": rc, "x": round((key["x"] - x0) / u, 3), "y": round((key["y"] - y0) / u, 3)}
        if key["rot"]:
            e.update(r=-key["rot"], rx=e["x"] + 0.5, ry=e["y"] + 0.5)
        layout.append(e)
    if split:
        for k, key in enumerate(keys):
            rc = [R + rows.index(key["row"]), cols.index(key["col"])] if matrix else [1, k]
            e = {"matrix": rc, "x": round(width + 1.5 + (width - 1) - (key["x"] - x0) / u, 3),
                 "y": round((key["y"] - y0) / u, 3)}
            if key["rot"]:
                e.update(r=key["rot"], rx=e["x"] + 0.5, ry=e["y"] + 0.5)
            layout.append(e)
    layout.sort(key=lambda e: (round(e["y"] * 2), e["x"]))
    kb = {
        "manufacturer": "splitgen", "keyboard_name": m["name"], "maintainer": "splitgen",
        "processor": proc, "bootloader": boot, "usb": {"vid": "0xFEED", "pid": "0x0001", "device_version": "0.0.1"},
        "features": {"bootmagic": True, "extrakey": True, "mousekey": True},
        "matrix_pins": side_pins["left"],
        "layouts": {"LAYOUT": {"layout": layout}},
    }
    if matrix:
        kb["diode_direction"] = "COL2ROW"
    if split:
        kb["split"] = {"enabled": True, "bootmagic": {"matrix": [R, 0]}, "matrix_pins": {"right": side_pins["right"]},
                       "usb_detect": {"enabled": True}}
        if "DATA" in m["signals"]:
            kb["split"]["serial"] = {"driver": serial, "pin": pin(m["signals"]["DATA"]["left"])}
    d = out_dir / "qmk" / n
    (d / "keymaps" / "default").mkdir(parents=True, exist_ok=True)
    if split:     # 같은 PCB 양손이라 핀으로 손을 가릴 수 없음 → EEPROM 에 손 정보 (처음 한 번 각각 굽기)
        (d / "config.h").write_text("#pragma once\n\n// 양손 같은 PCB: 처음에 왼손은 :uf2-split-left / :dfu-split-left 등으로 한 번 굽는다\n"
                                    "#define EE_HANDS\n", encoding="utf-8")
    (d / "keyboard.json").write_text(json.dumps(kb, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    keymap = {"keyboard": n, "keymap": "default", "layout": "LAYOUT",
              "layers": [[FILL[i] if i < len(FILL) else "KC_NO" for i in range(len(layout))]]}
    (d / "keymaps" / "default" / "keymap.json").write_text(json.dumps(keymap, indent=2) + "\n", encoding="utf-8")
    return n
