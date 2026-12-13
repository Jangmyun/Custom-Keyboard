"""testdata/report*.json + 생성 보드 렌더 → testdata/report.html (브라우저로 보는 결과 요약).

보드마다 testdata/work/<name>/gen/ 의 PCB 를 kicad-cli 로 위·아래 렌더해 넣는다 (없으면 만든다).
실행: python report_html.py   (test_import.py 다음)
"""
import html
import json
import subprocess
from pathlib import Path

T = Path(__file__).parent / "testdata"
KCLI = r"C:/Program Files/KiCad/10.0/bin/kicad-cli.exe"


def render(gen, name):
    pcbs = list(gen.glob("*.kicad_pcb"))
    if not pcbs:
        return []
    out = []
    for side in ("top", "bottom"):
        png = gen / f"report_{side}.png"
        if not png.exists() or png.stat().st_mtime < pcbs[0].stat().st_mtime:
            subprocess.run([KCLI, "pcb", "render", "--side", side, "-w", "900", "-h", "700", "--background", "opaque",
                            "-o", str(png), str(pcbs[0])], capture_output=True)
        if png.exists():
            out.append(png.relative_to(T).as_posix())
    return out


def main():
    data = {}
    for f, tag in (("report.json", "place"), ("report_routed.json", "route")):
        if (T / f).exists():
            for r in json.loads((T / f).read_text(encoding="utf-8")):
                data.setdefault(r["name"], {})[tag] = r
    cards = []
    for name, d in data.items():
        r = d.get("route") or d.get("place")
        s = r["summary"]
        imgs = render(T / "work" / name / "gen", name)
        ok = "ok" if r["verdict"] == "PASS" else "warn" if r["verdict"].startswith(("PASS*", "거부됨")) else "bad"
        rows = "".join(f"<tr><th>{html.escape(k)}</th><td>{html.escape(str(v))}</td></tr>" for k, v in (
            ("MCU", s.get("preset", "-")), ("스위치", s.get("switch", "-")), ("키", s.get("keys", "-")),
            ("배선 방식", f"{s.get('mode', '-')} {s.get('rows', '')}×{s.get('cols', '')}" if s else "-"),
            ("배치 검사", d.get("place", {}).get("checks", "-")), ("자동 배선", d.get("route", {}).get("route", "-") or "-"),
            ("자동 배선 검사", d.get("route", {}).get("checks", "-")), ("원본 가장자리 위반", s.get("orig_edge", "-"))))
        notes = "".join(f"<li>{html.escape(n)}</li>" for n in s.get("notes", []))
        cards.append(f'''<section class="card">
<h2><a href="{html.escape(r["repo"])}">{html.escape(name)}</a> <span class="tag">{html.escape(r["kind"])}</span>
<span class="v {ok}">{html.escape(r["verdict"])}</span></h2>
<table>{rows}</table>{f"<ul>{notes}</ul>" if notes else ""}
<div class="imgs">{"".join(f'<img src="{i}" loading="lazy">' for i in imgs)}</div>
</section>''')
    page = f'''<!doctype html><html lang="ko"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>splitgen 테스트 결과</title><style>
:root{{--bg:#f6f6f4;--fg:#222;--card:#fff;--mut:#666;--ok:#1a7f37;--warn:#9a6700;--bad:#cf222e;--line:#ddd}}
@media (prefers-color-scheme: dark){{:root{{--bg:#1e1f22;--fg:#ddd;--card:#2a2b2f;--mut:#999;--line:#3a3b40}}}}
body{{margin:0;padding:16px;background:var(--bg);color:var(--fg);font-family:system-ui,sans-serif}}
h1{{font-size:20px}} .card{{background:var(--card);border:1px solid var(--line);border-radius:8px;padding:12px 16px;margin:12px 0}}
h2{{font-size:16px;margin:4px 0 8px}} a{{color:inherit}} .tag{{font-size:12px;color:var(--mut);margin-left:6px}}
.v{{font-size:13px;margin-left:8px}} .ok{{color:var(--ok)}} .warn{{color:var(--warn)}} .bad{{color:var(--bad)}}
table{{border-collapse:collapse;font-size:13px}} th{{text-align:left;color:var(--mut);padding:2px 12px 2px 0;font-weight:500}}
ul{{font-size:13px;color:var(--mut)}} .imgs{{display:flex;flex-wrap:wrap;gap:8px;margin-top:8px}} .imgs img{{max-width:min(100%,440px);border-radius:6px}}
</style></head><body><h1>splitgen — 오픈소스 키보드 테스트 결과</h1>
<p>원본 KiCad PCB → <code>import_kicad.py</code> → splitgen 생성 (+ <code>--route</code> 자동 배선) → 전기 검사·ERC·DRC·패리티.
PASS* = 전기·ERC·패리티 통과, 원본 배치에서 물려받은 가장자리·실크 DRC 만 남음.</p>
{"".join(cards)}</body></html>'''
    (T / "report.html").write_text(page, encoding="utf-8")
    print(T / "report.html", len(cards), "boards")


if __name__ == "__main__":
    main()
