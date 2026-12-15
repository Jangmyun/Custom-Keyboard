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

**처음부터 주문·굽기까지 (단계별 안내)**

1. 스위치: MX / Choc, 장착 방식.
2. 배치: '새로 만들기'(열·행·엄지·엇갈림, 엄지 부채꼴) 또는 KLE JSON 을 끌어 놓기 → 그림에서 다듬기. MCU 를 고르고,
   직결로 핀이 모자라면 '매트릭스로 바꾸기'.
3. 리버서블·스플릿·RGB, **MCU 옆 부품** (리셋·배터리+전원·TRRS·OLED·엔코더).
4. 회로도·PCB 생성·검사 (ERC·DRC·패리티).
5. 나사 구멍 자동 배치 → 끌어 고치기.
6. (선택) 배선 힌트: 금지 영역·넷별 층 → 자동 배선 + 거버 zip. 남은 연결은 배선 편집기.
7. 펌웨어 빌드 (WSL) → `.uf2`/`.hex` 내려받아 굽기. 거버 zip 은 JLCPCB 등에 그대로.

- 예제·가져온 보드·저장한 작업을 불러오고, KLE JSON 파일을 화면에 끌어다 놓거나 기존 `.kicad_pcb` 경로를 넣어
  (`import_kicad.py`, 원본은 그대로 두고 사본으로) 새 보드로 시작.
- 그림에서 MCU·리셋·배터리·전원·TRRS·구멍·엄지(또는 `layout.keys`) 키를 **끌어서 배치**, R / Shift+R 로 15° 회전,
  오른쪽에서 좌표·각도를 숫자로. 보드 이름·MCU·스위치·배선 방식·양면 공용은 드롭다운으로.
- 바꿀 때마다 GPIO 배정표와 **실시간 점검**(패드 겹침·기판 밖, 근사)이 바로 갱신. Ctrl+Z 되돌리기, Ctrl+S 저장.
- **새로 만들기** (단계 2): 열·행·엄지 키 수와 열별 엇갈림(mm, 틀: 일자·보통·강하게)으로 격자를 처음부터 만든다. 키 간격은 1단계 스위치.
  엄지는 일자 또는 부채꼴(키마다 12°, 합쳐 30° 까지).
  옛 배치에 맞춘 외곽·구멍 좌표·실크·최대 크기 제한은 버리고(외곽·구멍 자동), MCU 등 부품 묶음은 통째로 돌려 MCU USB 가 위를 보게
  안쪽 열 바로 옆에 놓는다 (Corne 식). 외곽 상자는 실제 부품 패드 둘레 + 안쪽 열 아래 끝까지 (엄지·아래 행 신호 길).
  처음부터 만든 5종(MX·Choc, 무선·유선, 직결·매트릭스)이 생성 → 자동 배선 → 거버 → 펌웨어 빌드까지 PASS (DRC 0, 첫 시도 완전 배선).
  격자일 때 본체 키를 위아래로 끌면 그 열의 엇갈림이 바뀐다. **키 추가** = 빈 자리(기존 키 상하좌우 1u)에 1u 키 하나.
- **MCU 옆 부품** (단계 3): 리셋 버튼·배터리 커넥터 + 전원 스위치(무선만)·TRRS(유선만)·OLED·로터리 엔코더를 켜고 끈다. 넣으면 키·부품과
  겹치지 않는 1 mm 격자 자리 중 보드 둘레가 가장 덜 커지는 곳(같으면 MCU 에 가까운 곳)에 놓고 외곽 상자를 다시 잡는다 (KLE 로 가져온 보드는 MCU 만 있으므로 여기서).
- **키 자유 편집** 버튼: 열 엇갈림 배치를 키 목록으로 바꿔 모든 키를 끌기·회전. D = 선택 키 복제(옆 칸, 매트릭스면 새 열), Delete = 삭제.
- **구멍 자동 배치** 버튼: 키 사이·외곽 근처 빈 곳에 M2 구멍을 고르게 골라 `board.holes` 좌표로 채움 (끌어 고치기, Ctrl+Z).
- 보드 폼에 **키마다 RGB**, 부품 선택 시 풋프린트 종류(리셋·배터리·전원·TRRS), 엔코더·OLED 끌기.
- 생성 옵션: 자동 배선·거버·**플레이트**, 결과에 배선 겹쳐 보기, 펌웨어 `firmware.zip`, DXF 내려받기.
- **생성·검사** (자동 배선·거버 선택): 진행 로그(배선 진행 포함), PASS/FAIL, DRC 목록(누르면 그림에 위치 표시), 렌더,
  파일 내려받기(거버 zip, 펌웨어 설정 `firmware.zip`), **KiCad 에서 열기**.
