"""배선 편집기(route_edit.py) 시험: 생성 + 자동 배선 → 넷 하나 지우고 반자동 잇기 → 비아 낀 직접 그리기 →
간격 거부 → 되돌리기·다시 → '내 배선 유지' 다시 생성에서 편집한 트랙이 남는지 → kicad-cli DRC 0 / 미연결 0 + 거버.

실행 (자동 배선을 두 번 돌리므로 배선 잠금 아래에서): "C:/Program Files/KiCad/10.0/bin/python.exe" test_route_edit.py [예제 이름]
출력: examples/build/<이름>_edit/
"""
import subprocess
import sys
import time
import tomllib
from pathlib import Path

HERE = Path(__file__).parent
sys.path.insert(0, str(HERE))
KPY = sys.executable

import pcbnew  # noqa: E402

import router  # noqa: E402
import route_edit as E  # noqa: E402

fails = []


def ok(cond, what):
    print(("  OK   " if cond else "  FAIL ") + what, flush=True)
    if not cond:
        fails.append(what)


def gen(cfg, out, keep=False):
    t0 = time.time()
    args = [KPY, "-u", str(HERE / "splitgen.py"), str(cfg), "-o", str(out), "--route", "--no-check"] + (["--keep-routes"] if keep else [])
    r = subprocess.run(args, capture_output=True, text=True, encoding="utf-8", errors="replace")
    lines = [l for l in r.stdout.splitlines() if l.startswith(("배선:", "사용자 트랙"))]
    print(f"  생성{' (내 배선 유지)' if keep else ''}: {time.time() - t0:.0f} s · " + " · ".join(lines), flush=True)
    return r.returncode


def op(pcb, name, **body):
    res = E.apply(pcb, name, body)
    t = res.get("timing", {})
    print(f"    {name}: {res.get('msg') or '거부: ' + res.get('error', '')}  [{t.get('total', 0):.2f} s"
          + (f", 격자 {t['grid']} s{' 캐시' if t.get('grid_cached') else ''}" if "grid" in t else "") + "]", flush=True)
    return res


def octo(a, b):
    dx, dy = b[0] - a[0], b[1] - a[1]
    if abs(dx) < 1e-4 or abs(dy) < 1e-4 or abs(abs(dx) - abs(dy)) < 1e-4:
        return [[], [(a[0], b[1]), (b[0], a[1])]]          # 곧은 길 + 직각으로 꺾는 두 가지
    m = min(abs(dx), abs(dy))
    sx, sy = (1 if dx > 0 else -1), (1 if dy > 0 else -1)
    diag = (a[0] + sx * m, a[1] + sy * m)
    line = (b[0] - sx * m, a[1]) if abs(dx) > abs(dy) else (a[0], b[1] - sy * m)
    return [[diag], [line]]


def counts(pcb):
    return E.state(pcb)["counts"]


