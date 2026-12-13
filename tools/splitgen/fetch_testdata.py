"""testdata/repos.toml 의 오픈소스 키보드 저장소를 testdata/repos/ 에 얕게 clone 한다 (이미 있으면 건너뜀).
받은 저장소는 데이터로만 쓴다 (KiCad 파일을 읽기만 하고 안의 스크립트는 실행하지 않음). 저장소에는 넣지 않는다.

실행: python fetch_testdata.py
"""
import subprocess
import tomllib
from pathlib import Path

T = Path(__file__).parent / "testdata"
man = tomllib.loads((T / "repos.toml").read_text(encoding="utf-8"))["board"]
(T / "repos").mkdir(exist_ok=True)
for url, sha in dict.fromkeys((b["repo"], b.get("commit")) for b in man):
    d = T / "repos" / url.rstrip("/").rsplit("/", 1)[1]
    if not d.exists():
        subprocess.run(["git", "clone", "-q", "--depth", "1", url, str(d)], check=True)
    head = subprocess.run(["git", "-C", str(d), "rev-parse", "HEAD"], capture_output=True, text=True).stdout.strip()
    if sha and head != sha:       # 목록에 고정한 커밋으로
        subprocess.run(["git", "-C", str(d), "fetch", "-q", "--depth", "1", "origin", sha], check=True)
        subprocess.run(["git", "-C", str(d), "checkout", "-q", sha], check=True)
    print(d.name, (sha or head)[:10])
