"""splitgen 웹 UI v0 — 로컬 서버. 브라우저에서 키·부품을 보며 배치하고, 생성·검사·자동 배선을 돌린다.

실행: "C:/Program Files/KiCad/10.0/bin/python.exe" ui/server.py [--port 8765] [--no-browser]
  → http://127.0.0.1:8765

구조: 미리보기(설정 → 모델 → 부품 패드·외곽)는 이 프로세스에서 바로 계산 (pcbnew 는 풋프린트 모양·외곽 계산에만).
생성·자동 배선·거버는 splitgen.py 를 따로 띄워 돌리고, 진행 로그는 작업 번호로 가져간다.
배선 편집기(/api/edit*)는 생성된 PCB 를 route_edit.py 로 이 프로세스에서 바로 고치고 (잇기·그리기·지우기·되돌리기),
나머지 자동 배선·DRC/거버 다시는 router.py / route_edit.py check 를 작업으로 띄운다.
펌웨어 빌드(/api/firmware)는 fw_build.py 를 작업으로 띄워 WSL 에서 .uf2/.hex 를 만든다 (GitHub Actions 없이).
설정은 서버가 TOML ↔ JSON 을 맡는다 (브라우저는 JSON 만 고친다). TOML 주석은 다시 쓸 때 사라진다.
작업 파일: ui/work/<이름>/ (설정 <이름>.toml, 생성 결과)
"""
import argparse
import itertools
import json
import mimetypes
import re
import subprocess
import sys
import threading
import time
import tomllib
import traceback
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import unquote, urlparse

UI = Path(__file__).parent
ROOT = UI.parent
sys.path.insert(0, str(ROOT))

import pcbnew  # noqa: E402

import holes  # noqa: E402
import fw_build  # noqa: E402
import kicad_pcb  # noqa: E402
import tomlw  # noqa: E402
import model  # noqa: E402
import route_edit  # noqa: E402
from mcu import PRESETS  # noqa: E402

WORK = UI / "work"
WORK.mkdir(exist_ok=True)
PY = sys.executable
KICAD = r"C:/Program Files/KiCad/10.0/bin/kicad.exe"


# ---------------------------------------------------------------- TOML 쓰기
tv = tomlw.value


def to_toml(cfg):
    out = []
    for k, v in cfg.items():
        if not isinstance(v, (dict, list)) or (isinstance(v, list) and not (v and isinstance(v[0], dict))):
            out.append(f"{tomlw.key(k)} = {tv(v)}")
    for k, v in cfg.items():
        if isinstance(v, dict):
            out += ["", f"[{tomlw.key(k)}]"]
            for kk, vv in v.items():
                if isinstance(vv, list) and vv and isinstance(vv[0], (dict, list)) and len(vv) > 2:
                    out.append(f"{tomlw.key(kk)} = [")
                    out += [f"  {tv(x)}," for x in vv]
                    out.append("]")
                else:
                    out.append(f"{tomlw.key(kk)} = {tv(vv)}")
    for k, v in cfg.items():
        if isinstance(v, list) and v and isinstance(v[0], dict):
            for item in v:
                out += ["", f"[[{tomlw.key(k)}]]"] + [f"{tomlw.key(kk)} = {tv(vv)}" for kk, vv in item.items()]
    return "\n".join(out) + "\n"


# ---------------------------------------------------------------- 미리보기
_fp_cache = {}
_board = pcbnew.BOARD()
_lock = threading.Lock()          # pcbnew 는 스레드 안전하지 않다
OX, OY = kicad_pcb.OX, kicad_pcb.OY


