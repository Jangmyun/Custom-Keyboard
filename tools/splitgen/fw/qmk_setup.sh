#!/bin/bash
# WSL 안에서 한 번 실행: QMK 빌드 환경 (sudo 없이) ~/qmk-build/{.venv, toolchains, qmk_firmware}
# 툴체인은 QMK 공식 묶음 (avr-gcc, arm-none-eabi-gcc), qmk_firmware 는 얕은 복제 + 서브모듈도 얕게
set -e
B=~/qmk-build; mkdir -p $B; cd $B
sz() { echo "[size] $1: $(du -sh $B 2>/dev/null | cut -f1)"; }
[ -d .venv ] || python3 -m venv .venv
. .venv/bin/activate
pip install -q qmk zstandard
sz venv
TC=gcc15.2.0; T=qmk_toolchains-$TC-host_linuxX64.tar.zst
if [ ! -d toolchains ]; then
  wget -q https://github.com/qmk/qmk_toolchains/releases/download/v15.2.0-1/$T
  python3 -c "import zstandard,sys; zstandard.ZstdDecompressor().copy_stream(open('$T','rb'), open('tc.tar','wb'))"
  mkdir -p toolchains && tar xf tc.tar -C toolchains && rm -f $T tc.tar
fi
sz toolchains
if [ ! -d qmk_firmware ]; then
  git clone -q --depth 1 https://github.com/qmk/qmk_firmware.git
  cd qmk_firmware && git submodule update -q --init --recursive --depth 1 && cd ..
fi
pip install -q -r qmk_firmware/requirements.txt
sz qmk_firmware
# dfu-suffix (굽기용 호스트 도구, STM32 .bin 에 DFU 꼬리) 는 빌드 확인에 필요 없음 → 아무것도 안 하는 대용
mkdir -p bin && printf '#!/bin/sh
exit 0
' > bin/dfu-suffix && chmod +x bin/dfu-suffix
rm -rf toolchains/*/riscv32-unknown-elf     # 쓰지 않는 RISC-V (약 0.2 GB)
find $B/toolchains -maxdepth 3 -name bin -type d
