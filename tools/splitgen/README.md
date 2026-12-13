# splitgen

스플릿·유니바디 키보드 설정(TOML) 하나로 KiCad **회로도와 부품 배치 PCB**를 만든다. `--route` 를 주면 **자동 배선**(2층 A* + 양면 GND 면)까지.

```sh
P="C:/Program Files/KiCad/10.0/bin/python.exe"
"$P" splitgen.py examples/split36_matrix.toml            # 배치만 (넷 연결, 배선은 KiCad에서)
"$P" splitgen.py examples/split36_matrix.toml --route --gerber --render   # 자동 배선 + 거버 zip + 렌더
```

KiCad 10 내장 파이썬만 쓴다 (`tomllib`, `pcbnew`, `numpy`). 추가 설치 없음.

## 웹 UI (v0)

```sh
"C:/Program Files/KiCad/10.0/bin/python.exe" ui/server.py     # → http://127.0.0.1:8765 (브라우저 자동으로 열림)
```

- 예제·가져온 보드·저장한 작업을 불러오고, KLE JSON 파일을 화면에 끌어다 놓거나 기존 `.kicad_pcb` 경로를 넣어
  (`import_kicad.py`, 원본은 그대로 두고 사본으로) 새 보드로 시작.
- 그림에서 MCU·리셋·배터리·전원·TRRS·구멍·엄지(또는 `layout.keys`) 키를 **끌어서 배치**, R / Shift+R 로 15° 회전,
  오른쪽에서 좌표·각도를 숫자로. 보드 이름·MCU·스위치·배선 방식·양면 공용은 드롭다운으로.
- 바꿀 때마다 GPIO 배정표와 **실시간 점검**(패드 겹침·기판 밖, 근사)이 바로 갱신. Ctrl+Z 되돌리기, Ctrl+S 저장.
- **생성·검사** (자동 배선·거버 선택): 진행 로그(배선 진행 포함), PASS/FAIL, DRC 목록(누르면 그림에 위치 표시), 렌더,
  파일 내려받기(거버 zip, 펌웨어 설정 `firmware.zip`), **KiCad 에서 열기**.
- 설정 탭에서 TOML 을 직접 고쳐 적용할 수도 있다 (그림에서 고치면 TOML 이 다시 써져 주석은 사라짐).

구조: `ui/server.py` (표준 라이브러리 HTTP 서버, KiCad 파이썬) + `ui/index.html` (단일 파일, 바닐라 JS + SVG).
미리보기는 서버에서 `model.py` 와 풋프린트 모양으로 바로 계산하고 (수십 ms), 생성·배선은 `splitgen.py` 를 따로 띄운다.
작업 파일은 `ui/work/<이름>/`.

## 출력 (`examples/build/<name>/`, `-o` 로 바꿈)

| 파일 | 내용 |
|---|---|
| `<name>.kicad_pcb` | 부품 배치·넷·외곽선·실크. `--route` 면 트랙·비아·GND 면까지 |
| `<name>.kicad_sch` | 같은 넷의 회로도. ERC 0, PCB와 패리티 0 |
| `<name>.pretty/`, `<name>.kicad_sym`, `fp-lib-table`, `sym-lib-table`, `<name>.kicad_dru` | 사용자 풋프린트·MCU 심볼·DRC 규칙 |
| `3d/` | 스위치·소켓·키캡 3D 모델 |
| `pinmap.json` | 신호 넷 → 왼손/오른손 GPIO, 키 좌표 (펌웨어·케이스용) |
| `erc.json`, `drc.json` | 검사 결과 |
| `zmk-config/` | 무선 MCU(nice!nano 계열, XIAO nRF52840): ZMK shield·키맵·build.yaml·GitHub Actions. 양손 overlay 핀은 pinmap 그대로 |
| `qmk/<name>/` | 유선 MCU: QMK `keyboard.json`(매트릭스·스플릿 시리얼=TRRS DATA·오른손 핀), `config.h`(EE_HANDS), 시험 키맵 |
| `<name>_gerber.zip`, `render_*.png` | `--gerber`, `--render` 를 줄 때 (JLCPCB 층 구성은 duo34 와 같음) |

ZMK·QMK 파일은 생성만 하고 이 환경에서 빌드는 검증하지 않았다 (ZMK 는 GitHub Actions, QMK 는 `qmk compile`).
duo34 로 만든 ZMK 양손 핀·행렬 변환은 손으로 쓴 `keyboards/duo34/zmk-config` 와 같다.

## 검사 (기본으로 실행, `--no-check` 로 끔)

