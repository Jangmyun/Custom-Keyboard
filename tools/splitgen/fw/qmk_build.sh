#!/bin/bash
# WSL 안에서 실행: qmk_build.sh <이름>  — ~/qmk-build/src/<이름>/<키보드> 마다 keyboards/splitgen/ 에 넣고 make.
# 줄마다 "OK|FAIL <이름> <MCU> <키보드> <펌웨어 바이트|로그 경로>". 빌드 산출물·키보드 폴더는 지운다.
# KEEP=1 이면 펌웨어 파일(.hex/.uf2/.bin)을 ~/qmk-build/out/<이름>/ 에 남긴다 (fw_build.py 가 꺼냄).
NAME=$1
B=~/qmk-build; . $B/.venv/bin/activate
for d in $(find $B/toolchains -maxdepth 3 -name bin -type d); do PATH=$d:$PATH; done
PATH=$B/bin:$PATH
export PATH
Q=$B/qmk_firmware; O=$B/out/$NAME; rm -rf $O; mkdir -p $O $Q/keyboards/splitgen
cd $Q
for src in $B/src/$NAME/*/; do
  kb=$(basename $src); dst=$Q/keyboards/splitgen/$kb
  rm -rf $dst; cp -r $src $dst
  mcu=$(python3 -c "import json;print(json.load(open('$dst/keyboard.json')).get('processor','?'))")
  if make -j12 splitgen/$kb:default > $O/$kb.log 2>&1 < /dev/null; then
    f=$(ls splitgen_${kb}_default.{hex,uf2,bin} 2>/dev/null | head -1)
    echo "OK $NAME $mcu $kb $(stat -c %s $f)"; rm -f $O/$kb.log
    [ -n "$KEEP" ] && cp $f $O/
  else
    echo "FAIL $NAME $mcu $kb $O/$kb.log"
  fi
  rm -rf $dst splitgen_${kb}_default.* .build/obj_splitgen_${kb}_default
done