- 설정 탭에서 TOML 을 직접 고쳐 적용할 수도 있다 (그림에서 고치면 TOML 이 다시 써져 주석은 사라짐).
- **배선 편집기** (6단계 '배선 편집기 열기' 또는 전체 보기의 '배선 편집'): 생성·배선된 `ui/work/<이름>/gen/<이름>.kicad_pcb` 를
  그림에서 바로 고친다. 외곽, 실제 모양 패드(앞면 빨강·뒷면 파랑·양면 노랑), 트랙(자동 배선은 흐리게, 내 배선은 가운데 흰 줄),
  비아, GND 면, **남은 연결**(면 채운 뒤 KiCad 연결 계산 기준 점선)과 개수, F/B 보기 켜고 끄기. 자세한 것은 아래 '배선 편집기'.

### 배선 편집기 (`route_edit.py`)

- **반자동 잇기**: 남은 연결 점선(또는 오른쪽 목록)을 누르거나, 패드 A → 같은 넷 패드 B. 서버가 그 연결 하나만 A* 로 찾는다
  (지금 보드의 모든 구리가 장애물, 출발 = A 와 그에 이어진 구리, 목표 = B 의 연결 묶음, 넷 폭 그대로). 못 찾으면 이유를 보여 줌.
- **직접 그리기**: 패드·트랙·비아에서 시작해 점을 찍는다 (0/45/90° 로 맞춤). '비아 · 층 바꾸기'(V)로 지금 점에 비아를 놓고 층을 바꾸고,
  같은 넷 패드·트랙을 누르면 (꺾는 점 하나로 이어) 끝 — 더블클릭·Enter 는 지금 점에서 끝, Backspace 마지막 점 빼기, Esc 취소.
  폭은 넷클래스 폭(전원 0.4). 서버가 라우터 격자의 막힘 지도(그 넷·폭, 가장자리 여유·구멍)로 간격을 검사하고, 걸리면 거부하며
  걸린 조각을 빨갛게, 걸린 점을 원으로 보여 준다. 2층만.
- **선택·지우기**: 트랙·비아를 눌러 선택(넷 표시) → Delete. '넷 전체 지우기' 는 그 넷의 트랙·비아 모두 (자동·내 배선 모두).
- **되돌리기·다시** (Ctrl+Z / Ctrl+Y): 편집 전 보드 사본을 `gen/.route_edit/` 에 30개까지. 편집기 밖에서 보드가 바뀌면(다시 생성, KiCad 저장) 기록을 비운다.
- **나머지 자동 배선**: 지금 보드로 `router.py` (내 배선은 남기고 나머지만, 작업 진행 로그). **DRC/거버 다시**: 다시 생성하지 않고
  `route_edit.py check` = kicad-cli ERC·DRC·패리티 + 거버 zip + 렌더 → 결과 탭과 6단계 상태에 반영.
- 편집으로 넣는 트랙·비아는 모두 **내 배선**(그룹 `autoroute` 밖)이라 다시 자동 배선해도, '내 배선 유지' 로 다시 생성해도 남는다.
- 편집마다 GND 면을 다시 채우고 저장하므로 남은 연결이 늘 실제와 같다. 격자의 패드 칸은 보드·배치 서명별로 캐시해 두고
  트랙만 다시 찍는다 (duo34: 처음 격자 2.7 s, 그다음 0.02 s). 편집 한 번 = 0.3 ~ 1 s (읽기 0.06, 면 채우기 0.15, 저장 0.03, 그림 자료 0.13,
  반자동 잇기는 A* 0.05 ~ 3.5 s). 편집기를 열 때 격자를 미리 만든다.
- 같은 보드의 생성·배선 작업이 도는 동안에는 편집을 받지 않는다 (409).

구조: `ui/server.py` (표준 라이브러리 HTTP 서버, KiCad 파이썬) + `ui/index.html` (단일 파일, 바닐라 JS + SVG).
미리보기는 서버에서 `model.py` 와 풋프린트 모양으로 바로 계산하고 (수십 ms), 생성·배선은 `splitgen.py` 를 따로 띄운다.
작업 파일은 `ui/work/<이름>/`. 서버는 127.0.0.1 에서만, 같은 출처의 JSON 요청만 받는다 (다른 웹페이지가 조작하지 못하게).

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
| `qmk/<name>/` | 유선 MCU: QMK `keyboard.json`(매트릭스·스플릿 시리얼=TRRS DATA·오른손 핀), `config.h`(EE_HANDS), 키 글자로 만든 기본 키맵 (없으면 시험 키맵) |
| `<name>_gerber.zip`, `render_*.png` | `--gerber`, `--render` 를 줄 때 (JLCPCB 층 구성은 duo34 와 같음) |
| `<name>_bom.csv`, `<name>_cpl.csv` | `--bom`: JLCPCB 조립(SMT)용. SMD 부품만(다이오드 SOD-123, 핫스왑 소켓, MSK12C02 등), LCSC 번호는 비워 둠. 리버서블 보드는 소켓이 양면에 있어 조립 주문에는 맞지 않음 (단면 설정 권장) |
| `<name>_plate.kicad_pcb`, `<name>_plate.dxf` (+ `_plate_gerber.zip`) | `--plate`: 스위치 플레이트. 키 둘레 외곽(MCU 자리는 비움), MX 14.0 / Choc 13.8 mm 컷아웃(키와 함께 회전, 모서리 R0.5), 2u 이상 MX 키는 Cherry 스탭 컷아웃, 판 안의 고정 구멍 |