def main():
    ex = sys.argv[1] if len(sys.argv) > 1 else "duo34"
    cfg = HERE / "examples" / f"{ex}.toml"
    name = tomllib.loads(cfg.read_text(encoding="utf-8"))["name"]
    out = HERE / "examples" / "build" / f"{name}_edit"
    pcb = out / f"{name}.kicad_pcb"
    for f in (out / ".route_edit").glob("*") if (out / ".route_edit").is_dir() else []:
        f.unlink()
    print(f"[1] {ex}: 생성 + 자동 배선 → {out}")
    ok(gen(cfg, out) == 0, "splitgen --route")
    st = E.state(pcb)
    ok(st["unconnected"] == 0 and not st["ratsnest"], f"배선 뒤 남은 연결 0 (상태 {st['timing']['state']} s, 트랙 {st['counts']['tracks']}, 비아 {st['counts']['vias']})")

    print("[2] 넷 하나 지우고 반자동 잇기")
    nets = sorted({t[1] for t in st["tracks"]} - set(router.POWER), key=lambda n: -sum(t[1] == n for t in st["tracks"]))
    net = nets[0]
    op(pcb, "delete_net", net=net)
    st = E.state(pcb)
    edges = [e for e in st["ratsnest"] if e["net"] == net]
    ok(len(edges) >= 1 and st["unconnected"] == len(st["ratsnest"]), f"{net} 지움 → 남은 연결 {st['unconnected']} (래츠네스트 {len(st['ratsnest'])})")
    for e in edges:
        r = op(pcb, "connect", a=e["pa"], b=e["pb"])
        ok(r["ok"], f"반자동 잇기 {net}")
    c = counts(pcb)
    ok(c["unconnected"] == 0 and c["user_tracks"] > 0, f"다시 이음: 남은 연결 0, 내 배선 트랙 {c['user_tracks']}")
    r = op(pcb, "connect", a=edges[0]["pa"], b=edges[0]["pb"])
    ok(not r["ok"] and "이미" in r["error"], "이미 이어진 패드는 거부")

    print("[3] 직접 그리기 (트랙 + 비아 + 트랙)")
    st = E.state(pcb)
    pads = {p["id"]: p for p in st["pads"]}
    drawn = False
    for net2 in nets[1:]:
        op(pcb, "delete_net", net=net2)
        st = E.state(pcb)
        for e in [e for e in st["ratsnest"] if e["net"] == net2]:
            a, b = pads[e["pa"]], pads[e["pb"]]
            for L1 in ([0, 1] if "F" in a["layer"] and "B" in a["layer"] else [0 if "F" in a["layer"] else 1]):
                L2 = 1 - L1
                if ("F" if L2 == 0 else "B") not in b["layer"]:
                    continue
                for mids in octo((a["x"], a["y"]), (b["x"], b["y"])):
                    if not mids:
                        continue
                    m = mids[0]
                    pts = [[a["x"], a["y"], L1], [m[0], m[1], L1], [m[0], m[1], L2], [b["x"], b["y"], L2]]
                    r = E.apply(pcb, "draw", dict(pts=pts))
                    if r["ok"]:
                        print(f"    draw: {r['msg']} [{r['timing']['total']:.2f} s]")
                        drawn = True
                        break
                if drawn:
                    break
            if drawn:
                break
        if drawn:
            for e in E.state(pcb)["ratsnest"]:      # 이 넷의 나머지는 반자동으로
                op(pcb, "connect", a=e["pa"], b=e["pb"])
            break
        op(pcb, "undo")                              # 그릴 자리가 없으면 넷을 되살리고 다음 넷
    ok(drawn, "트랙 - 비아 - 트랙 그리기 성공")
    c = counts(pcb)
    ok(c["unconnected"] == 0 and c["user_vias"] >= 1, f"그린 뒤 남은 연결 0, 내 비아 {c['user_vias']}")

    print("[4] 간격 거부")
    st = E.state(pcb)
    sig = [p for p in st["pads"] if p["net"] and not p["npth"] and p["net"] not in router.POWER and "F" in p["layer"]]
    a = sig[0]
    other = min((p for p in st["pads"] if p["net"] and p["net"] != a["net"] and "F" in p["layer"] and not p["npth"]),
                key=lambda p: (p["x"] - a["x"]) ** 2 + (p["y"] - a["y"]) ** 2)
    go = [(a["x"], a["y"])] + octo((a["x"], a["y"]), (other["x"], other["y"]))[0] + [(other["x"], other["y"])]
    back = go[::-1][1:]
    pts = [[x, y, 0] for x, y in go + back]
    r = op(pcb, "draw", pts=pts)
    ok(not r["ok"] and r["at"] is not None and r["seg"] is not None and "간격" in r["error"],
       f"다른 넷 패드({other['ref']}.{other['num']})를 지나는 조각 거부: {r.get('error')} @ {r.get('at')} 조각 {r.get('seg')}")
    r = op(pcb, "draw", pts=[[a["x"], a["y"], 0], [a["x"] + 1.0, a["y"] + 0.3, 0]])
    ok(not r["ok"] and ("45" in r["error"] or "끝점" in r["error"]), "0/45/90° 아닌 조각·끝점 거부")
    r = E.apply(pcb, "draw", dict(pts=[["x", 1, 0], [2, 3, 0]]))
    ok(not r["ok"], "수가 아닌 좌표 거부")
    r = E.apply(pcb, "connect", dict(a="00000000-0000-0000-0000-000000000000", b=a["id"]))
    ok(not r["ok"] and "없음" in r["error"], "없는 패드 UUID 거부")
    r = E.apply(pcb, "delete", dict(uuids=["nope"]))
    ok(not r["ok"], "없는 트랙 UUID 거부")

    print("[5] 되돌리기·다시")
    c1 = counts(pcb)
    tr = next(t for t in E.state(pcb)["tracks"] if not t[-1])
    op(pcb, "delete", uuids=[tr[0]])
    c2 = counts(pcb)
    ok(c2["tracks"] == c1["tracks"] - 1, "트랙 하나 지움")
    op(pcb, "undo")
    ok(counts(pcb) == c1, "되돌리기 → 지우기 전과 같음")
    op(pcb, "redo")
    ok(counts(pcb) == c2, "다시 → 지운 뒤와 같음")
    op(pcb, "undo")
    ok(counts(pcb) == c1 and E.history(pcb)[1] == 1, "다시 되돌림 (다시하기 1)")

    print("[6] '내 배선 유지' 로 다시 생성")
    user = router.user_items(pcb)
    ok(gen(cfg, out, keep=True) == 0, "splitgen --route --keep-routes")
    after = router.user_items(pcb)
    ok(len(after) == len(user), f"편집한 내 트랙·비아 {len(user)} → {len(after)} 남음")
    c = counts(pcb)
    ok(c["unconnected"] == 0, f"다시 생성 뒤 남은 연결 0 (트랙 {c['tracks']}, 비아 {c['vias']})")
    ok(E.history(pcb) == (0, 0), "편집기 밖에서 바뀐 보드 → 되돌리기 기록 비움")

    print("[7] DRC/거버 다시 (route_edit check)")
    t0 = time.time()
    passed = E.check(pcb)
    ok(passed, f"kicad-cli ERC·DRC·패리티 0, 미연결 0 ({time.time() - t0:.0f} s)")
    ok((out / f"{name}_gerber.zip").is_file(), "거버 zip")
    b = pcbnew.LoadBoard(str(pcb))
    ok(all(not router.is_auto(t) for t in b.GetTracks() if t.GetNetname() == net), f"{net} 트랙은 모두 내 배선 (그룹 밖)")

    print("\n" + ("모두 통과" if not fails else f"실패 {len(fails)}: " + "; ".join(fails)))
    sys.exit(1 if fails else 0)


if __name__ == "__main__":
    main()
