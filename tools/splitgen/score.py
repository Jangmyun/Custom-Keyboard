"""splitgen 점수판: 테스트 세트 결과를 객관적 지표 하나로 모으고 기록한다.

읽는 것: testdata/fidelity.json (fidelity.py), testdata/report.json (test_import.py), testdata/report_routed.json (--route)
지표 (높을수록 좋음 ↑ / 낮을수록 좋음 ↓):
  가져오기  키 포함률↑, 행·열 분할 일치율↑, 소켓 패드 맞춤(≤0.3 mm) 비율↑, MCU 핀 맞춤(≤0.3 mm) 비율↑, MCU 핀 평균 오차↓, TRRS 핀 맞춤(≤0.3 mm) 비율↑,
            부품 재현율↑ (원본에 있는 리셋·배터리·유선 TRRS 가 생성본에도 있음)
  생성      PASS / PASS* / FAIL 수, 고유 DRC 위반↓ (원본에서 물려받는 구리-가장자리 간격 제외)
  자동 배선 완전 배선 보드 비율↑, 남은 연결 합↓, 실패 넷 합↓, 총 시간↓
  배선 품질 (route_quality, 배선된 보드 합) 신호 비아 합↓, GND 스티칭 비아 합, 45° 아닌 조각 비율↓, 트랙 총 길이 m↓
결과를 표로 출력하고 testdata/score_history.md 에 한 줄 추가 (git 커밋 해시와 함께).
실행: python score.py [--note "무엇을 바꿨는지"]
"""
import argparse
import datetime
import json
import re
import subprocess
from pathlib import Path

T = Path(__file__).parent / "testdata"


def load(name):
    f = T / name
    return json.loads(f.read_text(encoding="utf-8")) if f.exists() else []


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--note", default="")
    a = ap.parse_args()
    fid = [r for r in load("fidelity.json") if "error" not in r]
    place = load("report.json")
    routed = load("report_routed.json")
    S = {}
    if fid:
        orig = sum(r["keys"]["orig"] for r in fid)
        S["키 포함률"] = sum(r["keys"]["matched"] for r in fid) / orig
        mat = [r for r in fid if not r["matrix"].get("direct")]
        S["행·열 일치율"] = sum(r["matrix"]["rows_ok"] and r["matrix"]["cols_ok"] for r in mat) / max(len(mat), 1)
        S["MCU 핀 맞춤률"] = sum(r["mcu"]["max_mm"] <= 0.3 for r in fid) / len(fid)
        S["MCU 평균 오차 mm"] = sum(r["mcu"]["mean_mm"] for r in fid) / len(fid)
        nm = [r["mcu"]["num_mm"] for r in fid if r["mcu"].get("num_mm") is not None]
        S["MCU 핀번호 일치율"] = sum(v <= 0.3 for v in nm) / max(len(nm), 1)
        tr = [r for r in fid if "trrs_pin_mm" in r["parts"]]
        S["TRRS 핀 맞춤률"] = sum(r["parts"]["trrs_pin_mm"] <= 0.3 for r in tr) / max(len(tr), 1)
        want = got = 0
        for r in fid:
            wireless = r["mcu"]["preset"] in ("supermini_nrf52840", "nice_nano_v2", "xiao_ble")
            for k in ("reset", "battery", "trrs", "encoder", "oled"):
                if k not in r["parts"]:
                    continue
                o, g = r["parts"][k]
                if o and not (k == "trrs" and wireless) and not (k == "battery" and not wireless):
                    want += 1
                    got += bool(g)
        S["부품 재현율"] = got / max(want, 1)
    if place:
        se = [r["summary"]["socket_err"] for r in place if r.get("summary", {}).get("socket_err") is not None]
        S["소켓 패드 맞춤률"] = sum(e <= 0.3 for e in se) / max(len(se), 1)
        S["생성 PASS"] = sum(r["verdict"] == "PASS" for r in place)
        S["생성 PASS*"] = sum(r["verdict"].startswith("PASS*") for r in place)
        S["생성 FAIL"] = sum(r["verdict"].startswith(("FAIL", "가져오기")) for r in place)
        uniq = 0
        for r in place:
            m = re.search(r"DRC (\d+)", r["checks"] or "")
            if m:
                kinds = re.search(r"PASS\* \((\d+): ([^)]*)\)", r["verdict"])
                n = int(m.group(1))
                if kinds and kinds.group(2).strip() == "copper_edge_clearance":
                    n = 0
                uniq += n
        S["고유 DRC 위반(근사)"] = uniq
    if routed:
        rr = [r for r in routed if r["route"]]
        left = [int(m.group(1)) for r in rr if (m := re.search(r"남은 연결 (\d+)", r["route"]))]
        fails = [len(re.findall(r"'[^']+'", m.group(1))) for r in rr if (m := re.search(r"실패 \d+ (\[[^\]]*\])", r["route"]))]
        secs = [int(m.group(1)) for r in rr if (m := re.search(r"\((\d+) s\)", r["route"]))]
        S["완전 배선 비율"] = sum(v == 0 for v in left) / max(len(left), 1)
        S["남은 연결 합"] = sum(left)
        S["실패 넷 합"] = sum(fails)
        S["배선 총 시간 s"] = sum(secs)
        q = [r["quality"] for r in rr if "tracks" in r.get("quality", {})]
        if q:
            S["신호 비아 합"] = sum(x["vias_signal"] for x in q)
            S["GND 스티칭 비아 합"] = sum(x["vias_gnd_stitch"] for x in q)
            S["45° 아닌 조각 비율"] = sum(x["off45"] for x in q) / max(sum(x["tracks"] for x in q), 1)
            S["트랙 총 길이 m"] = sum(sum(x["length_mm"].values()) for x in q) / 1000
    if not S:
        print("점수 낼 결과 없음 (test_import.py / fidelity.py 먼저)")
        return
    w = max(len(k) for k in S) + 2
    for k, v in S.items():
        print(f"{k:{w}s} {v:.3f}" if isinstance(v, float) else f"{k:{w}s} {v}")
    try:
        rev = subprocess.run(["git", "rev-parse", "--short", "HEAD"], capture_output=True, text=True, cwd=T).stdout.strip()
    except OSError:
        rev = "?"
    hist = T / "score_history.md"
    head = "| 시각 | 커밋 | " + " | ".join(S) + " | 메모 |"
    text = (hist.read_text(encoding="utf-8") if hist.exists()
            else "# splitgen 점수 기록\n\n`score.py` 가 한 줄씩 추가. 지표 설명은 score.py 머리말.\n")
    last_head = [l for l in text.splitlines() if l.startswith("| 시각 |")]
    if not last_head or last_head[-1] != head:       # 지표 구성이 바뀌면 새 표
        text += "\n" + head + "\n|" + "---|" * (len(S) + 3) + "\n"
    fmt = lambda v: f"{v:.3f}" if isinstance(v, float) else str(v)
    text += f"| {datetime.datetime.now():%m-%d %H:%M} | {rev} | " + " | ".join(fmt(v) for v in S.values()) + f" | {a.note} |\n"
    hist.write_text(text, encoding="utf-8")


if __name__ == "__main__":
    main()