def fp_geom(q, m):
    """부품 풋프린트를 원점·0° 로 만들어 패드·몸통 모양을 뽑는다 (종류별 캐시)."""
    key = (q["fp"], m["mcu"]["preset"] if q["kind"] == "mcu" else "", m["reversible"] if q["kind"] == "mcu" else "",
           q.get("pitch"), q.get("hole_d"), str(q.get("stab")))       # 스탭 붙은 스위치는 다른 모양      # 크기 변형(배터리 패드 간격·구멍 지름)도 따로
    if key in _fp_cache:
        return _fp_cache[key]
    fp = kicad_pcb.make_fp(q, _board, m)
    pads = []
    for p in fp.Pads():
        pos = p.GetFPRelativePosition()
        lay = ("F" if p.IsOnLayer(pcbnew.F_Cu) else "") + ("B" if p.IsOnLayer(pcbnew.B_Cu) else "")
        shape = {pcbnew.PAD_SHAPE_CIRCLE: "circle", pcbnew.PAD_SHAPE_OVAL: "oval"}.get(p.GetShape(), "rect")
        pads.append(dict(n=p.GetNumber(), x=round(pcbnew.ToMM(pos.x), 3), y=round(pcbnew.ToMM(pos.y), 3),
                         w=round(pcbnew.ToMM(p.GetSizeX()), 3), h=round(pcbnew.ToMM(p.GetSizeY()), 3),
                         a=round(p.GetFPRelativeOrientation().AsDegrees(), 2), shape=shape, layer=lay,
                         hole=round(pcbnew.ToMM(p.GetDrillSizeX()), 3) if p.GetDrillSizeX() else 0,
                         npth=p.GetAttribute() == pcbnew.PAD_ATTRIB_NPTH))
    xs, ys = [], []
    for g in fp.GraphicalItems():
        if g.GetLayer() in (pcbnew.F_SilkS, pcbnew.F_Fab, pcbnew.F_CrtYd, pcbnew.B_Fab, pcbnew.B_SilkS):
            b = g.GetBoundingBox()
            xs += [pcbnew.ToMM(b.GetLeft()), pcbnew.ToMM(b.GetRight())]
            ys += [pcbnew.ToMM(b.GetTop()), pcbnew.ToMM(b.GetBottom())]
    for p in pads:
        r = max(p["w"], p["h"]) / 2
        xs += [p["x"] - r, p["x"] + r]
        ys += [p["y"] - r, p["y"] + r]
    g = dict(pads=pads, box=[min(xs), min(ys), max(xs), max(ys)] if xs else [-1, -1, 1, 1])
    _fp_cache[key] = g
    return g


_holes_cache = {}


def auto_holes(cfg):
    """board.holes = "auto" 또는 버튼: 구멍 자동 배치 (holes.py). 같은 설정(구멍 빼고)이면 지난 결과를 다시 쓴다."""
    c = dict(cfg, board=dict(cfg.get("board", {}), holes="auto"))
    key = json.dumps(c, sort_keys=True)
    if key not in _holes_cache:
        if len(_holes_cache) > 20:
            _holes_cache.clear()
        _holes_cache[key] = holes.auto(c)
    return _holes_cache[key]


def preview(cfg):
    if cfg.get("board", {}).get("holes") == "auto":     # 고른 자리를 그려 준다 (설정은 "auto" 그대로)
        cfg = dict(cfg, board=dict(cfg["board"], holes=[h["at"] for h in auto_holes(cfg)[0]]))
    m = model.build(cfg)
    ol = kicad_pcb.outline_of(m)
    pts = ol.Outline(0)
    outline = [[round(pcbnew.ToMM(pts.CPoint(i).x) - OX, 3), round(pcbnew.ToMM(pts.CPoint(i).y) - OY, 3)]
               for i in range(pts.PointCount())]
    bb = ol.BBox()
    size = [round(pcbnew.ToMM(bb.GetWidth()), 1), round(pcbnew.ToMM(bb.GetHeight()), 1)]
    parts = []
    for q in m["parts"]:
        g = fp_geom(q, m)
        parts.append(dict(ref=q["ref"], kind=q["kind"], at=list(q["at"]), rot=q["rot"], back=q["back"],
                          value=q["value"], nets=q["nets"], fp=q["fp"][-1], geom_key=f'{q["fp"]}|{q["kind"]}', **g))
    return dict(parts=parts, outline=outline, size=size, signals=m["signals"], reversible=m["reversible"],
                mode=m["mode"], keys=m["keys"], mcu=m["mcu"]["preset"], roles=m["roles"],
                unit=list(model.unit_xy(m["layout"])))         # 키 간격 [가로, 세로] mm (Choc 기본 18 × 17) — 키캡 그리기


# ---------------------------------------------------------------- 생성 작업
JOBS = {}


def safe_name(s):
    return re.sub(r"[^\w.-]", "_", s)[:40] or "board"


_name_locks = {}
_job_seq = itertools.count()