1. **좌/우 전기 검사** — 저장한 PCB를 다시 읽어 왼손(MCU F 면 + `J*F` 점퍼)과 오른손(뒤집어 B 면 + `J*B` 점퍼) 각각:
   신호 넷마다 GPIO 정확히 하나·`pinmap.json` 과 일치·중복 없음, GND/B+/RST/VCC 에 다른 기능 섞임 없음,
   쓰면 안 되는 핀(3V3, USB D± 등) 연결 없음, TRRS DATA 가 양손 같은 GPIO, 스위치·다이오드 패드 넷.
2. **kicad-cli** — ERC, DRC(회로도 패리티 포함). 배치만이면 `unconnected_items` 는 개수만 알리고, `--route` 면 0 이어야 PASS.
3. `board.max_size` 를 주면 보드 크기.

생성 끝에 **실크 정리**: 외곽에 걸치거나 다른 부품 패드·실크와 겹치는 실크 선은 지우고 참조번호는 숨긴다
(선을 지운 풋프린트는 `<이름>_<참조>` 로 프로젝트 라이브러리에 따로 저장 — 라이브러리 불일치 없음).

## MCU 프리셋 (`mcu.preset`)

| 프리셋 | 모듈 | 연결 | 비고 |
|---|---|---|---|
| `supermini_nrf52840` (= `nice_nano_v2`) | nice!nano v2, SuperMini nRF52840 | 무선, 배터리 B+ | |
| `xiao_ble` | Seeed XIAO nRF52840 | 무선, 배터리 = 뒷면 BAT+ 패드 | 뒷면 BAT+/GND/RST 패드는 모듈 아래 스루홀 (TOTEM 과 같은 위치) |
| `pro_micro` | Pro Micro ATmega32U4 (Elite-C 양옆 줄) | 유선 TRRS, VCC | |
| `rp2040_pro_micro` | SparkFun Pro Micro RP2040, Elite-Pi, Helios 계열 | 유선 TRRS, RAW | |
| `xiao_rp2040` | Seeed XIAO RP2040 | 유선 TRRS, 5V | 리셋 핀 없음 |
| `pico` | Raspberry Pi Pico | 유선 TRRS, VSYS | 리셋 = RUN |
| `rp2040_zero` | Waveshare RP2040-Zero | 유선 TRRS, 5V | 양옆 9 + 아래 5 핀 |
| `blackpill` | WeAct BlackPill STM32F401/411 | 유선 TRRS, 5V | PA11/PA12(USB) 안 씀 |

프리셋은 `mcu.py` 의 패드 목록 `[(번호, x, y, 기능)]` (모듈 부품면 기준, USB 쪽 -y). 새 모듈은 여기에 추가하면 된다.

**리버서블 규칙** — PCB를 뒤집으면 (x, y) 구멍에 원래 (-x, y) 핀이 온다. 그래서 패드마다 F 면 기능·B 면 기능이 있고:
- 두 면 다 GPIO → 점퍼 없이 신호 하나 (왼손·오른손 GPIO 이름이 다르므로 `pinmap.json` 에 따로).
- 전원·리셋 → 면마다 맞는 넷으로 솔더 점퍼. 한 면에 핀이 아예 없으면(XIAO 뒷면 패드의 거울 자리) 점퍼 없이 바로.
- GPIO 가 한 면에만 → 신호가 모자랄 때, 또는 TRRS DATA(양손 같은 GPIO 필요)에 점퍼 2개로.

## 스위치 (`switch.footprint`, 모두 양면 장착)

`mx_hotswap_reversible` (Kailh MX 소켓), `choc_hotswap_reversible` (Kailh PG1350 소켓), `mx_solder_reversible`, `choc_solder_reversible`.
Choc 는 `layout.unit = [18, 17]` 처럼 가로·세로 간격을 따로 줄 수 있다.

## 설정

`examples/duo34.toml`(직결·무선), `examples/split36_matrix.toml`(매트릭스·회전 엄지) 참고. 좌표는 왼손 기준 mm, y 아래, 각도는 KiCad 방향(반시계 +).

| 키 | 뜻 |
|---|---|
| `layout.rows`, `layout.column_stagger`, `layout.unit` | 본체 격자, 열별 y 오프셋, 키 간격 (숫자 또는 `[x, y]`) |
| `layout.thumbs` | `{x, y, rot, matrix = [행, 열]}` |
| `layout.keys` | 위 대신 키 전체를 `{x, y, rot, row, col, diode = {x, y, rot}}` 로 (유니바디·가져오기) |
| `wiring.mode` | `direct` (키마다 GPIO) / `matrix` (COL2ROW, 1N4148 THT) |
| `wiring.diode_offset` | 매트릭스 다이오드 중심, 키 기준 (MX 기본 `[0, 5.8]`, Choc `[0, -5.6]`) |
| `mcu.preset`, `mcu.at`, `mcu.rotation`, `mcu.back` | `back` 은 단면 보드에서 모듈을 뒷면에 |
| `parts.reset` | `{at, rot, footprint = "tht6mm" \| "b3u", ref_offset}` |
| `parts.battery`, `parts.power` | 무선 MCU 만. 전원 스위치 없으면 배터리 → B+ 직결 |
| `parts.trrs` | 유선 양손 연결 PJ-320A (양면 풋프린트: S=VCC, T=DATA, R2=GND) |
| `board.reversible` | 한 장으로 좌우 공용. 유니바디·단면은 `false` |
| `board.outline` | 외곽 점 목록. 없으면 `outline_boxes` + `outline_round` 로 키 둘레 자동 |
| `board.holes`, `board.max_size` | M2 구멍, 최대 크기 |
| `[[silk]]` | `{text, at, size, side}`. `{name}`, `{version}`, `{side}`(LEFT/RIGHT) 치환 |