ZMK·QMK 설정은 `test_firmware.py` 로 WSL 에서 실제 빌드해 확인한다 (ZMK 93/93, QMK 35/35).
펌웨어 파일은 **`fw_build.py <생성 폴더>`** (UI 7단계 '펌웨어 빌드') 로 이 PC 의 WSL 에서 바로 만든다 → `<생성 폴더>/firmware_bin/`
(ZMK: `<보드>_left.uf2`·`_right.uf2`·`settings_reset.uf2`, 40초쯤 / QMK: `.hex`·`.uf2`·`.bin`, 15초쯤). 준비는 WSL 에서
`fw/zmk_setup.sh`·`fw/qmk_setup.sh` 한 번 (각 약 3 GB, sudo 없음). GitHub Actions(ZMK)·`qmk compile` 로 직접 빌드해도 된다.
duo34 로 만든 ZMK 양손 핀·행렬 변환은 손으로 쓴 `keyboards/duo34/zmk-config` 와 같다.

**기본 키맵** (`keycodes.py`): `layout.keys` 의 키마다 `label = "Q"` (1층), `label2 = "1"` (2층),
스플릿 오른손(같은 키의 거울 자리)은 `label_r` / `label2_r`. KLE 에서 가져오면 레전드가 채워지고 웹 UI 에서 키를 눌러 고칠 수 있다.
글자 → ZMK `&kp Q` / QMK `KC_Q`: 글자·숫자·F1–F24, 기호(위·아래 두 글자 `!`/`1` 이면 아래 글자, 기호만 있으면 `&kp EXCL`),
Shift·Ctrl·Alt/Opt·Cmd/Win/GUI/Super (오른쪽 키면 R 쪽), Enter·Esc·Tab·Backspace·Del·Space, 화살표·Home/End/PgUp/PgDn·Caps 등,
음량·재생, 한/영 → LANG1, 한자 → LANG2, Fn/Lower/Raise → `&mo 1` / `MO(1)` (`Fn2`, `MO(2)` 는 그 층),
`KC_MUTE`·`&kp C_MUTE`·`&bt BT_CLR` 처럼 이미 키코드면 그대로. 모르는 글자는 `&none` / `KC_NO` 로 두고 목록을 알린다.
`label2` 가 있거나 층 키가 있으면 층을 더 만든다 (없는 자리는 `&trans`). 글자가 하나도 없으면 예전처럼 시험용 A–Z, 1–0.

## 검사 (기본으로 실행, `--no-check` 로 끔)

1. **좌/우 전기 검사** — 저장한 PCB를 다시 읽어 왼손(MCU F 면 + `J*F` 점퍼)과 오른손(뒤집어 B 면 + `J*B` 점퍼) 각각:
   신호 넷마다 GPIO 정확히 하나·`pinmap.json` 과 일치·중복 없음, GND/B+/RST/VCC 에 다른 기능 섞임 없음,
   쓰면 안 되는 핀(3V3, USB D± 등) 연결 없음, TRRS DATA 가 양손 같은 GPIO, 스위치·다이오드 패드 넷.
2. **kicad-cli** — ERC, DRC(회로도 패리티 포함). 배치만이면 `unconnected_items` 는 개수만 알리고, `--route` 면 0 이어야 PASS.
3. `board.max_size` 를 주면 보드 크기.

생성 끝에 **다이오드 비켜 놓기**: 다이오드 패드가 다른 넷 패드·구멍에 붙으면 0.4~2 mm 옮겨 빈 자리에 둔다
(가져온 보드에서 원본보다 큰 우리 소켓 패드와 부딪히는 경우). 그다음 **실크 정리**: 외곽에 걸치거나 다른 부품 패드·실크와 겹치는 실크 선은 지우고 참조번호는 숨긴다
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

양면: `mx_hotswap_reversible` (Kailh MX 소켓), `choc_hotswap_reversible` (Kailh PG1350 소켓), `mx_solder_reversible`, `choc_solder_reversible`.
단면(소켓 B 면만, 리버서블 아닌 보드용): `mx_hotswap`, `choc_hotswap`.
`layout.unit` 을 안 주면 MX 는 19.05 mm, Choc(`choc_*`)는 `[18, 17]` (가로·세로 간격 따로)가 기본.
웹 UI 에서 MX ↔ Choc 를 바꾸면 간격이 다른 쪽 기본값 그대로일 때만 새 기본으로 같이 바뀐다 (직접 정한 간격은 그대로).

