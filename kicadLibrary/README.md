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
