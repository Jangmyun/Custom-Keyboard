#!/bin/bash
# WSL 안에서 실행: zmk_build.sh <이름>  — ~/zmk-build/src/<이름>/{config,build.yaml} 의 대상마다 west build.
# 줄마다 "OK|FAIL <이름> <board> <shield> <uf2 바이트|로그 경로>" 를 출력. 빌드 폴더는 지우고 실패 로그만 남긴다.
# KEEP=1 이면 펌웨어를 ~/zmk-build/out/<이름>/<shield 또는 board>.uf2 로 남긴다 (fw_build.py 가 꺼냄).
NAME=$1
B=~/zmk-build; . $B/.venv/bin/activate
export ZEPHYR_SDK_INSTALL_DIR=$B/zephyr-sdk-0.16.8
W=$B/src/$NAME; O=$B/out/$NAME; rm -rf $O; mkdir -p $O
cd $B/ws
python3 - "$W/build.yaml" <<'P' > $O/targets
import sys, re
cur = {}
for line in open(sys.argv[1]):
    m = re.match(r"\s*-?\s*(board|shield):\s*(.+)", line)
    if not m:
        continue
    if line.lstrip().startswith("-") and cur:
        print(cur.get("board", ""), cur.get("shield", "")); cur = {}
    cur[m.group(1)] = m.group(2).strip()
if cur:
    print(cur.get("board", ""), cur.get("shield", ""))
P
while read board shield; do
  t=${shield:-$board}; d=$O/$t
  if west build -p -s zmk/app -d $d -b $board -- -DZMK_CONFIG=$W/config ${shield:+-DSHIELD=$shield} > $d.log 2>&1 < /dev/null \
     && [ -f $d/zephyr/zmk.uf2 ]; then
    echo "OK $NAME $board $t $(stat -c %s $d/zephyr/zmk.uf2)"; rm -f $d.log
    [ -n "$KEEP" ] && cp $d/zephyr/zmk.uf2 $O/$t.uf2
  else
    echo "FAIL $NAME $board $t $d.log"
  fi
  rm -rf $d
done < $O/targets
