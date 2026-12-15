"""모델 → ZMK 사용자 설정 저장소(zmk-config/). 무선 MCU(nice!nano 계열, XIAO nRF52840)만.

keyboards/duo34/zmk-config 와 같은 구조: build.yaml, config/west.yml, config/<n>.conf, config/<n>.keymap,
config/boards/shields/<n>/(Kconfig.shield, Kconfig.defconfig, <n>.dtsi, <n>_left/right.overlay, <n>.zmk.yml),
.github/workflows/build.yml (GitHub Actions 빌드).
- 리버서블 스플릿: 왼손·오른손 overlay 의 GPIO 는 pinmap 의 left/right 기능 그대로 (오른손은 같은 PCB를 뒤집은 것).
- 단면(유니바디 등): 스플릿 아님, shield 하나.
- 키맵: 키에 글자(label, KLE 레전드)가 있으면 keycodes.py 로 키코드 (label2 가 있거나 층 키가 있으면 층 더).
  스플릿 오른손은 label_r / label2_r. 글자가 하나도 없으면 시험용: 화면 순서대로 A–Z, 1–0, 나머지 &none.
이 환경에는 ZMK 빌드 도구가 없어 빌드는 검증하지 않았다 (GitHub Actions 로 빌드).
"""
import re

import keycodes
from model import fw_split

BOARDS = {"supermini_nrf52840": "nice_nano_v2", "nice_nano_v2": "nice_nano_v2", "xiao_ble": "seeeduino_xiao_ble"}
FILL = [f"&kp {c}" for c in "QWERTYUIOPASDFGHJKLZXCVBNM"] + [f"&kp N{d}" for d in "1234567890"]



def bt_name(name):
    """블루투스 장치 이름: Zephyr 는 BUILD_ASSERT(길이 < BT_DEVICE_NAME_MAX=16) → UTF-8 15바이트까지 (글자 중간에서 안 자름)."""
    out = ""
    for ch in name:
        if len((out + ch).encode("utf-8")) > 15:
            break
        out += ch
    return out

def gpio(f):
    m = re.match(r"P(\d)\.(\d\d)$", f)
    return f"&gpio{m.group(1)} {int(m.group(2))}"


def visual_rows(keys, u):
    """키 번호를 화면 줄로: y 로 정렬해 반 u 넘게 벌어지면 새 줄, 줄 안은 x 순."""
    order = sorted(range(len(keys)), key=lambda k: keys[k]["y"])
    rows, last = [], None
    for k in order:
        if last is None or keys[k]["y"] - last > u / 2:
            rows.append([])
        rows[-1].append(k)
        last = keys[k]["y"]
    return [sorted(r, key=lambda k: keys[k]["x"]) for r in rows]