def run_job(jid, cfg, opts):
    """작업 하나: 실패해도 done 을 세워 화면이 기다리지 않게, 같은 보드 이름은 한 번에 하나씩 (같은 폴더)."""
    j = JOBS[jid]
    try:
        name = safe_name(cfg.get("name", "board"))
        lock = _name_locks.setdefault(name, threading.Lock())
        with lock:
            _run_job(j, name, cfg, opts)
    except Exception as e:  # noqa: BLE001 — 화면에 그대로 보여 준다
        j["log"].append(f"오류: {type(e).__name__}: {e}")
        j["rc"] = -1
        j["result"] = dict(files=[])
    finally:
        j["done"] = True
        j["seconds"] = round(time.time() - j["t0"], 1)


def _run_job(j, name, cfg, opts):
    d = WORK / name
    d.mkdir(parents=True, exist_ok=True)
    tpath = d / f"{name}.toml"
    tpath.write_text(to_toml(cfg), encoding="utf-8")
    out = d / "gen"
    args = [PY, "-u", str(ROOT / "splitgen.py"), str(tpath), "-o", str(out), "--render"]
    args += [f"--{o}" for o in ("route", "gerber", "plate") if opts.get(o)]
    if opts.get("route") and opts.get("keep_routes"):      # KiCad 에서 그린 트랙(그룹 autoroute 밖)을 옮겨 넣고 나머지만
        args.append("--keep-routes")
    j["cmd"] = " ".join(Path(a).name if i < 3 else a for i, a in enumerate(args))
    p = subprocess.Popen(args, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, encoding="utf-8",
                         errors="replace", cwd=ROOT)
    for line in p.stdout:
        if "image handler" not in line:
            j["log"].append(line.rstrip())
    p.wait()
    j["rc"] = p.returncode
    j["result"] = collect(out, opts.get("route"))


def collect(out, routed):
    """생성 폴더 → 화면에 줄 결과 (파일 목록, 펌웨어 zip, DRC, 배선 트랙·비아, 핀 배정)."""
    fw = [d for d in (out / "zmk-config", out / "qmk") if d.is_dir()]
    res = dict(files=[], firmware=[d.name for d in fw])      # 펌웨어 종류 (화면 7단계 안내)
    if fw:                    # 펌웨어 설정 폴더는 zip 하나로 내려받게
        import zipfile
        with zipfile.ZipFile(out / "firmware.zip", "w", zipfile.ZIP_DEFLATED) as zf:
            for d in fw:
                for f in d.rglob("*"):
                    if f.is_file():
                        zf.write(f, f.relative_to(out).as_posix())
    for f in sorted(out.glob("*")):
        if f.is_file():
            res["files"].append(f.relative_to(WORK).as_posix())
    try:
        drc = json.loads((out / "drc.json").read_text(encoding="utf-8"))
        res["drc"] = [dict(type=v["type"], desc=v["description"], items=[
            dict(d=i["description"], x=i["pos"]["x"] - OX, y=i["pos"]["y"] - OY) for i in v.get("items", [])])
                      for v in drc["violations"] + drc.get("schematic_parity", [])]
        res["unconnected"] = len(drc.get("unconnected_items", []))
    except (OSError, ValueError, KeyError):
        pass
    pcb = main_pcb(out)
    if routed and pcb:           # 배선 결과를 미리보기에 겹쳐 그리도록 트랙·비아 좌표
        try:
            with _lock:
                b = pcbnew.LoadBoard(str(pcb))
                tr, vi = [], []
                for t in b.GetTracks():
                    if t.Type() == pcbnew.PCB_VIA_T:
                        vi.append([round(pcbnew.ToMM(t.GetPosition().x) - OX, 3), round(pcbnew.ToMM(t.GetPosition().y) - OY, 3)])
                    else:
                        tr.append([round(pcbnew.ToMM(t.GetStart().x) - OX, 3), round(pcbnew.ToMM(t.GetStart().y) - OY, 3),
                                   round(pcbnew.ToMM(t.GetEnd().x) - OX, 3), round(pcbnew.ToMM(t.GetEnd().y) - OY, 3),
                                   0 if t.GetLayer() == pcbnew.F_Cu else 1])
                res["tracks"], res["vias"] = tr, vi
        except OSError:
            pass
    try:
        res["pinmap"] = json.loads((out / "pinmap.json").read_text(encoding="utf-8"))["signals"]
    except (OSError, ValueError, KeyError):
        pass
    return res