**스태빌라이저**: 키에 `w`·`h` (u, 기본 1) 를 주면 2u 이상 MX 키는 스위치 풋프린트에 Cherry PCB 마운트(스크류인) 스탭 구멍을 넣은
변형(`..._Stab2u`, 세로 키 `..._Stab2uV`)을 쓴다. 구멍 = 위 Ø3.048 (y -6.985) · 아래 Ø3.988 (y +8.255), 좌우 간격(스위치 중심에서)
2~2.75u ±11.938, 3u ±19.05, 4u ±28.575, 4.5u ±34.671, 5.5u ±42.8625, 6u ±47.625, 6.25u ±50, 6.5u ±52.38, 7u ±57.15, 8u 이상 ±66.675
(표에 없는 길이는 짧은 쪽 칸). 세로로 긴 키(`h ≥ 2`, `h > w`)는 90° 돌린 스탭 — 리버서블이면 뒤집어도 맞게 장공(`..._Stab2uVR`).
`--plate` 는 같은 키에 Cherry 규격 스탭 컷아웃을 스위치 컷아웃과 이어서 뚫는다. Choc 는 스탭 구멍 표준이 없어 경고만 하고 만들지 않는다.

## 설정

`examples/duo34.toml`(직결·무선), `examples/split36_matrix.toml`(매트릭스·회전 엄지) 참고. 좌표는 왼손 기준 mm, y 아래, 각도는 KiCad 방향(반시계 +).

| 키 | 뜻 |
|---|---|
| `layout.rows`, `layout.column_stagger`, `layout.unit` | 본체 격자, 열별 y 오프셋, 키 간격 (숫자 또는 `[x, y]`) |
| `layout.thumbs` | `{x, y, rot, w, h, matrix = [행, 열]}` |
| `layout.keys` | 위 대신 키 전체를 `{x, y, rot, w, h, row, col, diode = {x, y, rot, back, fp}, swap}` 로 (유니바디·가져오기·KLE). `x, y` = 키(스위치) 중심 mm, `w, h` = 키캡 크기 (키 단위, 기본 1 — 1.25·1.5·2u, 세로 2u 등): 보드 외곽·플레이트·웹 UI 가 키캡 크기 사각형을 쓰고 스위치는 가운데. `diode` 는 다이오드 중심·각도·면·`fp` (`"tht"` DO-35 / `"sod123"`), `swap = true` 면 소켓 1·2 핀 역할을 바꿈 (원본과 다이오드 쪽 패드 자리 맞춤) |
| `wiring.mode` | `direct` (키마다 GPIO) / `matrix` (COL2ROW, 1N4148 THT) |
| `wiring.diode_offset` | 매트릭스 다이오드 중심, 키 기준 (MX 기본 `[0, 5.8]`, Choc `[0, -5.6]`) |
| `wiring.diode_footprint` | 키마다 정하지 않았을 때 다이오드 풋프린트 `"tht"` (기본) / `"sod123"` |
| `mcu.preset`, `mcu.at`, `mcu.rotation`, `mcu.back` | `back` 은 단면 보드에서 모듈을 뒷면에 |
| `parts.reset` | `{at, rot, footprint = "tht6mm" \| "b3u", ref_offset}` |
| `parts.battery`, `parts.power` | 무선 MCU 만. 전원 스위치 없으면 배터리 → B+ 직결. battery `footprint = "jst_ph" \| "pads"` (`pitch` = 패드 간격), power `footprint = "slide_tht" \| "msk12c02"` (SMD) |
| `parts.encoder` | EC11 로터리 엔코더 `{at, rot, back, matrix = [행, 열], diode_at}` (표 하나 또는 목록). A·B = GPIO, C = GND, 누름 = 매트릭스 키(없으면 마지막 행 빈 열 자동) 또는 직결 GPIO |
| `[rgb] per_key = true` | 키마다 역실장 SK6812MINI-E (MX: 스위치 LED 창 아래 5.08 mm / Choc: 소켓 반대편 위 4.7 mm — Choc 값은 실물 확인 필요, `rgb.offset` 으로 바꿈, 양면 패드·LED 구멍, Lotus58 과 같은 배치). 행마다 방향을 바꾸는 뱀 순서로 DOUT→DIN, 데이터 핀은 양손 같은 GPIO. 다이오드는 오른쪽 아래 SOD-123 으로 비켜 놓고, LED 패드-구멍 0.13 mm 용 DRC 규칙, 회로도 PWR_FLAG 를 자동으로. QMK `rgblight` 설정 |
| `parts.oled` | I2C OLED 4핀 헤더 (GND·VCC·SCL·SDA). 리버서블이면 SCL·SDA 양손 같은 GPIO(점퍼), 단면 Pro Micro 는 하드웨어 I2C D1/D0 |
| `parts.trrs` | 유선 양손 연결. `footprint = "pj320a"` (기본, S=VCC·T=DATA·R2=GND) 또는 `"mj4pp9"` (1=VCC·2=GND·3=DATA), 둘 다 양면 |
| `board.reversible` | 한 장으로 좌우 공용. 유니바디·단면은 `false` |
| `board.split` | `"mirror"`: 리버서블이 아닌 스플릿 — 오른손 PCB 는 이 PCB 의 거울(같은 GPIO)로 보고 ZMK/QMK 를 양손으로 만든다 (PCB 는 왼손만). 가져오기에서 TRRS 가 있거나 무선 30키 이하면 자동 |
| `board.outline` | 외곽 점 목록. 없으면 `outline_boxes` + `outline_round` 로 키 둘레 자동 |
| `board.holes`, `board.max_size` | 구멍 `[x, y]` (M2) 또는 `[x, y, 지름]` (2.6 mm 넘으면 M3), 최대 크기 |
| `board.holes = "auto"`, `board.hole_count` | M2 고정 구멍 자동 배치 (`holes.py`, 아래). 개수 기본: 스플릿 한쪽 6, 유니바디·큰 보드(가로 150 mm 넘거나 키 40개 이상) 8. 고른 좌표는 출력·`pinmap.json` 의 `holes_auto` (`at`, 여유 `clear` mm, 판에도 뚫리는지 `plate`) |
| `[[silk]]` | `{text, at, size, side}`. `{name}`, `{version}`, `{side}`(LEFT/RIGHT) 치환 |

