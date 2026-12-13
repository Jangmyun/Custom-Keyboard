"""splitgen 전체 시험을 차례로: duo34 회귀 → 프리셋 → 예제 자동 배선 → 오픈소스 보드 가져오기 [→ --route].

실행: "C:/Program Files/KiCad/10.0/bin/python.exe" test_all.py [--route]   (오픈소스 보드는 fetch_testdata.py 로 먼저 받기)
"""
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).parent
PY = sys.executable


def step(title, args):
    print(f"\n=== {title}", flush=True)
    r = subprocess.run([PY, *map(str, args)], cwd=HERE, capture_output=True, text=True, encoding="utf-8", errors="replace")
    out = [l for l in (r.stdout + r.stderr).splitlines() if "image handler" not in l]
    print("\n".join(out[-4:]))
    return r.returncode == 0


ok = all([
    step("duo34 생성", ["splitgen.py", "examples/duo34.toml"]) and step("duo34 회귀", ["regress_duo34.py"]),
    step("split36 매트릭스", ["splitgen.py", "examples/split36_matrix.toml"]),
    step("MCU 프리셋", ["test_presets.py"]),
    step("자동 배선 (예제)", ["test_router.py"]),
    step("오픈소스 보드", ["test_import.py"] + (["--route"] if "--route" in sys.argv else [])),
])
print("\n전체:", "PASS" if ok else "FAIL")
sys.exit(0 if ok else 1)
