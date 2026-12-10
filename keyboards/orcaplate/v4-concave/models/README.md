# 충돌 검사용 모델

| 파일 | 원본 | 라이선스 |
|------|------|----------|
| `mx_switch_raw.stl` | `kicadLibrary/3dmodels/ScottoKeebs_CAD.3dshapes/MX_CAD.step` (SW_Cherry_MX_PCB) | CC-BY-SA 4.0 (Joe Scotto, ScottoKicad) |
| `keycap_1u_raw.stl` | `kicadLibrary/3dmodels/ScottoKeebs_CAD.3dshapes/MX_1.00u_CAD.step` | CC-BY-SA 4.0 (Joe Scotto, ScottoKicad) |

변환: `uv run --with cadquery-ocp python step2stl.py <in.step> <out.stl>` (OpenCascade, 선형 편차 0.05 mm).
좌표는 원본 그대로(KiCad 기준). 상판 기준 배치는 `gen_concave.py`/`check_collision.py`의 `load_models` 참고.
