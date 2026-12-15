#!/bin/bash
# WSL 안에서 한 번 실행: ZMK v0.3 빌드 환경 (sudo 없이) ~/zmk-build/{.venv, zephyr-sdk-0.16.8, ws}. 약 3 GB
set -e
B=~/zmk-build; mkdir -p $B; cd $B
sz() { echo "[size] $1: $(du -sh $B 2>/dev/null | cut -f1)"; }
sz start
[ -d .venv ] || python3 -m venv .venv
. .venv/bin/activate
pip install -q west "cmake==3.28.*" ninja   # Zephyr 3.5 는 CMake 4 와 안 맞음
sz venv
V=0.16.8; SDK=zephyr-sdk-$V
if [ ! -d $SDK ]; then
  U=https://github.com/zephyrproject-rtos/sdk-ng/releases/download/v$V
  mkdir -p dl && cd dl
  wget -q $U/${SDK}_linux-x86_64_minimal.tar.xz
  wget -q $U/toolchain_linux-x86_64_arm-zephyr-eabi.tar.xz
  cd ..
  tar xf dl/${SDK}_linux-x86_64_minimal.tar.xz
  tar xf dl/toolchain_linux-x86_64_arm-zephyr-eabi.tar.xz -C $SDK
  rm -rf dl
  (cd $SDK && ./setup.sh -c)        # cmake 패키지 등록만 (호스트 도구 안 받음)
fi
sz sdk
mkdir -p ws/config && cd ws
cat > config/west.yml <<'Y'
manifest:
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
Y
[ -d .west ] || west init -l config
west update --narrow -o=--depth=1
west zephyr-export
pip install -q -r zephyr/scripts/requirements-base.txt
sz workspace