def write(m, out_dir):
    preset = m["mcu"]["preset"]
    if preset not in BOARDS:
        return None
    n = m["name"].lower().replace("-", "_")
    N = n.upper()
    split, m = fw_split(m)              # 리버서블 또는 거울 스플릿 (board.split = "mirror")
    keys = m["keys"]
    K = len(keys)
    u = m["layout"].get("unit", 19.05)
    u = u if isinstance(u, (int, float)) else u[1]
    matrix = m["mode"] == "matrix"
    sig = m["signals"]
    rows_all = sorted(int(n[3:]) for n in sig if re.match(r"ROW\d+$", n))
    cols_all = sorted(int(n[3:]) for n in sig if re.match(r"COL\d+$", n))
    encs = [q for q in m["parts"] if q["kind"] == "encoder"]
    enc_sw = [q for q in encs if q["nets"].get("S1", "").startswith("COL")]          # 매트릭스 안 누름
    enc_direct = [q for q in encs if q not in enc_sw]                                  # GPIO 누름
    C = len(cols_all) if matrix else K + len(enc_direct)
    R = len(rows_all) if matrix else 1
    rc = (lambda k, right: f"RC({rows_all.index(keys[k]['row'])},{cols_all.index(keys[k]['col']) + (C if right else 0)})") \
        if matrix else (lambda k, right: f"RC(0,{k + (C if right else 0)})")     # 오른손 col-offset = C 와 맞춤
    vrows = visual_rows(keys, u)
    map_lines = []
    seq = []
    slots = []                          # 바인딩 자리마다 키 글자 (transform 순서와 같게)
    cx = (min(k["x"] for k in keys) + max(k["x"] for k in keys)) / 2
    for r in vrows:
        left = [rc(k, False) for k in r]
        right = [rc(k, True) for k in reversed(r)] if split else []
        map_lines.append("  ".join(left) + ("      " + "  ".join(right) if right else ""))
        seq += left + right
        slots += [keycodes.slot(keys[k], False if split else keys[k]["x"] > cx) for k in r]
        slots += [keycodes.slot(keys[k], True, mirrored=True) for k in reversed(r)] if split else []
    total = len(seq)
    sh = out_dir / "zmk-config" / "config" / "boards" / "shields" / n
    sh.mkdir(parents=True, exist_ok=True)
    cfg = out_dir / "zmk-config" / "config"
    sides = ["left", "right"] if split else [None]
    shields = [f"{n}_{s}" for s in sides] if split else [n]

    (sh / "Kconfig.shield").write_text("".join(
        f"config SHIELD_{s.upper()}\n    def_bool $(shields_list_contains,{s})\n\n" for s in shields), encoding="utf-8")
    first = f"SHIELD_{shields[0].upper()}"
    defc = f"if {first}\n\nconfig ZMK_KEYBOARD_NAME\n    default \"{bt_name(m['name'])}\"\n\n"
    defc += "config ZMK_SPLIT_ROLE_CENTRAL\n    default y\n\nendif\n" if split else "endif\n"
    if split:
        defc += f"\nif {' || '.join('SHIELD_' + s.upper() for s in shields)}\n\nconfig ZMK_SPLIT\n    default y\n\nendif\n"
    (sh / "Kconfig.defconfig").write_text(defc, encoding="utf-8")

    kscan = ('        compatible = "zmk,kscan-gpio-matrix";\n        diode-direction = "col2row";\n        wakeup-source;\n'
             if matrix else '        compatible = "zmk,kscan-gpio-direct";\n        wakeup-source;\n')
    enc_nodes = ""
    sides_e = ["left", "right"] if split else ["left"]
    for i, q in enumerate(encs):
        for sd in sides_e:
            enc_nodes += (f"\n    enc{i}_{sd}: encoder_{i}_{sd} {{\n        compatible = \"alps,ec11\";\n        steps = <80>;\n"
                          f"        status = \"disabled\";\n    }};\n")
    if encs:
        refs = " ".join(f"&enc{i}_{sd}" for i in range(len(encs)) for sd in sides_e)
        enc_nodes += (f"\n    sensors: sensors {{\n        compatible = \"zmk,keymap-sensors\";\n        sensors = <{refs}>;\n"
                      f"        triggers-per-rotation = <20>;\n    }};\n")
    extra_rc = []
    for q in enc_sw:                 # 매트릭스 누름: 다이오드 행 = DE 부품의 1번 넷
        d = next(x for x in m["parts"] if x["kind"] == "diode" and x["nets"].get("2") == q["nets"]["S2"])
        r, c = rows_all.index(int(d["nets"]["1"][3:])), cols_all.index(int(q["nets"]["S1"][3:]))
        extra_rc.append(f"RC({r},{c})")
        if split:
            extra_rc.append(f"RC({r},{c + C})")
    for j, q in enumerate(enc_direct):
        extra_rc.append(f"RC(0,{K + j})")
        if split:
            extra_rc.append(f"RC(0,{K + j + C})")
    if extra_rc:
        map_lines.append("  ".join(extra_rc))
        total += len(extra_rc)
    (sh / f"{n}.dtsi").write_text(f'''/* {m["name"]} — splitgen 이 만든 ZMK shield. 키 {K}개{" (한쪽)" if split else ""}, {"매트릭스 " + str(R) + "×" + str(C) if matrix else "직결"} */
#include <dt-bindings/zmk/matrix_transform.h>

/ {{
    chosen {{
        zmk,kscan = &kscan0;
        zmk,matrix-transform = &default_transform;
    }};

    default_transform: keymap_transform_0 {{
        compatible = "zmk,matrix-transform";
        columns = <{C * (2 if split else 1)}>;
        rows = <{R}>;
        map = <
{chr(10).join(map_lines)}
        >;
    }};

    kscan0: kscan {{
{kscan}    }};
{enc_nodes}}};
''', encoding="utf-8")

    for s, shield in zip(sides, shields):
        side = s or "left"
        f = lambda net: gpio(m["signals"][net][side])
        if matrix:
            rows, cols = rows_all, cols_all
            body = ("    row-gpios =\n" + ",\n".join(f"            <{f(f'ROW{r}')} (GPIO_ACTIVE_HIGH | GPIO_PULL_DOWN)>"
                                                     for r in rows) + ";\n"
                    "    col-gpios =\n" + ",\n".join(f"            <{f(f'COL{c}')} GPIO_ACTIVE_HIGH>" for c in cols) + ";\n")
        else:
            items = ([(f(f'K{k}'), f"K{k}") for k in range(K)]
                     + [(f(q['nets']['S1']), f"{q['ref']} 누름") for q in enc_direct])
            # 쉼표·세미콜론은 주석 앞에 (주석 뒤에 붙으면 devicetree 가 구분자를 못 본다)
            body = "    input-gpios =\n" + "".join(
                f"            <{g} (GPIO_ACTIVE_LOW | GPIO_PULL_UP)>{';' if i == len(items) - 1 else ','}   // {c}\n"
                for i, (g, c) in enumerate(items))
        extra = f"\n&default_transform {{\n    col-offset = <{C}>;\n}};\n" if s == "right" else ""
        for i, q in enumerate(encs):                 # 엔코더 A·B (이 손 GPIO)
            extra += (f"\n&enc{i}_{side} {{\n    a-gpios = <{f(q['nets']['A'])} (GPIO_ACTIVE_HIGH | GPIO_PULL_UP)>;\n"
                      f"    b-gpios = <{f(q['nets']['B'])} (GPIO_ACTIVE_HIGH | GPIO_PULL_UP)>;\n    status = \"okay\";\n}};\n")
        if "SDA" in sig:                             # OLED (SSD1306 128x32, I2C 0x3C) — 핀은 splitgen 배정 그대로
            def psel(fn_):
                mm = re.match(r"P(\d)\.(\d\d)$", sig[fn_][side])
                return f"{mm.group(1)}, {int(mm.group(2))}"
            extra += f"""
&pinctrl {{
    i2c0_default: i2c0_default {{
        group1 {{ psels = <NRF_PSEL(TWIM_SDA, {psel('SDA')})>, <NRF_PSEL(TWIM_SCL, {psel('SCL')})>; }};
    }};
    i2c0_sleep: i2c0_sleep {{
        group1 {{ psels = <NRF_PSEL(TWIM_SDA, {psel('SDA')})>, <NRF_PSEL(TWIM_SCL, {psel('SCL')})>; low-power-enable; }};
    }};
}};

&i2c0 {{
    status = "okay";
    compatible = "nordic,nrf-twim";
    pinctrl-0 = <&i2c0_default>;
    pinctrl-1 = <&i2c0_sleep>;
    pinctrl-names = "default", "sleep";
    oled: ssd1306@3c {{
        compatible = "solomon,ssd1306fb";
        reg = <0x3c>;
        width = <128>;
        height = <32>;
        segment-offset = <0>;
        page-offset = <0>;
        display-offset = <0>;
        multiplex-ratio = <31>;
        segment-remap;
        com-invdir;
        com-sequential;
        prechargep = <0x22>;
    }};
}};

/ {{ chosen {{ zephyr,display = &oled; }}; }};
"""
        what = {"left": "왼손 (부품면 F 위)", "right": "오른손 (PCB 뒤집어 B 면 위)" if m["reversible"] else "오른손 (왼손 거울 PCB, 같은 GPIO)", None: "단면"}[s]
        (sh / f"{shield}.overlay").write_text(f'/* {m["name"]} {what}. splitgen pinmap.json 기준 */\n#include "{n}.dtsi"\n\n'
                                              f"&kscan0 {{\n{body}}};\n{extra}", encoding="utf-8")

    (sh / f"{n}.zmk.yml").write_text(f'file_format: "1"\nid: {n}\nname: {m["name"]}\ntype: shield\n'
                                     f"requires: [{'pro_micro' if preset != 'xiao_ble' else 'seeed_xiao'}]\nfeatures:\n  - keys\n"
                                     + ("siblings:\n" + "".join(f"  - {s}\n" for s in shields) if split else ""), encoding="utf-8")
    slots += [None] * len(extra_rc)     # 엔코더 누름 자리: 글자 없음
    got = keycodes.layers(slots, "zmk")
    if got:                             # 키 글자(KLE 레전드·label)로 만든 키맵
        layer_binds, bad = got
        keycodes.unmapped_note("ZMK", bad)
        head = f"{m['name']} 기본 키맵 — 키 글자(label/label2)에서 만듦. 못 바꾼 글자·글자 없는 키는 &none."
    else:                               # 글자 없음: 시험용
        layer_binds = [[FILL[i] if i < len(FILL) else "&none" for i in range(total)]]
        head = f"{m['name']} 시험용 키맵 — 화면 순서로 A–Z, 1–0. 실제 배열로 고쳐 쓰세요."
    nsens = len(encs) * (2 if split else 1)
    sensor_b = ("\n            sensor-bindings = <" + " ".join(["&inc_dec_kp C_VOL_UP C_VOL_DN"] * nsens) + ">;") if encs else ""
    nodes = []
    for li, binds in enumerate(layer_binds):
        wd = max(10, max(len(b) for b in binds))
        lines, i = [], 0
        for r in vrows:
            w = len(r) * (2 if split else 1)
            lines.append(" ".join(f"{b:{wd}s}" for b in binds[i:i + w]).rstrip())
            i += w
        if extra_rc:
            lines.append(" ".join(f"{b:{wd}s}" for b in binds[i:i + len(extra_rc)]).rstrip())
        nodes.append(f'''        {"base" if li == 0 else f"layer_{li}"} {{
            bindings = <
{chr(10).join(lines)}
            >;{sensor_b}
        }};''')
    (cfg / f"{n}.keymap").write_text(f'''/* {head} */
#include <behaviors.dtsi>
#include <dt-bindings/zmk/keys.h>
/ {{
    keymap {{
        compatible = "zmk,keymap";
{chr(10).join(nodes)}
    }};
}};
''', encoding="utf-8")
    used = {f for s in m["signals"].values() for f in s.values()}
    conf = "CONFIG_ZMK_SLEEP=y\nCONFIG_ZMK_IDLE_SLEEP_TIMEOUT=1800000\n"
    if encs:
        conf += "CONFIG_EC11=y\nCONFIG_EC11_TRIGGER_GLOBAL_THREAD=y\n"
    if "SDA" in sig:
        conf += "CONFIG_ZMK_DISPLAY=y\n"
    if used & {"P0.09", "P0.10"}:
        conf = "# P0.09 / P0.10 (NFC 핀)을 일반 GPIO로\nCONFIG_NFCT_PINS_AS_GPIOS=y\n\n" + conf
    (cfg / f"{n}.conf").write_text(conf, encoding="utf-8")
    (cfg / "west.yml").write_text('''manifest:
  remotes:
    - name: zmkfirmware
      url-base: https://github.com/zmkfirmware
  projects:
    - name: zmk
      remote: zmkfirmware
      revision: v0.3
      import: app/west.yml
  self:
    path: config
''', encoding="utf-8")
    board = BOARDS[preset]
    (out_dir / "zmk-config" / "build.yaml").write_text("include:\n" + "".join(
        f"  - board: {board}\n    shield: {s}\n" for s in shields + ["settings_reset"]), encoding="utf-8")
    wf = out_dir / "zmk-config" / ".github" / "workflows"
    wf.mkdir(parents=True, exist_ok=True)
    (wf / "build.yml").write_text("on: [push, pull_request, workflow_dispatch]\n\njobs:\n  build:\n"
                                  "    uses: zmkfirmware/zmk/.github/workflows/build-user-config.yml@v0.3\n", encoding="utf-8")
    return shields
