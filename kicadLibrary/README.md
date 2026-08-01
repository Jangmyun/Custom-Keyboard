# KiCad 키보드 라이브러리 (KiCad 10+)

키보드 제작에 쓰는 심볼·풋프린트·3D 모델을 종류별로 정리한 라이브러리 모음입니다.

## 폴더 구조

```
kicadLibrary/
├── symbols/      # 심볼 라이브러리 (.kicad_sym) — 모두 KiCad 10 포맷
├── footprints/   # 풋프린트 라이브러리 (.pretty)
├── 3dmodels/     # 3D 모델 (.3dshapes: step/wrl)
├── licenses/     # 원본 라이브러리 라이선스 보존
└── img/          # README 이미지
```

> 이전에는 GitHub zip을 그대로 풀어 `*-master`/`*-main` 폴더가 뒤섞여 있었습니다.
> 지금은 종류별로 평탄화했고, 레거시 `.lib`/`.dcm` 심볼은 모두 `.kicad_sym`으로 변환했습니다.

## 심볼 라이브러리 (`symbols/`)

| 파일 | 내용 |
| --- | --- |
| `ScottoKeebs.kicad_sym` | Scotto 키보드 심볼 (MCU, 키스위치 등) |
| `keyboard_parts.kicad_sym` | TMK 키보드 파츠 |
| `mkl27z256vfm4.kicad_sym` | Freescale MKL27Z MCU |
| `MX_Alps_Hybrid.kicad_sym` | MX/Alps 하이브리드 스위치 심볼 |
| `dk_Tactile-Switches.kicad_sym` | Digi-Key 택타일 스위치 |
| `PJ-320A_Library.kicad_sym` | TRRS 잭 PJ-320A |
| `PMW3360DM-T2QU.kicad_sym` | PMW3360 광학 센서 |
| `SKQGAFE010.kicad_sym` | ALPS SKQGAFE010 택타일 스위치 |

## 등록 방법 (KiCad 10)

### 1. 심볼 라이브러리
`Preferences > Manage Symbol Libraries > Global Libraries` 에서 `symbols/` 안의
`.kicad_sym` 파일들을 추가합니다.

### 2. 풋프린트 라이브러리
`Preferences > Manage Footprint Libraries > Global Libraries` 에서 `footprints/` 안의
`.pretty` 폴더들을 추가합니다.

### 3. 3D 모델 경로 (선택)
`Preferences > Configure Paths` 에서 환경변수를 등록하면 3D 미리보기가 동작합니다.

| 환경변수 | 값 (이 폴더 기준) |
| --- | --- |
| `SCOTTOKEEBS_KICAD` | `<...>/kicadLibrary` (`ScottoKeebs_*` 풋프린트가 `${SCOTTOKEEBS_KICAD}/3dmodels/...` 참조) |

> 참고: `Keebio-Parts` 풋프린트의 3D 모델 경로는 원본 제작자의 절대경로(`/Users/danny/...`)로
> 하드코딩되어 있어 3D 미리보기가 나오지 않습니다. 필요하면 해당 풋프린트의 model 경로를 직접 수정하세요.

---

## 저작권·라이선스 고지 (Attribution & Licenses)

이 폴더의 라이브러리는 대부분 외부 오픈소스 프로젝트에서 가져온 것입니다. 아래에
각 라이브러리의 출처와 라이선스를 정리합니다. 원본 라이선스 전문은
[`licenses/`](licenses/) 폴더에 보존되어 있으며, 파일 목록은
[`licenses/README.md`](licenses/README.md)를 참고하세요.

> ⚠️ **수정 고지**: 원본 zip을 종류별로 평탄화하고, 레거시 `.lib`/`.dcm` 심볼을
> `.kicad_sym`(KiCad 10)으로 변환했습니다. CC-BY-SA 계열은 "변경 사항 표시" 의무가
> 있으므로, 이 저장소의 파일들은 **원본을 재구성·포맷 변환한 수정본**임을 밝힙니다.

### 1. 자작 (이 프로젝트에서 직접 제작 — 별도 고지 불필요)

| 라이브러리 | 내용 |
| --- | --- |
| `Custom_MCU` (symbol + footprint) | 이 프로젝트에서 만든 MCU/센서 딸보드 풋프린트 |
| `Goosle_Parts` (symbol + footprint) | goosle 키보드 전용 파츠 |
| `CustomLogos` (footprint) | 자체 제작 실크 로고 |

### 2. 외부 라이브러리 — 저작자 표시(Attribution) 필요