def main_pcb(out):
    """생성 폴더의 보드 .kicad_pcb (플레이트·시험용 사본 빼고). 없으면 None."""
    c = [f for f in sorted(out.glob("*.kicad_pcb")) if not f.stem.endswith(("_plate", "_routed"))]
    pref = out / f"{out.parent.name}.kicad_pcb"
    return pref if pref in c else (c[0] if c else None)


# ---------------------------------------------------------------- 배선 편집기 (route_edit.py)
def edit_pcb(name):
    """보드 이름 → ui/work/<이름>/gen/<보드>.kicad_pcb (WORK 안만). 없으면 None."""
    if not isinstance(name, str) or not name.strip():
        return None
    d = (WORK / safe_name(name) / "gen").resolve()
    if WORK.resolve() not in d.parents or not d.is_dir():
        return None
    return main_pcb(d)


def edit_state(pcb, timing=None):
    """편집기 그림 자료 + 미리보기 좌표와의 차이(off: 미리보기 = 보드 − off) + 파일 경로 (ui/work 기준)."""
    st = route_edit.state(pcb, timing)
    st["off"] = [OX, OY]
    st["file"] = pcb.relative_to(WORK.resolve()).as_posix()
    return st


def warm(pcb):
    """편집기를 열면 격자(패드 칸)를 미리 만들어 둔다 → 첫 잇기·그리기가 빠르게."""
    try:
        with _lock:
            route_edit.grid(route_edit.load(pcb), pcb)
    except Exception:  # noqa: BLE001 — 미리 만들기는 실패해도 편집 때 다시
        pass


def run_edit_job(jid, name, kind, pcb):
    """편집기의 긴 작업: 나머지 자동 배선(router.py, 내 배선 유지) / DRC·거버 다시(route_edit.py check). 같은 보드 작업과 겹치지 않게."""
    j = JOBS[jid]
    try:
        with _name_locks.setdefault(safe_name(name), threading.Lock()):
            if kind == "route":
                route_edit.snapshot(pcb)            # 되돌리기로 배선 전으로
                args = [PY, "-u", str(ROOT / "router.py"), str(pcb)]
            else:
                args = [PY, "-u", str(ROOT / "route_edit.py"), "check", str(pcb)]
            j["cmd"] = " ".join(Path(a).name for a in args)
            p = subprocess.Popen(args, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, encoding="utf-8",
                                 errors="replace", cwd=ROOT)
            for line in p.stdout:
                if "image handler" not in line:
                    j["log"].append(line.rstrip())
            p.wait()
            j["rc"] = p.returncode
            if kind == "route":
                route_edit.mark_saved(pcb)
            j["result"] = collect(pcb.parent, True)
    except Exception as e:  # noqa: BLE001
        j["log"].append(f"오류: {type(e).__name__}: {e}")
        j["rc"] = -1
        j["result"] = dict(files=[])
    finally:
        j["done"] = True
        j["seconds"] = round(time.time() - j["t0"], 1)


_fw_env = {}


def fw_env(kind):
    """WSL 에 그 종류(zmk|qmk) 빌드 환경이 있는지 (wsl 띄우기가 1초쯤 걸려 1분 캐시)."""
    hit = _fw_env.get(kind)
    if not hit or time.time() - hit[1] > 60:
        try:
            hit = (fw_build.have(kind), time.time())
        except OSError:          # wsl 없음
            hit = (False, time.time())
        _fw_env[kind] = hit
    return hit[0]


def fw_files(gen):
    """생성 폴더의 빌드한 펌웨어 파일 (ui/work 기준 경로)."""
    d = gen / "firmware_bin"
    return [f.relative_to(WORK).as_posix() for f in sorted(d.glob("*")) if f.suffix in fw_build.FW_EXT] if d.is_dir() else []


def run_fw_job(jid, name, gen):
    """펌웨어 빌드 작업 (fw_build.py). 같은 보드의 생성·배선과 겹치지 않게."""
    j = JOBS[jid]
    try:
        with _name_locks.setdefault(safe_name(name), threading.Lock()):
            args = [PY, "-u", str(ROOT / "fw_build.py"), str(gen)]
            j["cmd"] = "fw_build.py " + gen.relative_to(WORK).as_posix()
            p = subprocess.Popen(args, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, encoding="utf-8",
                                 errors="replace", cwd=ROOT)
            for line in p.stdout:
                j["log"].append(line.rstrip())
            p.wait()
            j["rc"] = p.returncode
            j["result"] = dict(files=fw_files(gen))
    except Exception as e:  # noqa: BLE001
        j["log"].append(f"오류: {type(e).__name__}: {e}")
        j["rc"] = -1
        j["result"] = dict(files=[])
    finally:
        j["done"] = True
        j["seconds"] = round(time.time() - j["t0"], 1)