## KLE 에서 시작 (`kle.py`)

[keyboard-layout-editor.com](http://www.keyboard-layout-editor.com/) 에서 내려받은 JSON → 설정 TOML.

```sh
python kle.py examples/kle_split42.json -o my.toml --name my42 --mcu supermini_nrf52840   # 양손이면 왼손만, --all 이면 전부
"C:/Program Files/KiCad/10.0/bin/python.exe" splitgen.py my.toml
```

회전 묶음(r, rx, ry)·키 크기·x/y 이동을 KLE 규칙대로 풀고, 위 왼쪽 글자가 `행,열`(VIA 식)이면 그 매트릭스를 쓴다.
글자가 없으면 키 18개 이하는 직결, 넘으면 y 줄·x 순서로 행·열을 추정. MCU·부품 위치는 임시라 설정에서 옮겨 쓴다.

## 자동 배선 (`--route`, `router.py`)

2층 격자(0.127 mm) A*. 패드·구멍은 KiCad 실제 모양(회전·깎인 모서리·장공 그대로)을 격자에 찍는다.
전원 넷 먼저, 나머지는 퍼짐이 작은 넷부터. 실패한 넷이 있으면 그 넷을 앞으로 옮겨 다시 (최대 3번).
핫스왑 소켓 GND 는 양면 GND 면이 잇고, 5 mm 격자 스티칭 비아 중 양면 GND 면에 닿지 않는 것은 뺀다.
**면 채우기 뒤 GND 수리**: KiCad 연결 계산으로 GND 패드 묶음을 보고, 면이 섬으로 끊겨 따로 노는 묶음은
가장 큰 묶음까지 트랙을 더 놓고 다시 채운다 (Piantor 에서 끊긴 2곳을 이렇게 이음).
연결 하나당 탐색 상한이 있어 불가능한 연결은 멈추지 않고 실패로 보고하고, 끝에 실제로 남은 연결 수를 알린다.
패드가 기판 가장자리 간격 안에 있으면 규칙상 트랙을 댈 수 없다 (Reviung 처럼 원본 배치가 그런 경우 — 테스트에서 PASS* 로 구분).

## 테스트

| 스크립트 | 내용 |
|---|---|
| `regress_duo34.py` | `examples/duo34.toml` 결과가 `keyboards/duo34` 원본과 풋프린트 34개·패드 207개 넷·외곽까지 같은지 (`SAME`) |
| `test_presets.py` | 프리셋 × 리버서블/단면 × 직결/매트릭스 (무선은 배터리, 유선은 TRRS) |
| `test_router.py` | 두 예제를 자동 배선 → 실패 0, DRC 0, 미배선 0 |
| `fetch_testdata.py` → `test_import.py [--route]` | 오픈소스 키보드 15개 (`testdata/repos.toml`, 커밋 고정) 를 `import_kicad.py` 로 가져와 생성·검사. 결과 `testdata/report.md` |

`import_kicad.py` 는 기존 KiCad PCB 에서 키 위치·각도, MX/Choc·핫스왑/납땜, 매트릭스 행·열(다이오드 넷 추적) 또는 직결,
MCU 종류·위치·방향·면, 리셋·TRRS·배터리·전원 스위치, M2 구멍, 외곽을 읽어 설정을 만든다 (단면, 리버서블 아님).
KiCad 5 형식은 KiCad 10 파이썬이 읽다 죽으므로 사본을 `kicad-cli pcb upgrade` 로 올려서 읽는다.

## 아직 안 되는 것

- MCU 칩을 기판에 직접 싣는 설계 (Corne v4, Ferris 등) — 모듈 기반만.
- LED, OLED, 엔코더, 조이스틱 등 부가 부품.
- KLE 가져오기, ZMK/QMK 설정 생성.
- 부품 자동 배치: MCU·리셋·배터리·TRRS·구멍 위치는 설정에 적고, 겹치면 DRC 가 알려 준다.
- 라우터: 기존 배선을 뜯어 다시 놓는 rip-up 없음, 전원 넷도 기본 선폭, 순수 파이썬이라 키 40개 이상이면 수 분.
