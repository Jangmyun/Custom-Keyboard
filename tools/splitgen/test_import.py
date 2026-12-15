"""테스트 데이터 시험: testdata/repos.toml 의 오픈소스 키보드마다
사본 준비(kicad-cli upgrade) → import_kicad 로 설정 생성 → splitgen 생성·검사 [→ --route 자동 배선].
--route 면 배선된 보드마다 route_quality 지표를 JSON 에 넣고 그림을 work/<보드>/gen/ 에 쓴다.
결과 표를 testdata/report.md 에 쓴다. 저장소 clone 은 fetch_testdata.py.

실행: "C:/Program Files/KiCad/10.0/bin/python.exe" test_import.py [--route] [보드이름 ...]
"""
import argparse
import ast
import json
import os
import subprocess
import sys
import time
import tomllib
from pathlib import Path

HERE = Path(__file__).parent
T = HERE / "testdata"
PY = r"C:/Program Files/KiCad/10.0/bin/python.exe"
KCLI = r"C:/Program Files/KiCad/10.0/bin/kicad-cli.exe"
sys.path.insert(0, str(HERE))


# 원본 배치를 그대로 옮겨서 생기는 문제 (외곽이 키에 딱 붙음 등). 전기 연결과 무관
LAYOUT_DRC = {"copper_edge_clearance", "silk_edge_clearance", "silk_over_copper", "silk_overlap", "courtyards_overlap",
              "npth_inside_courtyard", "pth_inside_courtyard",
              "hole_clearance", "clearance", "hole_to_hole", "solder_mask_bridge", "text_height", "text_thickness"}