| 라이브러리 | 원저작자 / 출처 | 라이선스 |
| --- | --- | --- |
| `ScottoKeebs_*` (Alps·CAD·Choc·Components·Cutout·Hotswap·Hybrid·KH·MCU·MX·NB·Stabilizer) + `ScottoKeebs.kicad_sym` | Joe Scotto — [joe-scotto/scottokeebs](https://github.com/joe-scotto/scottokeebs) (`Extras/ScottoKicad`) | **CC-BY-SA 4.0** ([`licenses/ScottoKeebs.LICENSE`](licenses/ScottoKeebs.LICENSE), [`licenses/CC-BY-SA-4.0.LICENSE`](licenses/CC-BY-SA-4.0.LICENSE)). ※ 상위 라이브러리 집합체 — 아래 3절 참조. ※ 저장소 루트의 *키보드 디자인* 자체는 CC BY-**NC**-SA 4.0(비상업)이나, KiCad 라이브러리는 CC-BY-SA 4.0로 별도 명시됨 |
| `Keebio-Parts` | Keebio — [keebio/Keebio-Parts.pretty](https://github.com/keebio/Keebio-Parts.pretty) | **MIT** ([`licenses/Keebio-Parts.LICENSE`](licenses/Keebio-Parts.LICENSE)) |
| `MX_Alps_Hybrid`, `MX_Only`, `Alps_Only` + `MX_Alps_Hybrid.kicad_sym` | ai03 — [ai03-2725/MX_Alps_Hybrid](https://github.com/ai03-2725/MX_Alps_Hybrid) | **MIT** ([`licenses/MX_Alps_Hybrid.LICENSE`](licenses/MX_Alps_Hybrid.LICENSE)) |
| `key-switches` | ZiTe / siderakb — [siderakb/key-switches.pretty](https://github.com/siderakb/key-switches.pretty) | **MIT** ([`licenses/key-switches.LICENSE`](licenses/key-switches.LICENSE), `footprints/key-switches.pretty/LICENSE`에도 동봉) |
| `dk_Tactile_Switches` + `dk_Tactile-Switches.kicad_sym` | Digi-Key — [Digi-Key/digikey-kicad-library](https://github.com/Digi-Key/digikey-kicad-library) | **CC-BY-SA 4.0** ([`licenses/DigiKey-kicad-library.LICENSE`](licenses/DigiKey-kicad-library.LICENSE)) — 컬렉션으로 재배포 시 저작자 표시 필요 |
| `Seeed_Studio_XIAO_Series` (symbol + footprint) | Seeed Studio — [Seeed-Studio/OPL_Kicad_Library](https://github.com/Seeed-Studio/OPL_Kicad_Library) (3D STEP은 `AMz3D` 제3자 경로 참조) | **CC-BY-SA 4.0** ([`licenses/CC-BY-SA-4.0.LICENSE`](licenses/CC-BY-SA-4.0.LICENSE)) |
| `PMW3360DM-T2QU` (symbol + footprint) | SnapEDA / SnapMagic (부품: PixArt) — [snapeda.com](https://www.snapeda.com/parts/PMW3360DM-T2QU/PixArt/view-part/) | **CC-BY-SA 4.0** ([`licenses/SnapEDA.LICENSE`](licenses/SnapEDA.LICENSE)) — 저작자 표시 필요, 단독 배포는 라이브러리 10개 미만 제한 |
| `SKQGAFE010` (symbol + footprint) | SnapEDA / SnapMagic (부품: ALPS) — [snapeda.com](https://www.snapeda.com/parts/SKQGAFE010/ALPS/view-part/) | **CC-BY-SA 4.0** ([`licenses/SnapEDA.LICENSE`](licenses/SnapEDA.LICENSE)) — 위와 동일 |

### 3. `ScottoKeebs_*`가 상위에서 취합한 라이브러리 (원 README 명시)

`ScottoKeebs_*`는 여러 오픈소스 라이브러리를 재취합한 컬렉션입니다. 원저작자와
라이선스는 다음과 같습니다(출처: ScottoKicad README).

| 원 라이브러리 | 출처 | 라이선스 |
| --- | --- | --- |
| Keyswitch Library | [kiswitch/kiswitch](https://github.com/kiswitch/kiswitch) | MIT / CC-BY-SA 4.0 (듀얼) |
| Raspberry Pi Pico (TPCWare) | [ncarandini/KiCad-RP-Pico](https://github.com/ncarandini/KiCad-RP-Pico) | CC-BY-SA 4.0 |
| Arduino Pro Micro | [g200kg/kicad-lib-arduino](https://github.com/g200kg/kicad-lib-arduino) | CC0-1.0 |
| Marbastlib | [ebastler/marbastlib](https://github.com/ebastler/marbastlib) | CERN-OHL-P-2.0 |
| Kleeb | [crides/kleeb](https://github.com/crides/kleeb) | MIT |
| Keebio | [keebio/Keebio-Parts.pretty](https://github.com/keebio/Keebio-Parts.pretty) | MIT |
| Adafruit | [adafruit/Adafruit_CAD_Parts](https://github.com/adafruit/Adafruit_CAD_Parts) | MIT |

### 4. 퍼블릭 도메인 (표시 의무 없음)

| 라이브러리 | 출처 | 라이선스 |
| --- | --- | --- |
| `PJ-320A_Library` (symbol + footprint) | TRRS 잭 PJ-320A 커뮤니티 라이브러리 | **CC0 1.0** ([`licenses/PJ-320A.LICENSE`](licenses/PJ-320A.LICENSE)) — 저작자 표시 불필요이나 관례상 크레딧 |

### 5. 출처·라이선스 미확인 (주의 필요)

아래 라이브러리는 원본에 라이선스 파일이 없거나 출처를 확정하지 못했습니다.
**상업적 재배포 전에는 원저작자 확인/허락을 권장**합니다.

| 라이브러리 | 확인된 정보 | 비고 |
| --- | --- | --- |
| `keyboard_parts` (symbol + footprint) | hasu(TMK) — [tmk/keyboard_parts.pretty](https://github.com/tmk/keyboard_parts.pretty) | 원 저장소에 **라이선스 파일 없음** → 법적으로는 "all rights reserved". 커뮤니티에서 널리 쓰이나 재배포 시 원저작자 확인 권장 |
| `Kailh_Choc` | 구형 KiCad 포맷(2019)의 Choc 풋프린트 | 원 출처 미확인 |
| `S5ceneKeyboardParts` | "S5cene" 커뮤니티 파츠(HDMI 등) | 라이선스 미확인 |
| `mkl27z256vfm4.kicad_sym` | Freescale/NXP MKL27Z MCU 심볼 | 데이터시트 기반 커뮤니티 심볼, 라이선스 미확인 |

> 이 고지는 성실히 조사한 결과이며 법률 자문이 아닙니다. 특히 5절 항목과
> 상업적 이용(판매·양산)의 경우 각 원저작자의 라이선스를 직접 확인하세요.
