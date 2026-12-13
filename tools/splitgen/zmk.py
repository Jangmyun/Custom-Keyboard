"""모델 → ZMK 사용자 설정 저장소(zmk-config/). 무선 MCU(nice!nano 계열, XIAO nRF52840)만.

keyboards/duo34/zmk-config 와 같은 구조: build.yaml, config/west.yml, config/<n>.conf, config/<n>.keymap,
config/boards/shields/<n>/(Kconfig.shield, Kconfig.defconfig, <n>.dtsi, <n>_left/right.overlay, <n>.zmk.yml),
.github/workflows/build.yml (GitHub Actions 빌드).
- 리버서블 스플릿: 왼손·오른손 overlay 의 GPIO 는 pinmap 의 left/right 기능 그대로 (오른손은 같은 PCB를 뒤집은 것).
- 단면(유니바디 등): 스플릿 아님, shield 하나.
- 키맵은 시험용: 화면 순서대로 A–Z, 1–0 을 채우고 나머지는 &none.
이 환경에는 ZMK 빌드 도구가 없어 빌드는 검증하지 않았다 (GitHub Actions 로 빌드).
"""
import re

BOARDS = {"supermini_nrf52840": "nice_nano_v2", "nice_nano_v2": "nice_nano_v2", "xiao_ble": "seeeduino_xiao_ble"}
FILL = [f"&kp {c}" for c in "QWERTYUIOPASDFGHJKLZXCVBNM"] + [f"&kp N{d}" for d in "1234567890"]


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
    split = m["reversible"]
    keys = m["keys"]
    K = len(keys)
    u = m["layout"].get("unit", 19.05)
    u = u if isinstance(u, (int, float)) else u[1]
    matrix = m["mode"] == "matrix"
    C = len({k["col"] for k in keys}) if matrix else K
    R = len({k["row"] for k in keys}) if matrix else 1
    rc = (lambda k, right: f"RC({keys[k]['row']},{keys[k]['col'] + (C if right else 0)})") if matrix else \
        (lambda k, right: f"RC(0,{k + (K if right else 0)})")
    vrows = visual_rows(keys, u)
    map_lines = []
    seq = []
    for r in vrows:
        left = [rc(k, False) for k in r]
        right = [rc(k, True) for k in reversed(r)] if split else []
        map_lines.append("  ".join(left) + ("      " + "  ".join(right) if right else ""))
        seq += left + right
    total = len(seq)
    sh = out_dir / "zmk-config" / "config" / "boards" / "shields" / n
    sh.mkdir(parents=True, exist_ok=True)
    cfg = out_dir / "zmk-config" / "config"
    sides = ["left", "right"] if split else [None]
    shields = [f"{n}_{s}" for s in sides] if split else [n]

    (sh / "Kconfig.shield").write_text("".join(
        f"config SHIELD_{s.upper()}\n    def_bool $(shields_list_contains,{s})\n\n" for s in shields), encoding="utf-8")
    first = f"SHIELD_{shields[0].upper()}"
    defc = f"if {first}\n\nconfig ZMK_KEYBOARD_NAME\n    default \"{m['name'][:16]}\"\n\n"
    defc += "config ZMK_SPLIT_ROLE_CENTRAL\n    default y\n\nendif\n" if split else "endif\n"
    if split:
        defc += f"\nif {' || '.join('SHIELD_' + s.upper() for s in shields)}\n\nconfig ZMK_SPLIT\n    default y\n\nendif\n"
    (sh / "Kconfig.defconfig").write_text(defc, encoding="utf-8")

    kscan = ('        compatible = "zmk,kscan-gpio-matrix";\n        diode-direction = "col2row";\n        wakeup-source;\n'
             if matrix else '        compatible = "zmk,kscan-gpio-direct";\n        wakeup-source;\n')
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
}};
''', encoding="utf-8")

    for s, shield in zip(sides, shields):
        side = s or "left"
        f = lambda net: gpio(m["signals"][net][side])
        if matrix:
            rows = sorted({k["row"] for k in keys})
            cols = sorted({k["col"] for k in keys})
            body = ("    row-gpios =\n" + ",\n".join(f"            <{f(f'ROW{r}')} (GPIO_ACTIVE_HIGH | GPIO_PULL_DOWN)>"
                                                     for r in rows) + ";\n"
                    "    col-gpios =\n" + ",\n".join(f"            <{f(f'COL{c}')} GPIO_ACTIVE_HIGH>" for c in cols) + ";\n")
        else:
            body = "    input-gpios =\n" + ",\n".join(f"            <{f(f'K{k}')} (GPIO_ACTIVE_LOW | GPIO_PULL_UP)>   // K{k}"
                                                    for k in range(K)) + ";\n"
        extra = f"\n&default_transform {{\n    col-offset = <{C}>;\n}};\n" if s == "right" else ""
        what = {"left": "왼손 (부품면 F 위)", "right": "오른손 (PCB 뒤집어 B 면 위)", None: "단면"}[s]
        (sh / f"{shield}.overlay").write_text(f'/* {m["name"]} {what}. splitgen pinmap.json 기준 */\n#include "{n}.dtsi"\n\n'
                                              f"&kscan0 {{\n{body}}};\n{extra}", encoding="utf-8")

    (sh / f"{n}.zmk.yml").write_text(f'file_format: "1"\nid: {n}\nname: {m["name"]}\ntype: shield\n'
                                     f"requires: [{'pro_micro' if preset != 'xiao_ble' else 'seeed_xiao'}]\nfeatures:\n  - keys\n"
                                     + ("siblings:\n" + "".join(f"  - {s}\n" for s in shields) if split else ""), encoding="utf-8")
    binds = [FILL[i] if i < len(FILL) else "&none" for i in range(total)]
    lines, i = [], 0
    for r in vrows:
        w = len(r) * (2 if split else 1)
        lines.append(" ".join(f"{b:10s}" for b in binds[i:i + w]).rstrip())
        i += w
    (cfg / f"{n}.keymap").write_text(f'''/* {m["name"]} 시험용 키맵 — 화면 순서로 A–Z, 1–0. 실제 배열로 고쳐 쓰세요. */
#include <behaviors.dtsi>
#include <dt-bindings/zmk/keys.h>

/ {{
    keymap {{
        compatible = "zmk,keymap";
        base {{
            bindings = <
{chr(10).join(lines)}
            >;
        }};
    }};
}};
''', encoding="utf-8")
    used = {f for s in m["signals"].values() for f in s.values()}
    conf = "CONFIG_ZMK_SLEEP=y\nCONFIG_ZMK_IDLE_SLEEP_TIMEOUT=1800000\n"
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