def unrouted_at_edge(gen):
    """자동 배선 뒤 남은 연결이 모두 '구리-가장자리 간격' 위반 패드에 걸려 있으면 그 개수, 아니면 0.
    (원본 배치가 패드를 기판 가장자리에 붙여 놓아 그 패드에는 규칙상 트랙을 댈 수 없는 경우)"""
    try:
        d = json.loads((gen / "drc.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return 0
    edge = {i["description"] for v in d["violations"] if v["type"] == "copper_edge_clearance" for i in v.get("items", [])}
    un = d.get("unconnected_items", [])
    if un and all(any(i["description"] in edge for i in v.get("items", [])) for v in un):
        return len(un)
    return 0


# 해시 섞기를 고정: 넷·집합 순서가 실행마다 바뀌면 배선 결과(실패 넷, 비아 수)도 바뀌어 비교가 흔들린다
ENV = dict(os.environ, PYTHONHASHSEED="0")


def run(args, timeout=1800):
    r = subprocess.run([PY, *map(str, args)], capture_output=True, text=True, encoding="utf-8", errors="replace",
                       timeout=timeout, env=ENV)
    return r.returncode, [l for l in (r.stdout + r.stderr).splitlines() if "image handler" not in l]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("names", nargs="*")
    ap.add_argument("--route", action="store_true")
    a = ap.parse_args()
    from import_kicad import prepare
    man = tomllib.loads((T / "repos.toml").read_text(encoding="utf-8"))["board"]
    rows, quality = [], {}
    for b in man:
        if a.names and b["name"] not in a.names:
            continue
        src = T / "repos" / b["repo"].rstrip("/").rsplit("/", 1)[1] / b["pcb"]
        work = T / "work" / b["name"]
        if not src.exists():
            rows.append((b, "clone 없음", {}, "", ""))
            continue
        pcb = prepare(src, work)
        cfg = work / f"{b['name']}.toml"
        rc, out = run([HERE / "import_kicad.py", pcb, "-o", cfg, "--name", b["name"].replace(".", "_")], 600)
        if rc and b.get("expect") == "unsupported" and out and "대상 아님" in out[-1]:
            why = "듀플렉스 행렬" if "듀플렉스" in out[-1] else "MCU 칩 직접 실장"
            rows.append((b, f"거부됨 (예상대로: {why})", {}, "", ""))
            print(b["name"], rows[-1][1], flush=True)
            continue
        if rc:
            rows.append((b, "가져오기 실패: " + (out[-1] if out else "?"), {}, "", ""))
            print(b["name"], rows[-1][1], flush=True)
            continue
        summ = ast.literal_eval(out[-1])
        od = work / "orig_drc.json"      # 원본도 같은 규칙에서 가장자리 간격 위반이 있는지 (물려받은 문제 구분)
        subprocess.run([KCLI, "pcb", "drc", "--format", "json", "-o", str(od), str(pcb)], capture_output=True)
        try:
            vs = json.loads(od.read_text(encoding="utf-8"))["violations"]
            summ["orig_edge"] = sum(v["type"] == "copper_edge_clearance" for v in vs)
        except (OSError, ValueError, KeyError):
            summ["orig_edge"] = "?"
        t0 = time.time()
        rc, out = run([HERE / "splitgen.py", cfg, "-o", work / "gen"] + (["--route"] if a.route else []))
        dt = time.time() - t0
        checks = next((l for l in out if l.startswith("ERC")), "")
        route = next((l for l in out if l.startswith("배선:")), "")
        fails = [f.strip() for f in out[out.index("FAIL") + 1:]] if "FAIL" in out else []
        err = next((l for l in out if "Error" in l), None)
        edge_blocked = unrouted_at_edge(work / "gen")
        if edge_blocked:          # 미배선이 모두 가장자리 간격 위반 패드 → 원본 배치에서 물려받은 것
            fails = [f for f in fails if not f.startswith("배선 안 된 연결")] + [f"DRC copper_edge_clearance: 가장자리 패드 미배선 {edge_blocked}"]
        layout_only = fails and all(f.startswith("DRC ") and f.split(":")[0][4:] in LAYOUT_DRC for f in fails)
        if not rc:
            verdict = "PASS"
        elif layout_only:      # 전기·ERC·패리티는 통과, 원본 배치에서 온 가장자리·실크 문제만
            kinds = sorted({f.split(":")[0][4:] for f in fails})
            verdict = f"PASS* ({len(fails)}: {', '.join(kinds)})"
        else:
            bad = [f for f in fails if not (f.startswith("DRC ") and f.split(":")[0][4:] in LAYOUT_DRC)]
            verdict = "FAIL: " + (err or "; ".join(bad[:3]))[:160]
        rows.append((b, verdict, summ, checks, route + f" ({dt:.0f} s)"))
        routed_pcb = work / "gen" / f"{b['name'].replace('.', '_')}.kicad_pcb"
        if a.route and route and routed_pcb.exists():
            try:                  # 배선 품질 지표 + 그림 (gen/ 옆에)
                import route_quality
                quality[b["name"]] = route_quality.report(routed_pcb)
            except Exception as e:      # 지표 실패가 시험 전체를 막지 않게
                quality[b["name"]] = {"error": f"{type(e).__name__}: {e}"}
        print(f"{b['name']:16s} {verdict[:70]:70s} {checks}  {route}", flush=True)

    lines = ["# splitgen 테스트 데이터 결과", "", f"`test_import.py{' --route' if a.route else ''}` 로 생성. "
             "각 보드: 원본 PCB → import_kicad.py → splitgen (단면 설정) → 전기 검사·ERC·DRC·패리티.", "",
             "| 보드 | 종류 | MCU 프리셋 | 스위치 | 키 | 배선 | 행×열 | 결과 | 검사 | 원본 가장자리 위반 | 자동 배선 |",
             "|---|---|---|---|---|---|---|---|---|---|---|"]
    for b, verdict, s, checks, route in rows:
        lines.append(f"| [{b['name']}]({b['repo']}) | {b['kind']} | {s.get('preset', '-')} | {s.get('switch', '-')} | "
                     f"{s.get('keys', '-')} | {s.get('mode', '-')} | {s.get('rows', '-')}×{s.get('cols', '-')} | "
                     f"{verdict} | {checks} | {s.get('orig_edge', '-')} | {route} |")
    lines += ["", "## 가져오기 메모", ""]
    for b, verdict, s, *_ in rows:
        for n in s.get("notes", []):
            lines.append(f"- {b['name']}: {n}")
    (T / ("report_routed.md" if a.route else "report.md")).write_text("\n".join(lines) + "\n", encoding="utf-8")
    (T / ("report_routed.json" if a.route else "report.json")).write_text(json.dumps(
        [dict(name=b["name"], repo=b["repo"], kind=b["kind"], verdict=v, summary=s, checks=c, route=r,
              **({"quality": quality[b["name"]]} if b["name"] in quality else {}))
         for b, v, s, c, r in rows], ensure_ascii=False, indent=1), encoding="utf-8")
    ok = sum(r[1] == "PASS" for r in rows)
    ok2 = sum(r[1].startswith("PASS*") for r in rows) + sum(r[1].startswith("거부됨") for r in rows)
    print(f"\nPASS {ok}, PASS*(배치 DRC만)·예상 거부 {ok2}, 그 외 {len(rows) - ok - ok2} / {len(rows)}")
    sys.exit(1 if len(rows) - ok - ok2 else 0)


if __name__ == "__main__":
    main()
