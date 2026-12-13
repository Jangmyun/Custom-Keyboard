"""MCU 프리셋 시험: 프리셋 × 리버서블/단면 × 직결/매트릭스 마다 split36 배치로 생성·검사한다.

무선 MCU(배터리 핀 있음)는 배터리+전원 스위치, 유선은 TRRS. 리셋 핀이 있으면 리셋 버튼.
MCU는 키 왼쪽 빈 자리에 세로로 둬서 배치 충돌 없이 전기 계획·회로도·패리티를 본다.
실행: "C:/Program Files/KiCad/10.0/bin/python.exe" test_presets.py [프리셋 ...]
"""
import subprocess
import sys
import tomllib
from pathlib import Path

HERE = Path(__file__).parent
sys.path.insert(0, str(HERE))
from mcu import PRESETS  # noqa: E402

PY = r"C:/Program Files/KiCad/10.0/bin/python.exe"
OUT = HERE / "examples" / "build" / "presets"
BASE = tomllib.loads((HERE / "examples" / "split36_matrix.toml").read_text(encoding="utf-8"))


def toml_value(v):
    if isinstance(v, bool):
        return "true" if v else "false"
    if isinstance(v, str):
        return f'"{v}"'
    if isinstance(v, (list, tuple)):
        return "[" + ", ".join(toml_value(x) for x in v) + "]"
    if isinstance(v, dict):
        return "{ " + ", ".join(f"{k} = {toml_value(x)}" for k, x in v.items()) + " }"
    return repr(v)


def config(preset, reversible, mode):
    p = PRESETS[preset]
    h = max(abs(y) for _, _, y, _ in p["pads"]) + 3
    parts = {}
    y = 40 + h + 4
    if p["rst"]:
        parts["reset"] = {"at": [-38.25, y]}
        y += 10
    if p["bat"]:
        parts["battery"] = {"at": [-37.0, y]}
        parts["power"] = {"at": [-35.0, y + 7]}
        y += 12
    else:
        parts["trrs"] = {"at": [-35.0, y]}
        y += 14
    name = f"{preset}-{'rev' if reversible else 'single'}-{mode}"
    lines = [f'name = "{name.replace(".", "_")}"', 'version = "test"', "", "[layout]"]
    for k in ("unit", "rows", "column_stagger", "thumbs"):
        lines.append(f"{k} = {toml_value(BASE['layout'][k])}")
    lines += ["", "[wiring]", f'mode = "{mode}"', "", "[mcu]", f'preset = "{preset}"', "at = [-35.0, 40.0]", "rotation = 0",
              "", "[parts]"] + [f"{k} = {toml_value(v)}" for k, v in parts.items()]
    lines += ["", "[board]", f"reversible = {toml_value(reversible)}",
              f"outline_boxes = [[-48.0, {40 - h:.1f}, -10.0, {y:.1f}], [-12.0, 0.0, 0.0, 40.0]]"]
    return name, "\n".join(lines) + "\n"


def main():
    presets = sys.argv[1:] or [k for k in PRESETS if k != "nice_nano_v2"]
    OUT.mkdir(parents=True, exist_ok=True)
    rows = []
    for preset in presets:
        for rev in (True, False):
            for mode in ("direct", "matrix"):
                name, text = config(preset, rev, mode)
                cfg = OUT / f"{name}.toml"
                cfg.write_text(text, encoding="utf-8")
                r = subprocess.run([PY, str(HERE / "splitgen.py"), str(cfg), "-o", str(OUT / name)],
                                   capture_output=True, text=True, encoding="utf-8", errors="replace")
                out = [l for l in (r.stdout + r.stderr).splitlines() if "image handler" not in l]
                summary = next((l for l in out if l.startswith("ERC")), "")
                verdict = "PASS" if r.returncode == 0 else next((l.strip() for l in out[::-1] if "Error" in l or "부족" in l
                                                                 or "없음" in l), out[-1] if out else "?")
                if "GPIO 부족" in verdict:
                    verdict = "SKIP " + verdict.split("ValueError: ")[-1]
                if r.returncode and verdict.startswith("FAIL"):
                    verdict = "FAIL: " + "; ".join(l.strip() for l in out[out.index("FAIL") + 1:][:3])
                jumpers = next((l.split("점퍼 ")[1].split(",")[0] for l in out if "점퍼 " in l), "-")
                rows.append((name, jumpers, summary, verdict))
                print(f"{name:34s} 점퍼 {jumpers:>2s}  {summary:45s} {verdict}", flush=True)
    bad = [r for r in rows if r[3] != "PASS" and not r[3].startswith("SKIP")]
    skip = sum(r[3].startswith("SKIP") for r in rows)
    print(f"\nPASS {len(rows) - len(bad) - skip}, SKIP(GPIO 부족) {skip}, FAIL {len(bad)}")
    sys.exit(1 if bad else 0)


if __name__ == "__main__":
    main()
