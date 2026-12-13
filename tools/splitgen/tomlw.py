"""TOML 값 쓰기 (가져오기·KLE·웹 UI·테스트가 함께 씀). 글자는 이스케이프, 키는 필요하면 따옴표, NaN 은 거부."""
import json
import math
import re


def key(k):
    k = str(k)
    return k if re.match(r"^[A-Za-z0-9_-]+$", k) else json.dumps(k, ensure_ascii=False)


def value(v):
    if isinstance(v, bool):
        return "true" if v else "false"
    if isinstance(v, str):
        return json.dumps(v, ensure_ascii=False)       # JSON 문자열 이스케이프는 TOML 기본 문자열과 호환
    if isinstance(v, int):
        return str(v)
    if isinstance(v, float):
        if not math.isfinite(v):
            raise ValueError(f"TOML 에 쓸 수 없는 수: {v}")
        return f"{v:.3f}".rstrip("0").rstrip(".") if v != int(v) else f"{v:.1f}"
    if isinstance(v, (list, tuple)):
        return "[" + ", ".join(value(x) for x in v) + "]"
    if isinstance(v, dict):
        return "{ " + ", ".join(f"{key(k)} = {value(x)}" for k, x in v.items()) + " }"
    if v is None:
        raise ValueError("TOML 에는 빈 값(null)이 없음")
    raise TypeError(f"TOML 로 못 쓰는 값: {type(v).__name__}")