## KLE 에서 시작 (`kle.py`)

[keyboard-layout-editor.com](http://www.keyboard-layout-editor.com/) 에서 내려받은 JSON → 설정 TOML.

```sh
python kle.py examples/kle_split42.json -o my.toml --name my42 --mcu supermini_nrf52840   # 양손이면 왼손만, --all 이면 전부
"C:/Program Files/KiCad/10.0/bin/python.exe" splitgen.py my.toml
```

회전 묶음(r, rx, ry)·키 크기(w, h → 키 중심 = 왼쪽 위 + w/2, h/2, 설정에 `w`·`h` 로 남김)·x/y 이동을 KLE 규칙대로 풀고, 위 왼쪽 글자가 `행,열`(VIA 식)이면 그 매트릭스를 쓴다.
글자가 없으면 키 18개 이하는 직결, 넘으면 y 줄·x 순서로 행·열을 추정.
레전드는 키의 `label`(위왼쪽, `!`/`1` 처럼 위·아래 한 글자씩이면 아래), `label2`(앞면, 없으면 아래오른쪽)로 남기고,
양손이면 오른손 키를 거울 자리 왼손 키에 짝지어 `label_r`/`label2_r` 로. 글자 없는 3u 이상 키는 Space.
**MCU 자동 배치**: 1 mm 격자·0/90° 후보 중 키와 겹치지 않는(+1.5 mm) 자리에서 보드 테두리가 가장 덜 커지는 곳, 같으면 안쪽(검지·엄지) 가까이.
리셋·배터리 등 다른 부품 위치는 설정이나 웹 UI 에서 정한다.

## 고정 구멍 자동 배치 (`board.holes = "auto"`, `holes.py`)

```toml
[board]
holes = "auto"          # 직접 정하려면 지금처럼 [[x, y], ...]
hole_count = 6          # 없으면 스플릿 한쪽 6, 유니바디·큰 보드 8
```

케이스·플레이트 받침(스탠드오프)용 M2(2.2 mm) 구멍. 구멍 없이 만든 모델의 실제 풋프린트(패드·드릴·마당)를 놓고 0.2 mm 격자에서
구멍 중심이 올 수 있는 곳을 찾는다: 기판 가장자리에서 반지름 + 1.2 mm, 스위치 몸통(컷아웃 크기 사각 + 0.4 mm)과 플레이트 컷아웃
규칙(`plate.py` 와 같음), 모든 패드·드릴에서 반지름 + 0.8 mm (나사 머리), 다이오드·리셋·배터리 등 마당과 구멍 마당(r 2.45)이 안 겹치게,
마당 없는 사용자 풋프린트(MCU·TRRS·LED·전원 스위치)는 외곽 껍질 + 여유, 실크 글자 자리.
빈 곳에서 2.5 mm 안 여유가 가장 큰 점이 후보 (키 4개 모서리 사이, 이웃 키 사이, 외곽 근처) →
외곽 둘레에서 가장 가까운 구멍까지 거리의 최댓값(k-center, 어떤 후보로도 못 닿는 MCU 밑 등은 빼고 셈) + 전체 평균을 줄이도록
욕심 선택 후 맞바꾸기 (구멍끼리 8 mm 이상, 여유가 크고 플레이트에도 뚫리는 자리를 더 좋아함). 결과는 출력에 찍고
`pinmap.json` 의 `holes` (좌표)·`holes_auto` (여유·판 여부) 에 남긴다. 웹 UI 의 **구멍 자동 배치** 버튼은 같은 계산
(`POST /api/auto_holes`)으로 `board.holes` 를 좌표로 채워 끌어 고칠 수 있게 한다 (Ctrl+Z 로 되돌림).

## 자동 배선 (`--route`, `router.py`)

2층 격자(0.127 mm) A*. 패드·구멍은 KiCad 실제 모양(회전·깎인 모서리·장공 그대로)을 격자에 찍는다.
A* 경로는 시선 지름길로 펴되 **45° 배수만** 쓴다 (곧게 닿지 않으면 꺾는 점 하나로 두 조각, 직전 조각과 예각이 되는 방법은 버림).
전원 넷 먼저, 나머지는 퍼짐이 작은 넷부터. 실패한 넷이 있으면 그 넷을 앞으로 옮겨 다시 (최대 3번).
**비아 줄이기**: 비아 값 100 칸(≈12.7 mm), 층 치우침 없음, 가로로 긴 넷은 앞면·세로로 긴 넷은 뒷면을 조금 더 싸게
(행·열이 다른 층에서 엇갈림). 예전(비아 30, 앞면 우선)보다 신호 비아가 Piantor·Chocofi·Sofle·Totem 합 262 → 약 190 (−27%), 시간은 거의 같다.
배선 뒤 비아 많은 넷을 큰 비아 값으로 다시 놓는 `reduce_vias` 도 있지만 얻는 것(−7)보다 시간이 커서 기본은 끔 (`VIA_ROUNDS`).
핫스왑 소켓 GND 는 양면 GND 면이 잇고, 5 mm 격자 스티칭 비아 중 양면 GND 면에 닿지 않는 것은 뺀다.
**면 채우기 뒤 GND 수리**: KiCad 연결 계산으로 GND 패드 묶음을 보고, 면이 섬으로 끊겨 따로 노는 묶음은
가장 큰 묶음까지 트랙을 더 놓고 다시 채운다 (Piantor 에서 끊긴 2곳을 이렇게 이음).
**스티칭 줄이기**: 끝으로 스티칭 비아를 거리 규칙에 필요한 만큼만 남긴다 — 양면 면이 겹치는 곳(2 mm 격자점)은 어디서나
20 mm(`STITCH_R`) 안에 앞·뒤를 잇는 점(스티칭·배선 GND 비아, 스루홀 GND 패드)이 있게 탐욕 집합 덮기로 고르고,
나머지는 묶음으로 빼서 KiCad 연결 계산의 미연결이 늘지 않으면 빼고 늘면 반씩 나눠 다시. 마지막에 다시 채워 확인
(깨지면 모두 되돌림). 보드당 스티칭 100개 안팎 → 15~35개.
**전원 트랙 폭**: 전원 넷(GND, B+, BAT, VCC, 3V3, 5V, VBUS, RAW, VSYS — RST 는 신호)은 `Power` 넷클래스(트랙 0.4 mm)로
묶여 `.kicad_pro` 의 `net_settings`(넷클래스 + 이름 패턴)에 저장된다. 라우터는 넷마다 넷클래스 폭을 읽어 그 폭의 간격 커널·
가장자리 여유로 막힘 지도를 만들고 굵게 깐다 (GND 수리 트랙도). 굵은 트랙은 끝점도 다른 넷과 간격이 되는 칸에서만 출발·도착하고,
연결 하나가 창 안에서 굵게 안 되면 그 연결만 기본 폭(0.25)으로 다시 찾는다 — 배선 완성도는 그대로.
KiCad 넷클래스 폭은 DRC 최소값이 아니라 기본값이라 좁게 남은 조각도 DRC 위반이 아니다. 폭은 설정으로:

```toml
[route]
power_width = 0.4       # mm, 0.2 ~ 2.0. 0.25 이하면 Power 넷클래스 없이 모두 같은 폭
```

연결 하나당 탐색 상한이 있어 불가능한 연결은 멈추지 않고 실패로 보고하고, 끝에 실제로 남은 연결 수를 알린다.
패드가 기판 가장자리 간격 안에 있으면 규칙상 트랙을 댈 수 없다 (Reviung 처럼 원본 배치가 그런 경우 — 테스트에서 PASS* 로 구분).

### 직접 배선과 섞기

라우터가 놓은 트랙·비아는 KiCad 그룹 **`autoroute`** 에, GND 면은 이름 `autoroute_gnd` 로 둔다.
그룹 밖 트랙·비아는 사용자가 그린 것으로 보고 다시 배선해도 남기며, KiCad 연결 계산으로 그 트랙에 이어진 패드는
이미 이어진 것으로 쳐서 남은 연결만 잇는다 (새 가지는 사용자 트랙에서도 칠 수 있다). 사용자가 GND 면을 그려 두었으면 면을 새로 만들지 않는다.

1. 자동 배선 (`splitgen.py ... --route` 또는 UI) → KiCad 에서 연다.
2. 중요한 선(USB·전원 등)을 직접 그린다. 남기고 싶은 자동 트랙은 그룹에서 빼면(Ungroup / Remove from group) 내 배선이 된다.
3. 저장 후 다시 배선: `router.py <보드.kicad_pcb>` (지난 자동 배선만 지우고 나머지만, `--fresh` 는 모두 지우고 처음부터).
4. 설정을 고쳐 **다시 생성**할 때는 `splitgen.py ... --route --keep-routes` (UI 는 '내 배선 유지'): 이전 PCB 의 내 트랙·비아를
   새 PCB 로 옮겨 넣고, 넷이 없어졌거나 다른 넷 패드에 닿거나(부품이 움직임) 끝이 떠 버린 것은 버린 뒤 나머지만 배선한다.

KiCad 대신 UI 의 **배선 편집기**에서 해도 같다: 반자동 잇기·직접 그리기로 넣은 트랙은 내 배선이고, '나머지 자동 배선' 버튼이 3번을 한다.
`route_edit.py` 함수(`connect`, `draw`, `delete`, `delete_net`, `undo`, `redo`, `state`)는 서버 없이도 부를 수 있다.

### 배선 힌트 (금지 영역·넷별 층)

```toml
[route]
prefer = { "COL*" = "B", "ROW*" = "F" }   # 넷 이름 패턴(fnmatch) → 먼저 쓸 층. 다른 층 칸 값 ×2 (막지는 않음)

[[route.keepout]]                          # rect = [x0, y0, x1, y1] 또는 poly = [[x, y], ...] (배치 좌표 mm)
rect = [6.5, 47.5, 12.5, 53.5]
layers = "both"                            # "F" | "B" | "both" (기본)
tracks = true                              # 트랙 금지 (기본 true)
vias = true                                # 비아 금지 (기본 true)
pour = true                                # GND 면 금지 (기본 true)
```

- 금지 영역은 KiCad **규칙 영역**(keepout)으로 만들어 KiCad 에서도 보이고 DRC 가 검사한다. 라우터·배선 편집기는 KiCad 에서 직접 그린
  규칙 영역도 똑같이 피한다 (트랙 금지 = 그 층 막힘, 비아 금지 = 비아 자리 막힘). 안에 패드가 있으면 배선 전에 경고한다.
- 층 선호는 `<이름>.route.json` 으로 PCB 옆에 써서 `router.py` 가 읽는다 (KiCad 넷클래스에는 층 자리가 없다). 배선 편집기의 반자동 잇기도 따른다.
- `--keep-routes` (UI '내 배선 유지') 로 다시 생성하면 KiCad 에서 직접 그린 규칙 영역도 내 트랙과 함께 옮겨 넣는다
  (설정의 `route.keepout` 이 만든 `keepout_<n>` 은 설정에서 다시 만들므로 빼고).
- UI: 6단계(전체 보기는 부품 탭) '배선 힌트' — '금지 영역 그리기' 후 그림에서 사각형을 끌고, 목록에서 층·비아 허용·삭제, '넷별 층' 칸에 `COL*=B, ROW*=F`.
- `examples/split36_hints.toml`: split36 에 금지 영역 2개 + 열 뒷면·행 앞면. 힌트 없이는 두 영역을 지나는 트랙·비아 11개, 힌트로 0
  (DRC 0), 열 넷 뒷면 비율 53 → 96%, 행 넷 뒷면 21 → 6% (트랙 196 → 217, 비아 56 → 61).

배선 품질 보기: `route_quality.py <보드.kicad_pcb>` → 앞·뒷면 배선 그림 PNG 3장(앞면 빨강, 뒷면 파랑, 신호 비아 초록,
GND 비아 회색)과 지표(층별 트랙 길이, 신호·GND 스티칭 비아 수, 45° 배수가 아닌 조각, 예각 꺾임, 짧은 조각, 넷별 우회율).

## 테스트

| 스크립트 | 내용 |
|---|---|
| `regress_duo34.py` | `examples/duo34.toml` 결과가 `keyboards/duo34` 원본과 풋프린트 34개·패드 207개 넷·외곽까지 같은지 (`SAME`) |
| `test_keycodes.py` | 키 글자 → ZMK/QMK 키코드 단위 시험 + KLE(3x5+3 스플릿, 60% 아래 두 줄) → kle.py → splitgen.py 끝까지: 자리별 키코드, 층, 바인딩 수 = transform 키 수, keymap.json 키 수 = LAYOUT |
| `test_edge.py` | 엣지 케이스 35개: 엔코더·OLED·TRRS 조합, Choc 간격·기본 간격, 넓은 키(KLE 1.25u·2u·세로 2u), 스탭(2u·2.25u·세로 2u·6.25u, 리버서블·단면·납땜, Choc 건너뜀), 45° 키, 지름 구멍, 구멍 자동 배치(개수·`pinmap.json`), SOD-123 뒷면, GPIO 부족·잘못된 조합의 친절한 거부 메시지 |
| `test_presets.py` | 프리셋 × 리버서블/단면 × 직결/매트릭스 (무선은 배터리, 유선은 TRRS) |
| `test_firmware.py [--only zmk\|qmk] [이름 일부]` | 예제·프리셋·엣지·가져온 보드의 **ZMK·QMK 설정을 실제로 빌드** (WSL: ZMK 는 west + Zephyr SDK, QMK 는 qmk_firmware + 툴체인; `fw_build.build`). 준비: WSL 에서 `fw/zmk_setup.sh`(`~/zmk-build`, ZMK v0.3 · CMake 3.28 고정)·`fw/qmk_setup.sh`(`~/qmk-build`) 한 번 (각 약 3 GB, sudo 없음). 결과 `testdata/firmware_report.md` |
| `test_router.py` | 두 예제를 자동 배선 → 실패 0, DRC 0, 미배선 0 |
| `test_route_edit.py [예제]` | 배선 편집기: duo34 생성·배선 → 넷 하나 지우고 반자동 잇기 → 트랙·비아·트랙 직접 그리기 → 간격·각도·잘못된 입력 거부 → 되돌리기·다시 → '내 배선 유지' 다시 생성에서 편집한 트랙 유지 → kicad-cli ERC·DRC·패리티 0, 미연결 0, 거버 (자동 배선 2번, 약 1.5분) |
| `score.py` | 점수판: 가져오기 정확도·생성 PASS·고유 DRC·자동 배선 완성도·배선 품질(신호 비아, GND 스티칭, 45° 아닌 조각 비율, 트랙 길이)을 지표로 모아 `testdata/score_history.md` 에 기록 |
| `route_quality.py` | 배선된 PCB → 지표(트랙·비아·45°·예각·짧은 조각·패드 윤곽 기준 우회율) + 그림 (`*_route_both/F/B.png`, 실제 패드 모양, 범례·지표 줄). `test_import.py --route` 가 보드마다 불러 `report_routed.json` 과 `gen/` 에 남김 |
| `report_html.py` | `testdata/report.html`: 보드별 결과·렌더·배선 품질 지표와 그림 |
| `fidelity.py` | 가져오기 정확도: 원본 대비 키 위치·각도, 행·열 분할, MCU 핀이 원본 구멍에 맞는지, TRRS 핀, 부품·구멍 (`testdata/fidelity.json`) |
| `fetch_testdata.py` → `test_import.py [--route]` | 오픈소스 키보드 15개 (`testdata/repos.toml`, 커밋 고정) 를 `import_kicad.py` 로 가져와 생성·검사. 결과 `testdata/report.md` |

`import_kicad.py` 는 기존 KiCad PCB 에서 키 위치·각도, MX/Choc·핫스왑/납땜, 매트릭스 행·열(다이오드 넷 추적) 또는 직결,
MCU 종류·위치·방향·면, 리셋·TRRS·배터리·전원 스위치, 구멍(M2/M3), 엔코더·OLED, 외곽을 읽어 설정을 만든다.
원본이 리버서블(양면 소켓 + MCU 점퍼, 또는 같은 자리 앞·뒤 MCU 풋프린트)이면 리버서블 설정으로 가져오고, 양손 같은 GPIO 가 모자라는 등 리버서블로 안 되면 이유를 적고 단면으로 (`--name` 은 파일·펌웨어 이름 규칙에 맞게 바꿈).
MCU 와 TRRS 잭은 우리 풋프린트 핀이 원본 구멍에 겹치도록 각도 후보(원본 각도 + 90° 단위)마다 최근접 구멍 짝짓기(ICP)로 맞춘다.
KiCad 5 형식은 KiCad 10 파이썬이 읽다 죽으므로 사본을 `kicad-cli pcb upgrade` 로 올려서 읽는다.

## 아직 안 되는 것

- MCU 칩을 기판에 직접 싣는 설계 (Corne v4, Ferris 등) — 모듈 기반만.
- 조이스틱·트랙볼·디스플레이(OLED 128×32 외) 같은 부가 부품, 케이스 생성 연동.
- 리버서블이 아닌 스플릿(왼손·오른손 PCB 가 따로)을 가져오면 PCB 는 한쪽만 (오른손은 KiCad 에서 거울로), 펌웨어는 `board.split = "mirror"` 로 양손.
- MX·Choc 겸용 소켓, Choc v2 전용 소켓 — 원본이 이런 소켓이면 우리 소켓으로 바꾸고 맞춤 오차를 메모로 남김.
- 키별 RGB 의 Choc LED 위치(`[0, -4.7]`)는 실물 미검증.
- 키마다 RGB 를 켠 보드는 자동 배선이 LED 주변에서 다 못 잇는 일이 있다 (E2E 5×3+3: VCC 1·GND 6 남음, 시도 3번 10분).
  LED 패드가 촘촘해 VCC·LED 데이터 선이 같은 좁은 길을 다투고, GND 면이 LED 패드 사이로 못 들어간다 → 배선 편집기·KiCad 에서 마무리.
- 라우터는 순수 파이썬 A* (가중 A* 는 실패가 늘어 쓰지 않음) — 키 60개 근처면 수 분.