def new_job():
    now = time.time()
    for k in [k for k, j in JOBS.items() if j["done"] and now - j["t0"] > 3600]:     # 끝난 지 오래된 작업은 버린다
        del JOBS[k]
    jid = f"{int(now * 1000)}_{next(_job_seq)}"
    JOBS[jid] = dict(log=[], done=False, t0=now)
    return jid


# ---------------------------------------------------------------- HTTP
def examples():
    out = []
    for f in sorted((ROOT / "examples").glob("*.toml")):
        out.append(dict(name=f.stem, path=f.relative_to(ROOT).as_posix()))
    for f in sorted((ROOT / "testdata" / "work").glob("*/*.toml")):
        out.append(dict(name="가져옴: " + f.stem, path=f.relative_to(ROOT).as_posix()))
    for f in sorted(WORK.glob("*/*.toml")):
        out.append(dict(name="작업: " + f.stem, path=f.relative_to(ROOT).as_posix()))
    return out


class H(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def send(self, code, body, ctype="application/json; charset=utf-8"):
        b = body if isinstance(body, bytes) else json.dumps(body, ensure_ascii=False).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(b)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(b)

    def body(self):
        n = int(self.headers.get("Content-Length", 0))
        return json.loads(self.rfile.read(n) or b"{}")

    def do_GET(self):
        u = urlparse(self.path)
        path = unquote(u.path)
        if path in ("/", "/index.html"):
            return self.send(200, (UI / "index.html").read_bytes(), "text/html; charset=utf-8")
        if path == "/api/examples":
            return self.send(200, dict(examples=examples(), presets=sorted(PRESETS), switches=list(model.SWITCHES),
                                       wireless=sorted(k for k, v in PRESETS.items() if v.get("wireless"))))
        if path == "/api/load":
            q = dict(x.split("=", 1) for x in u.query.split("&") if "=" in x)
            f = (ROOT / unquote(q.get("path", ""))).resolve()
            if ROOT.resolve() not in f.parents or f.suffix != ".toml":
                return self.send(400, dict(error="잘못된 경로"))
            text = f.read_text(encoding="utf-8")
            return self.api_parse(text)
        if path.startswith("/api/job/"):
            j = JOBS.get(path.rsplit("/", 1)[1])
            if not j:
                return self.send(404, dict(error="작업 없음"))
            try:
                since = int(dict(x.split("=", 1) for x in u.query.split("&") if "=" in x).get("since", 0))
            except ValueError:
                since = 0
            return self.send(200, dict(log=j["log"][since:], n=len(j["log"]), done=j["done"], rc=j.get("rc"),
                                       result=j.get("result"), seconds=j.get("seconds"), cmd=j.get("cmd")))
        if path == "/api/edit/state":       # 배선 편집기: 보드 그림·남은 연결
            q = dict(x.split("=", 1) for x in u.query.split("&") if "=" in x)
            name = unquote(q.get("name", ""))
            pcb = edit_pcb(name)
            if not pcb:
                return self.send(200, dict(error="생성된 보드가 없어요 — 먼저 생성(4단계)·배선(6단계)을 돌리세요"))
            lock = _name_locks.setdefault(safe_name(name), threading.Lock())
            if not lock.acquire(blocking=False):
                return self.send(200, dict(error="이 보드는 생성·배선 작업 중이에요 — 끝난 뒤에 다시", busy=True))
            try:
                with _lock:
                    st = edit_state(pcb)
            except route_edit.EditError as e:
                return self.send(200, dict(error=str(e)))
            finally:
                lock.release()
            if q.get("warm"):
                threading.Thread(target=warm, args=(pcb,), daemon=True).start()
            return self.send(200, st)
        if path.startswith("/files/"):
            f = (WORK / path[len("/files/"):]).resolve()
            if WORK.resolve() not in f.parents or not f.is_file():
                return self.send(404, dict(error="파일 없음"))
            ctype = mimetypes.guess_type(f.name)[0] or "application/octet-stream"
            return self.send(200, f.read_bytes(), ctype)
        self.send(404, dict(error="없음"))

    def api_parse(self, text):
        try:
            cfg = tomllib.loads(text)
        except tomllib.TOMLDecodeError as e:
            return self.send(200, dict(error=f"TOML 문법: {e}"))
        return self.api_model(cfg, text)

    def api_model(self, cfg, text=None):
        try:
            with _lock:
                pv = preview(cfg)
        except Exception as e:  # noqa: BLE001 — 설정 오류를 화면에 그대로 보여 준다
            return self.send(200, dict(cfg=cfg, toml=text or to_toml(cfg), error=f"{type(e).__name__}: {e}",
                                       trace=traceback.format_exc(limit=3)))
        return self.send(200, dict(cfg=cfg, toml=text or to_toml(cfg), preview=pv))

    def same_origin(self):
        """다른 웹페이지가 이 로컬 서버를 조작하지 못하게: JSON 요청이고, Origin(있으면)·Host 가 이 서버."""
        host = self.headers.get("Host", "")
        origin = self.headers.get("Origin")
        me = {f"127.0.0.1:{self.server.server_address[1]}", f"localhost:{self.server.server_address[1]}"}
        ctype = self.headers.get("Content-Type", "").split(";")[0].strip()
        return host in me and (origin is None or origin.split("//", 1)[-1] in me) and ctype == "application/json"

    def do_POST(self):
        path = urlparse(self.path).path
        if not self.same_origin():
            return self.send(403, dict(error="이 서버 화면에서 보낸 요청만 받는다"))
        try:
            b = self.body()
        except ValueError:
            return self.send(400, dict(error="JSON 이 아님"))
        if not isinstance(b, dict):
            return self.send(400, dict(error="JSON 객체가 아님"))
        try:
            return self.route_post(path, b)
        except (KeyError, TypeError) as e:       # 빠진 필드·잘못된 모양: 처리기가 죽지 않고 400
            return self.send(400, dict(error=f"잘못된 요청: {type(e).__name__}: {e}"))

    def route_post(self, path, b):
        if path == "/api/parse":
            return self.api_parse(b.get("toml", ""))
        if path == "/api/model":
            return self.api_model(b["cfg"])
        if path == "/api/auto_holes":     # 구멍 자동 배치 → 좌표 목록 (화면이 board.holes 에 넣고, 되돌리기는 화면 몫)
            if not isinstance(b["cfg"], dict):
                return self.send(400, dict(error="cfg 가 표(객체)가 아님"))
            try:
                with _lock:
                    info, n = auto_holes(b["cfg"])
            except Exception as e:  # noqa: BLE001 — 설정 오류를 화면에 그대로
                return self.send(200, dict(error=f"{type(e).__name__}: {e}"))
            return self.send(200, dict(holes=[h["at"] for h in info], info=info, wanted=n))
        if path == "/api/open":     # 생성 결과를 KiCad 프로젝트 관리자로 연다
            f = (WORK / b.get("path", "")).resolve()
            if WORK.resolve() not in f.parents or f.suffix != ".kicad_pro" or not f.is_file():
                return self.send(400, dict(error="잘못된 경로"))
            subprocess.Popen([KICAD, str(f)], cwd=f.parent)
            return self.send(200, dict(ok=True))
        if path == "/api/import":    # 기존 KiCad PCB → 설정 (사본을 올려서 읽고, 원본은 건드리지 않음)
            src = Path(b.get("path", "").strip().strip('"'))
            if src.suffix != ".kicad_pcb" or not src.is_file():
                return self.send(200, dict(error=f"KiCad PCB 파일이 아님: {src}"))
            name = safe_name(src.stem)
            d = WORK / name
            from import_kicad import prepare
            pcb = prepare(src, d / "import")
            r = subprocess.run([PY, str(ROOT / "import_kicad.py"), str(pcb), "-o", str(d / f"{name}.toml"), "--name", name],
                               capture_output=True, text=True, encoding="utf-8", errors="replace")
            if r.returncode:
                lines = [l for l in (r.stdout + r.stderr).splitlines() if "image handler" not in l]
                return self.send(200, dict(error="가져오기 실패: " + (lines[-1] if lines else "?")))
            return self.api_parse((d / f"{name}.toml").read_text(encoding="utf-8"))
        if path == "/api/kle":
            import kle
            unit = b.get("unit", 19.05)       # 키 간격 mm (Choc = [18, 17]): 수 하나 또는 [가로, 세로]
            if not (isinstance(unit, (int, float)) or (isinstance(unit, list) and len(unit) == 2
                                                        and all(isinstance(v, (int, float)) for v in unit))):
                return self.send(400, dict(error="unit 은 수 또는 [가로, 세로]"))
            try:
                text, _ = kle.convert(json.loads(b["json"]), safe_name(b.get("name", "kle")), b.get("mcu", "supermini_nrf52840"),
                                      unit, False, 18)
            except Exception as e:  # noqa: BLE001
                return self.send(200, dict(error=f"KLE 변환 실패: {type(e).__name__}: {e}"))
            return self.api_parse(text)
        if path == "/api/save":
            name = safe_name(b["cfg"].get("name", "board"))
            f = WORK / name / f"{name}.toml"
            f.parent.mkdir(parents=True, exist_ok=True)
            f.write_text(to_toml(b["cfg"]), encoding="utf-8")
            return self.send(200, dict(path=f.relative_to(ROOT).as_posix()))
        if path == "/api/generate":
            if not isinstance(b["cfg"], dict):
                return self.send(400, dict(error="cfg 가 표(객체)가 아님"))
            jid = new_job()
            threading.Thread(target=run_job, args=(jid, b["cfg"], b.get("opts", {})), daemon=True).start()
            return self.send(200, dict(job=jid))
        if path == "/api/edit":          # 배선 편집 하나 (잇기·그리기·지우기·되돌리기) → 결과 + 새 상태
            pcb = edit_pcb(b["name"])
            if not pcb:
                return self.send(400, dict(error="생성된 보드가 없음"))
            op = b["op"]
            if op not in route_edit.OPS:
                return self.send(400, dict(error=f"모르는 편집: {op}"))
            lock = _name_locks.setdefault(safe_name(b["name"]), threading.Lock())
            if not lock.acquire(blocking=False):
                return self.send(409, dict(error="이 보드는 생성·배선 작업 중이에요 — 끝난 뒤에 다시"))
            try:
                with _lock:
                    res = route_edit.apply(pcb, op, b)
                    res["state"] = edit_state(pcb, res.get("timing"))
            except route_edit.EditError as e:
                return self.send(200, dict(ok=False, error=str(e)))
            finally:
                lock.release()
            return self.send(200, res)
        if path == "/api/firmware":      # 펌웨어 빌드 (WSL): check=True 면 빌드 환경·지난 결과만
            gen = (WORK / safe_name(str(b.get("name", ""))) / "gen").resolve()
            if WORK.resolve() not in gen.parents or not gen.is_dir():
                return self.send(400, dict(error="생성된 보드가 없음 — 4단계에서 먼저 생성"))
            kind = fw_build.kind_of(gen)
            if not kind:
                return self.send(400, dict(error="펌웨어 설정(zmk-config/ 또는 qmk/)이 없음"))
            if b.get("check"):
                return self.send(200, dict(kind=kind, ready=fw_env(kind), files=fw_files(gen)))
            if not fw_env(kind):
                return self.send(200, dict(kind=kind, ready=False, error=f"WSL 에 {kind.upper()} 빌드 환경이 없음 — "
                                           f"WSL 에서 fw/{kind}_setup.sh 를 한 번 실행 (약 3 GB)"))
            jid = new_job()
            threading.Thread(target=run_fw_job, args=(jid, b["name"], gen), daemon=True).start()
            return self.send(200, dict(job=jid, kind=kind))
        if path == "/api/edit/job":      # 나머지 자동 배선 / DRC·거버 다시 (작업 번호로 진행 가져감)
            pcb = edit_pcb(b["name"])
            if not pcb:
                return self.send(400, dict(error="생성된 보드가 없음"))
            if b["kind"] not in ("route", "check"):
                return self.send(400, dict(error="kind 는 route | check"))
            jid = new_job()
            threading.Thread(target=run_edit_job, args=(jid, b["name"], b["kind"], pcb), daemon=True).start()
            return self.send(200, dict(job=jid))
        self.send(404, dict(error="없음"))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--port", type=int, default=8765)
    ap.add_argument("--no-browser", action="store_true")
    a = ap.parse_args()
    srv = ThreadingHTTPServer(("127.0.0.1", a.port), H)
    url = f"http://127.0.0.1:{a.port}"
    print(f"splitgen UI: {url}  (Ctrl+C 로 끝)", flush=True)
    if not a.no_browser:
        webbrowser.open(url)
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
