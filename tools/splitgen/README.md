# splitgen

스플릿 키보드 설정(TOML) 하나로 KiCad **회로도와 부품 배치 PCB**를 만든다. **배선은 하지 않는다** — 넷(ratsnest)이 연결된 상태로 KiCad에서 직접 라우팅한다.

```sh
"C:/Program Files/KiCad/10.0/bin/python.exe" splitgen.py examples/split36_matrix.toml
```

KiCad 10 내장 파이썬만 쓴다 (`tomllib`, `pcbnew`). 추가 설치 없음.

## 출력 (`examples/build/<name>/`, `-o` 로 바꿈)

| 파일 | 내용 |
|---|---|
| `<name>.kicad_pcb` | 부품 배치·넷·외곽선·실크. 트랙·비아·GND 면 없음 |
| `<name>.kicad_sch` | 같은 넷의 회로도 (전역 라벨). ERC 0, PCB와 패리티 0 |
| `<name>.pretty/`, `<name>.kicad_sym`, `fp-lib-table`, `sym-lib-table` | 사용자 풋프린트·MCU 심볼 |
| `3d/` | 스위치·소켓·키캡 3D 모델 (KiCad 3D 뷰어) |
| `pinmap.json` | 신호 넷 → 왼손/오른손 GPIO, 키 좌표 (펌웨어·케이스용) |
| `erc.json`, `drc.json` | 검사 결과 |

## 검사 (기본으로 실행, `--no-check` 로 끔)

1. **좌/우 전기 검사** — 저장한 PCB를 다시 읽어 왼손(MCU F 면 + `J*F` 점퍼)과 오른손(뒤집어 B 면 + `J*B` 점퍼) 각각:
   - 신호 넷마다 MCU GPIO 정확히 하나, `pinmap.json` 과 일치, 중복 없음;
   - GND/B+/RST 에 다른 기능 섞임 없음, 3V3 등 쓰면 안 되는 핀 연결 없음;
   - 스위치·다이오드 패드 넷.
2. **kicad-cli** — ERC, DRC(회로도 패리티 포함). 배선 전이라 `unconnected_items` 는 개수만 알린다. 그 밖의 위반(부품 겹침, 구멍 간격, 실크 겹침, 가장자리 간격)은 0 이어야 PASS.
3. `board.max_size` 를 주면 보드 크기.

## 설정

`examples/duo34.toml`(직결), `examples/split36_matrix.toml`(매트릭스) 참고. 좌표는 왼손 기준 mm, y 아래, 각도는 KiCad 방향(반시계 +).

| 키 | 뜻 |
|---|---|
| `layout.rows`, `layout.column_stagger` | 본체 격자. 열별 y 오프셋 (새끼 → 검지) |
| `layout.thumbs` | `{x, y, rot, matrix = [행, 열]}`. 매트릭스 위치 기본값은 (rows, 순번) |
| `layout.keys` | 위 대신 키 전체를 직접 `{x, y, rot, row, col}` 로 |
| `wiring.mode` | `direct` (키마다 GPIO, 다이오드 없음) / `matrix` (COL2ROW, 1N4148 THT) |
| `wiring.diode_offset` | 매트릭스 다이오드 중심, 키 기준 (키와 함께 회전). 기본 `[0, 5.8]` |
| `mcu.preset`, `mcu.at`, `mcu.rotation` | 현재 `supermini_nrf52840` (= `nice_nano_v2`) |
| `parts.reset/battery/power` | `{at, rot, ref_offset}`. 빼면 그 부품 없음 (전원 스위치 없으면 배터리 → B+ 직결) |
| `board.reversible` | 한 장으로 좌우 공용 (MCU 기능이 바뀌는 핀은 솔더 점퍼 자동 배치) |
| `board.outline_boxes`, `board.outline_round` | 키 1u 사각형 + 추가 상자를 부풀렸다 줄여 둥근 외곽 |
| `board.holes`, `board.max_size` | M2 구멍, 최대 크기 |
| `[[silk]]` | `{text, at, size, side}`. `{name}`, `{version}`, `{side}`(LEFT/RIGHT) 치환 |

### 리버서블 MCU 점퍼 규칙

PCB를 뒤집으면 MCU 두 열의 기능이 서로 바뀐다. 줄(같은 높이의 왼·오른 핀)마다:
- 두 핀 다 GPIO → 점퍼 없이 신호 2개 (왼손·오른손 GPIO가 다르므로 `pinmap.json` 에 따로 적힘).
- 전원(B+)·리셋 줄 → 면마다 맞는 넷으로 점퍼. 같은 줄의 GND도 함께.
- GPIO가 하나뿐인 줄 → 신호가 모자랄 때만, 점퍼 2개로 양손 같은 GPIO.
- 3V3 등 → 연결 안 함.

## 회귀 검사

```sh
"C:/Program Files/KiCad/10.0/bin/python.exe" splitgen.py examples/duo34.toml
"C:/Program Files/KiCad/10.0/bin/python.exe" regress_duo34.py
```

`keyboards/duo34/duo34.kicad_pcb` 와 풋프린트 34개(라이브러리 ID·위치·각도·면)와 패드 207개 넷, 외곽 크기가 같으면 `SAME`.

## 아직 안 되는 것

- MCU 프리셋은 nice!nano 배열 하나. XIAO, 유선(Pro Micro + TRRS) 없음.
- 스위치는 리버서블 MX 핫스왑 하나. Choc, 솔더 방식 없음.
- KLE 가져오기, ZMK 설정 생성, 열 단위 splay 없음 (`layout.keys` 로 직접 회전은 가능).
- 부품 자동 배치 없음: MCU·리셋·배터리·전원·구멍 위치는 설정에 적고, 겹치면 DRC가 알려 준다.
- 매트릭스 다이오드 몸통은 스위치 반대 면(소켓 쪽)에 납땜한다 — 실크로 표시하지 않음.
