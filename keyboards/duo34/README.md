# duo34

nice!nano 호환 **SuperMini nRF52840**(알리익스프레스)으로 만드는 34키 무선 스플릿 키보드.

![iso](render_iso.png)

| 항목 | 내용 |
|---|---|
| 키 | 34 (한쪽 5×3 + 엄지 2), Cherry MX **핫스왑**(Kailh MX 소켓), 열 스태거 |
| MCU | SuperMini nRF52840 × 2 (nice!nano v2 핀배열·부트로더 호환) |
| 연결 | 블루투스 (왼손 = 센트럴), 좌우 사이 선 없음 |
| 회로 | 키 직결(다이오드 없음): 스위치 한쪽 GND, 다른 쪽 GPIO |
| PCB | **리버서블 1종** 98.2 × 85.0 mm, 2층 — JLCPCB 100 × 100 mm 이하 최저가 구간, 5장으로 양손 + 여분 3장 |
| 펌웨어 | ZMK v0.3 (`zmk-config/`) |

## 파일

| 파일 | 내용 |
|---|---|
| `gen_pcb.py` | PCB 생성기 (배치 → 자체 2층 A* 자동 배선 → GND 면 → 저장). KiCad 10 파이썬으로 실행 |
| `gen_sch.py` | PCB 넷에서 회로도 생성 (심볼 UUID로 PCB 풋프린트와 연결, 회로도 패리티 0) |
| `duo34.kicad_sch` / `duo34_schematic.pdf` | 회로도 (문서용 — PCB가 원본) |
| `build.sh` | 전체 재생성 + 검증 + 거버 + 렌더 + 케이스 한 번에 |
| `check_pcb.py` | 좌/우 각각 점퍼를 반영해 키→GPIO, GND·B+·RST, 단락 여부 검증 |
| `duo34.kicad_pcb` / `duo34.kicad_pro` | KiCad 10 프로젝트 |
| `duo34.pretty/` | 리버서블 MX 핫스왑, SuperMini, 슬라이드 스위치 풋프린트 |
| `3d/` | KiCad 3D 모델: MX 스위치·Kailh 핫스왑 소켓([kiswitch](https://github.com/kiswitch/keyswitch-kicad-library), MIT / CC-BY-SA 4.0), 1u 키캡(`make_keycap.py`로 생성) |
| `duo34_jlcpcb_gerber.zip` | **JLCPCB 업로드용 거버 + 드릴** |
| `drc.rpt` | DRC 결과 (오류·경고 0) |
| `pinmap.json` | 키 번호 → 왼손/오른손 GPIO |
| `gen_case.py` / `render_case.py` | 3D 프린팅 케이스 생성기 (uv + shapely + trimesh) / 미리보기 렌더 (Blender) |
| `case_{tray,lid,plate}_{left,right}.stl` | 하판 트레이 106.7 × 93.7 × 4.0 mm, MCU 덮개, 보강판 |
| `zmk-config/` | ZMK 사용자 설정 (그대로 새 GitHub 저장소로 올리면 Actions가 펌웨어 빌드) |

다시 만들기 (Git Bash): `./build.sh` — 검증 하나라도 실패하면 멈춘다.

## 키 배치

```
 K0  K1  K2  K3  K4          K4  K3  K2  K1  K0     ← 오른손은 같은 PCB를 뒤집은 것
 K5  K6  K7  K8  K9          K9  K8  K7  K6  K5
K10 K11 K12 K13 K14         K14 K13 K12 K11 K10
            K15 K16         K16 K15
```
열 스태거(새끼 → 검지 안쪽): +7.0, +2.0, 0, +3.0, +5.5 mm. 키 간격 19.05 mm.

## JLCPCB 주문

`duo34_jlcpcb_gerber.zip` 업로드, 나머지는 기본값:
- Layers 2, Dimensions 98.2 × 85 mm (자동 인식), PCB Qty **5**, Thickness 1.6 mm
- Color 초록(추가 비용 없음), Surface Finish HASL
- 전원 스위치 자리의 장공(타원 구멍) 2개는 일반 도금 구멍과 같이 처리된다

최소 치수: 트랙 0.25 mm, 간격 0.2 mm, 비아 0.6 / 0.3 mm, 최소 드릴 0.3 mm — JLCPCB 기본 공정 범위.

## 부품 (양손 합계)

판매처는 판매량·리뷰 수·평점 기준으로 골랐다 (2026-12 기준, 장바구니에는 담지 않음).

| 부품 | 수량 | 비고 | 구매 링크 |
|---|---:|---|---|
| PCB | 2 (5장 주문) | 위 거버 | JLCPCB |
| SuperMini nRF52840 | 2 | nice!nano v2 호환. 핀헤더 동봉. 5개 이상이면 개당 단가 하락 | [WCMCU Store](https://ko.aliexpress.com/item/1005006343285322.html) — 4.7 (129), 4K+ 판매 |
| Li-Po 3.7 V, PH2.0 플러그 | 2 | 옵션 **402030** (4 × 20 × 30 mm, 보호회로 내장). 케이스 PCB 밑 공간 8.5 mm에 들어감. **극성 확인** | [L7ADFJ RC Battery Store](https://ko.aliexpress.com/item/1005008218024646.html) — 4.8 (560), 5K+ 판매 |
| JST PH2.0 2핀 수직 소켓 | 2 | 옵션 Color **Dip** / **PH2.0MM** / **10PCS 2P** | [alinsin Store](https://ko.aliexpress.com/item/1005003115054198.html) — 5.0 (129), 3K+ 판매 |
| SS12D00G3 슬라이드 스위치 | 2 | 20개 묶음. 핀 간격 2.54 / 3.0 mm 둘 다 들어가는 장공 | [StarLanguage Store](https://ko.aliexpress.com/item/1000007042312.html) — 4.9 (187), 1K+ 판매 |
| Kailh MX 핫스왑 소켓 | 34 (+여분) | CPG151101S11. 알리에서 "Kailh hotswap socket MX" 100개 묶음이 흔함 (판매처 미확인) | — |
| MX 스위치 | 34 | 3핀·5핀 모두 가능. 핫스왑이라 소켓이 스위치를 붙잡는 힘이 약하므로 **보강판 사용 권장** | 보유 |
| 1u 키캡 | 34 | | 보유 |
| 6 × 6 mm 택트 스위치 (THT 4핀) | 2 | 리셋 | 보유 |
| M2 × 6 접시머리 나사 | 16 | 한쪽 8개: PCB 5 + MCU 덮개 3 (orcaplate용으로 산 것) | 보유 |
| M2 너트 | 10 | PCB 고정용, 한쪽 5개 | — |
| Ø12.7 × 3 mm 고무발 | 8 | 트레이 밑면 홈 4개 × 2 | 보유 (orcaplate용 40개) |
| 12핀 소켓 (선택) | 4 | MCU 탈착용. 없으면 동봉 핀헤더로 직접 납땜 | — |

## 조립 — 왼손 / 오른손 구분이 핵심

PCB 한 종류를 뒤집어 양손에 쓴다. 실크에 면마다 `LEFT` / `RIGHT` 가 적혀 있다.

| | 왼손 | 오른손 |
|---|---|---|
| 위를 보는 면 | `LEFT: MCU + switches on this side` 가 적힌 면 (F) | 뒤집어 `RIGHT: ...` 면 (B) |
| 스위치·MCU·리셋·전원 스위치 꽂는 면 | 그 면 | 그 면 |
| 납땜할 점퍼 | 그 면의 점퍼 4개 (MCU 자리 안쪽) | 그 면의 점퍼 4개 |

1. **점퍼 먼저**: MCU가 올라갈 면의 솔더 점퍼 4개(MCU 자리 안쪽, 핀 열 사이)를 납으로 이어 준다. MCU를 올리면 가려지므로 반드시 먼저 한다. 반대쪽 면 점퍼는 절대 잇지 않는다 — 이으면 B+ 와 GPIO, GND 와 RST 가 단락된다.
2. **MCU**: 칩·USB 단자가 보이는 면이 위(PCB 반대쪽)를 향하게, USB가 보드 바깥 가장자리(`USB` 표시 쪽)를 향하게 꽂는다.
3. 리셋 버튼, 전원 스위치를 같은 면에 꽂고 반대 면에서 납땜.
4. JST 소켓도 **MCU와 같은 면**에 꽂는다 (배터리는 MCU 덮개 천장에 붙는다). `+` 표시가 배터리 빨간 선 쪽. 알리 배터리는 극성이 반대인 제품이 있으니 꽂기 전에 멀티미터로 확인.
5. **핫스왑 소켓은 스위치를 꽂는 면의 반대 면**(왼손 = B, 오른손 = F)에 17개 납땜한다. 스위치마다 양면에 소켓 패드가 2개씩 있는데 그 면의 패드만 쓰고, 다른 면의 빈 소켓 패드는 그대로 둔다.
   소켓 구멍은 앞/뒤 장착 두 자리를 합친 장공이라 길쭉하게 보이는 것이 정상이다.
6. 보강판에 스위치를 끼운 뒤 PCB 위에서 소켓에 눌러 꽂는다 (스위치는 납땜하지 않는다).

## 케이스 (3D 프린팅) — 핫스왑 저상형

![case](case_preview.png)

| 밑면: 소켓 노출 | 덮개를 들어 올린 모습 |
|---|---|
| ![bottom](case_preview_bottom.png) | ![open](case_preview_open.png) |

| 파일 (양손 `_left` / `_right`) | 내용 | 출력 |
|---|---|---|
| `case_tray_*.stl` | 하판 트레이. 바닥 2.4 mm, 벽은 PCB 윗면까지 | 바닥이 아래, 서포트 없음 |
| `case_lid_*.stl` | MCU 덮개 (배터리 포함) | 윗면이 아래로 놓여 있음 (서포트 없음) |
| `case_plate_*.stl` | 스위치 보강판 1.5 mm | 그대로 |

- **높이**: 케이스 밑면 ~ PCB 윗면 4.0 mm, 덮개 윗면 16.7 mm, 키캡 윗면 약 23.6 mm (+ 고무발 2.4 mm).
- **핫스왑 소켓 노출**: 소켓 자리마다 바닥에 창을 뚫어 소켓이 바닥 두께 안에 들어간다.
  소켓 밑면은 케이스 밑면보다 **0.4 mm 위**라 평평한 곳에 놓아도 닿지 않고, 고무발(Ø12.7 × 3 mm, 홈 0.6 mm)을 붙이면 책상에서 약 **2.8 mm** 떨어진다.
- **MCU 덮개**: MCU를 완전히 덮고, 천장에 배터리(402030)를 양면테이프로 붙인다 (MCU 부품 위 0.4 mm 여유, 배터리 밑면에 캡톤 테이프 권장).
  USB 쪽 끝에 USB-C 플러그 구멍(13 × 8 mm), 리셋 쪽 벽에 배터리 선 홈. 트레이 기둥 3개에 **M2 × 6 접시머리 나사**로 고정.
- **노출**: 리셋 버튼, 전원 스위치, JST 소켓은 덮개 밖 (손가락으로 바로 조작).
- **PCB 고정**: 바닥 밑에서 M2 × 6 접시머리 나사 5개 → PCB 위에서 **M2 너트**. 나사 끝은 PCB 위 2 mm라 보강판(PCB 위 3.5 mm부터)에 닿지 않는다.
- **THT 핀 꼬리**: MCU·리셋·JST·전원 스위치 핀 밑은 바닥에 1.2 mm 홈 → 핀은 PCB 밑으로 **1.0 mm 이하**로 자른다.
- **고무발**: 소켓 창이 촘촘해서 Ø12.7 발이 바닥에 다 들어갈 자리가 모서리에 없다. 세 모서리는 케이스 외곽을 둥글게 조금 부풀려 발 자리를 만들었다 (왼쪽 위·오른쪽 위·오른쪽 아래), 왼쪽 아래는 MCU 밑.
- 오른손은 `_right` 파일(거울상). 생성: `gen_case.py` (uv), 미리보기: `render_case.py` (Blender).

## 펌웨어

1. `zmk-config/` 내용을 새 GitHub 저장소(예: `zmk-config-duo34`)의 루트로 올린다.
2. Actions 탭 → 빌드 완료 후 `firmware` 아티팩트 다운로드: `duo34_left-nice_nano_v2-zmk.uf2`, `duo34_right-...uf2`, `settings_reset-...uf2`.
3. 각 MCU를 USB로 연결하고 리셋 버튼을 **두 번 빠르게** 눌러 `NICENANO` 드라이브가 뜨면 해당 uf2 복사.
4. 처음 짝지을 때나 좌우 연결이 안 될 때: 양쪽에 `settings_reset` 을 먼저 올린 다음 각 펌웨어를 다시 올린다.

기본 키맵(`zmk-config/config/duo34.keymap`, 그림 `keymap.svg` — keymap-drawer로 생성):

![keymap](keymap.svg)

- 엄지: 왼쪽 `Tab/NAV` `Space`, 오른쪽 `Enter/SYM` `Backspace`
- 홈/아랫줄 모드탭: A·; = Ctrl, Z·/ = Shift, X·. = Alt, C·, = GUI
- NAV: 숫자, 방향키, **한/영(LANG1)**, 한자(LANG2), 볼륨
- NAV + SYM 동시: 블루투스 프로필 0~4, 출력 전환, 부트로더

## 검증 상태

- KiCad DRC: 오류 0, 경고 0, 미연결 0, 회로도 패리티 0 (`drc.rpt`)
- KiCad ERC: 0 (`erc.rpt`)
- 3D: `render_iso.png` (왼손). 스위치·소켓·키캡 모델이 `${KIPRJMOD}/3d` 로 연결돼 KiCad 3D 뷰어에서 바로 보인다.
- `check_pcb.py`: 좌/우 모두 PASS (키 17개 → 서로 다른 GPIO, GND/B+/RST 정상, 3V3 미사용, 단락 없음)
- ZMK 빌드는 로컬에서 돌려 보지 못했다. 첫 Actions 빌드 결과를 확인할 것.
- 실물 미검증 항목: SuperMini 클론별 핀헤더 위치 편차, SS12D00G3 실제 핀 간격(장공으로 대응), 리버서블 소켓 패드(-5.08 줄 패드를 장공에서 0.1 mm 바깥으로 옮기고 모서리를 깎음 — 소켓 다리가 패드 안쪽 끝을 살짝 벗어날 수 있음).
