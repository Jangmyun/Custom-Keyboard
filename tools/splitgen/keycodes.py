"""키 글자(KLE 레전드·설정의 label) → ZMK / QMK 키코드.

resolve("Q") → ("&kp Q", "KC_Q"). 모르는 글자는 None (호출하는 쪽에서 &none / KC_NO 로 두고 목록을 알린다).
- 글자·숫자·F1–F24, 기호 (Shift 기호만 있으면 그 기호: "!" → &kp EXCL / KC_EXLM),
  수식키 (Shift·Ctrl·Alt·Opt·Cmd/Win/GUI/Super — 오른쪽 키면 R 쪽), Enter·Esc·Tab·Backspace·Del·Space,
  화살표·Home/End/PgUp/PgDn·Ins·Caps·PrtSc, 미디어(음량·재생), 한/영 → LANG1, 한자 → LANG2.
- 층 키: Fn·Lower·Raise·Layer → &mo 1 / MO(1) ("Fn2", "MO(2)" 처럼 번호가 있으면 그 층).
- 이미 키코드인 글자는 그대로: "KC_MUTE", "MO(1)", "&kp C_MUTE", "&bt BT_CLR" (다른 쪽 펌웨어는 표에서 찾아 바꿈).
- &trans / ▽ / KC_TRNS, &none / KC_NO / XXXXXXX.
layers() 가 키 자리 목록을 받아 층별 키코드를 만든다 (label2 가 있으면 1층).
"""
import re

# (ZMK, QMK, 별칭...) — 별칭은 소문자·공백 없앤 꼴로 비교. ZMK·QMK 이름(KC_ 뺀 것)도 자동으로 별칭.
TABLE = [
    ("RET", "KC_ENT", "enter", "return", "ret", "ent", "↵", "⏎", "⌤", "↩", "arrows-return"),
    ("ESC", "KC_ESC", "esc", "escape", "⎋"),
    ("TAB", "KC_TAB", "tab", "⇥", "↹"),
    ("BSPC", "KC_BSPC", "backspace", "bksp", "bkspc", "bspc", "back", "backsp", "⌫", "⟵", "backspace-deleteleft"),
    ("DEL", "KC_DEL", "del", "delete", "⌦", "forwarddelete"),
    ("SPACE", "KC_SPC", "space", "spc", "spacebar", "␣", "space"),
    ("UP", "KC_UP", "up", "↑", "▲", "arrows-up", "uparrow"),
    ("DOWN", "KC_DOWN", "down", "↓", "▼", "arrows-down", "downarrow"),
    ("LEFT", "KC_LEFT", "left", "←", "◀", "arrows-left", "leftarrow"),
    ("RIGHT", "KC_RGHT", "right", "→", "▶", "arrows-right", "rightarrow"),
    ("HOME", "KC_HOME", "home", "⇱", "↖"),
    ("END", "KC_END", "end", "⇲", "↘"),
    ("PG_UP", "KC_PGUP", "pgup", "pageup", "pgu", "pgeup", "⇞"),
    ("PG_DN", "KC_PGDN", "pgdn", "pagedown", "pgdown", "pgd", "pagedn", "⇟"),
    ("INS", "KC_INS", "ins", "insert"),
    ("CAPS", "KC_CAPS", "caps", "capslock", "capslk", "⇪"),
    ("PSCRN", "KC_PSCR", "prtsc", "prtscr", "printscreen", "prtscn", "print", "psc", "prt", "prtsc/sysrq", "printscr"),
    ("SLCK", "KC_SCRL", "scrlk", "scrolllock", "scrlck", "scroll"),
    ("PAUSE_BREAK", "KC_PAUS", "pause", "break", "pause/break", "pausebreak"),
    ("K_APP", "KC_APP", "menu", "app", "apps", "▤", "≣"),
    ("KP_NUM", "KC_NUM", "numlock", "numlk", "num"),
    ("C_MUTE", "KC_MUTE", "mute", "🔇"),
    ("C_VOL_UP", "KC_VOLU", "vol+", "volup", "volumeup", "🔊"),
    ("C_VOL_DN", "KC_VOLD", "vol-", "voldn", "voldown", "volumedown", "🔉"),
    ("C_PP", "KC_MPLY", "play", "play/pause", "playpause", "⏯"),
    ("C_NEXT", "KC_MNXT", "next", "⏭"),
    ("C_PREV", "KC_MPRV", "prev", "previous", "⏮"),
    ("LANG1", "KC_LNG1", "한/영", "한영", "hangul", "han/eng", "lang1"),
    ("LANG2", "KC_LNG2", "한자", "hanja", "lang2"),
    ("MINUS", "KC_MINS", "-", "minus"),
    ("EQUAL", "KC_EQL", "=", "equal"),
    ("LBKT", "KC_LBRC", "["),
    ("RBKT", "KC_RBRC", "]"),
    ("BSLH", "KC_BSLS", "\\", "backslash"),
    ("SEMI", "KC_SCLN", ";", "semicolon"),
    ("SQT", "KC_QUOT", "'", "quote"),
    ("GRAVE", "KC_GRV", "`", "grave"),
    ("COMMA", "KC_COMM", ",", "comma"),
    ("DOT", "KC_DOT", ".", "dot", "period"),
    ("FSLH", "KC_SLSH", "/", "slash"),
    ("EXCL", "KC_EXLM", "!"),
    ("AT", "KC_AT", "@"),
    ("HASH", "KC_HASH", "#"),
    ("DOLLAR", "KC_DLR", "$"),
    ("PERCENT", "KC_PERC", "%"),
    ("CARET", "KC_CIRC", "^"),
    ("AMPS", "KC_AMPR", "&"),
    ("STAR", "KC_ASTR", "*"),
    ("LPAR", "KC_LPRN", "("),
    ("RPAR", "KC_RPRN", ")"),
    ("UNDER", "KC_UNDS", "_"),
    ("PLUS", "KC_PLUS", "+"),
    ("LBRC", "KC_LCBR", "{"),
    ("RBRC", "KC_RCBR", "}"),
    ("PIPE", "KC_PIPE", "|"),
    ("COLON", "KC_COLN", ":"),
    ("DQT", "KC_DQUO", '"'),
    ("TILDE", "KC_TILD", "~"),
    ("LT", "KC_LT", "<"),
    ("GT", "KC_GT", ">"),
    ("QMARK", "KC_QUES", "?"),
    ("BOOT", "QK_BOOT", "reset", "boot", "bootloader", "qk_boot"),
]
TABLE += [(c, f"KC_{c}", c.lower()) for c in "ABCDEFGHIJKLMNOPQRSTUVWXYZ"]
TABLE += [(f"N{d}", f"KC_{d}", d) for d in "1234567890"]
TABLE += [(f"F{i}", f"KC_F{i}", f"f{i}") for i in range(1, 25)]
# 수식키: 별칭은 공통, 왼·오른쪽은 resolve 에서 고름
MODS = {"SHIFT": ("shift", "⇧", "shft", "lshift", "rshift", "leftshift", "rightshift", "lshft", "rshft", "lsft", "rsft"),
        "CTRL": ("ctrl", "control", "ctl", "⌃","lctrl", "rctrl", "leftctrl", "rightctrl", "lctl", "rctl", "strg"),
        "ALT": ("alt", "opt", "option", "⌥", "lalt", "ralt", "leftalt", "rightalt", "altgr", "lopt", "ropt"),
        "GUI": ("gui", "cmd", "command", "win", "windows", "super", "meta", "⌘", "◆", "❖", "os", "lgui", "rgui",
                "lcmd", "rcmd", "lwin", "rwin", "leftgui", "rightgui", "leftwin", "rightwin")}
QMK_MOD = {"SHIFT": "SFT", "CTRL": "CTL", "ALT": "ALT", "GUI": "GUI"}
LAYER_WORDS = ("fn", "func", "function", "lower", "raise", "layer", "adjust", "nav", "sym", "fkey")


def norm(s):
    return re.sub(r"\s+", "", s.strip().lower())


ALIAS = {}
BY_ZMK = {}
BY_QMK = {}
for z, q, *al in TABLE:
    BY_ZMK[z] = q
    BY_QMK[q] = z
    for a in (*al, z.lower(), q[3:].lower() if q.startswith("KC_") else q.lower()):
        ALIAS.setdefault(norm(a), (z, q))
for side in "LR":
    for mod, q in QMK_MOD.items():
        zmk = f"{side}{mod}"
        BY_ZMK[zmk] = f"KC_{side}{q}"
        BY_QMK[f"KC_{side}{q}"] = zmk
BY_ZMK.update(LSHFT="KC_LSFT", RSHFT="KC_RSFT", LCTL="KC_LCTL", RCTL="KC_RCTL", ENTER="KC_ENT", RETURN="KC_ENT",
              SPC="KC_SPC", BACKSPACE="KC_BSPC", ESCAPE="KC_ESC", DELETE="KC_DEL", RA="KC_RALT", LA="KC_LALT")
BY_QMK.update(KC_ENTER="RET", KC_SPACE="SPACE", KC_BACKSPACE="BSPC", KC_ESCAPE="ESC", KC_DELETE="DEL", KC_RIGHT="RIGHT",
              KC_LSHIFT="LSHIFT", KC_RSHIFT="RSHIFT", KC_LCTRL="LCTRL", KC_RCTRL="RCTRL", KC_LCMD="LGUI", KC_RCMD="RGUI",
              KC_LWIN="LGUI", KC_RWIN="RGUI", KC_LOPT="LALT", KC_ROPT="RALT", KC_KB_MUTE="C_MUTE", KC_AUDIO_MUTE="C_MUTE",
              KC_AUDIO_VOL_UP="C_VOL_UP", KC_AUDIO_VOL_DOWN="C_VOL_DN", KC_LANGUAGE_1="LANG1", KC_LANGUAGE_2="LANG2",
              KC_LANG1="LANG1", KC_LANG2="LANG2", KC_HAEN="LANG1", KC_HANJ="LANG2", QK_BOOTLOADER="BOOT", RESET="BOOT")
MOD_ALIAS = {norm(a): mod for mod, al in MODS.items() for a in al}
TRANS = {"&trans", "▽", "kc_trns", "_______", "trns", "trans", "transparent"}
NONE = {"&none", "kc_no", "xxxxxxx", "none", "no"}


def zmk_of(z):
    return "&bootloader" if z == "BOOT" else f"&kp {z}"


def layer_of(s):
    """층 키면 층 번호 (Fn → 1, Fn2 → 2, Lower/Raise → 1), 아니면 None."""
    t = norm(s)
    m = re.fullmatch(r"(?:mo|tg|to|lt)\((\d+)\)|l(\d+)|layer(\d+)", t)
    if m:
        return int(next(g for g in m.groups() if g))
    m = re.fullmatch(r"([a-z]+)(\d*)", t)
    if m and m.group(1) in LAYER_WORDS:
        return int(m.group(2)) if m.group(2) else 1
    return None


def resolve(label, right=False):
    """글자 하나 → (ZMK, QMK). 한쪽 펌웨어만 알면 다른 쪽은 None. 모르면 None.
    right = 오른손(또는 유니바디 오른쪽) 키 — 그냥 "Shift" 면 RSHIFT."""
    s = (label or "").strip()
    if not s:
        return None
    t = norm(s)
    if t in TRANS:
        return "&trans", "KC_TRNS"
    if t in NONE:
        return "&none", "KC_NO"
    if s.startswith("&"):                            # ZMK 그대로
        z = re.sub(r"\s+", " ", s)
        m = re.fullmatch(r"&kp ([A-Z0-9_]+)", z)
        if m:
            return z, BY_ZMK.get(m.group(1))
        m = re.fullmatch(r"&(mo|tog|to) (\d+)", z)
        if m:
            return z, {"mo": "MO", "tog": "TG", "to": "TO"}[m.group(1)] + f"({m.group(2)})"
        if z in ("&bootloader", "&sys_reset"):
            return z, {"&bootloader": "QK_BOOT", "&sys_reset": "QK_RBT"}[z]
        return z, None
    m = re.fullmatch(r"(MO|TG|TO|OSL|TT)\((\d+)\)", s.replace(" ", "").upper())
    if m:
        z = {"MO": "&mo", "TG": "&tog", "TO": "&to", "OSL": "&sl", "TT": "&mo"}[m.group(1)]
        return f"{z} {m.group(2)}", f"{m.group(1)}({m.group(2)})"
    if re.fullmatch(r"(KC|QK|RGB|BL|UG|RM|MS)_[A-Z0-9_]+", s):     # QMK 그대로
        z = BY_QMK.get(s)
        return (zmk_of(z) if z else None), s
    n = layer_of(s)
    if n is not None:
        return f"&mo {n}", f"MO({n})"
    if t in MOD_ALIAS:
        mod = MOD_ALIAS[t]
        if t.startswith("l"):
            side = "L"
        elif t.startswith(("r", "right")) or t == "altgr":
            side = "R"
        else:
            side = "R" if right else "L"
        return f"&kp {side}{mod}", f"KC_{side}{QMK_MOD[mod]}"
    if s in ALIAS:                                   # 기호 한 글자 (norm 이 지우지 않게 원문 먼저)
        z, q = ALIAS[s]
        return zmk_of(z), q
    if t in ALIAS:
        z, q = ALIAS[t]
        return zmk_of(z), q
    if s.upper() in BY_ZMK:                          # 앞에 &kp 없이 쓴 ZMK 이름 (C_MUTE, LSHIFT …)
        return f"&kp {s.upper()}", BY_ZMK[s.upper()]
    parts = s.split()                                # "! 1" 처럼 두 글자: 아래(뒤) 것이 Shift 없는 글자
    if len(parts) == 2 and all(len(p) == 1 for p in parts):
        return resolve(parts[1], right)
    return None


def slot(key, right, mirrored=False):
    """모델 키 → layers() 자리. mirrored = 스플릿 오른손 (왼손 키 key 의 거울 자리, 글자는 label_r / label2_r)."""
    if mirrored:
        return key.get("label_r", ""), key.get("label2_r", ""), True
    return key.get("label", ""), key.get("label2", ""), right


def layers(slots, fw):
    """slots = 바인딩 자리마다 (label, label2, right) 또는 None (글자 없는 자리, 예: 엔코더 누름).
    fw = "zmk" | "qmk". 반환 (층 목록 [[키코드]], 못 바꾼 글자 목록) — 글자가 하나도 없으면 None (시험용 채우기)."""
    if not any(s and (s[0] or s[1]) for s in slots):
        return None
    i = 0 if fw == "zmk" else 1
    none, trans = ("&none", "&trans") if fw == "zmk" else ("KC_NO", "KC_TRNS")
    bad = []

    def code(lab, right, empty):
        if not lab:
            return empty
        r = resolve(lab, right)
        if r is None or r[i] is None:
            if lab not in bad:
                bad.append(lab)
            return none
        return r[i]

    base = [code(s[0], s[2], none) if s else none for s in slots]
    upper = [code(s[1], s[2], trans) if s else trans for s in slots]
    top = 1 if any(s and s[1] for s in slots) else 0
    for c in base + upper:                           # 층 키가 가리키는 층까지는 만든다
        m = re.search(r"(?:&mo |&tog |&to |&sl |\()(\d+)\)?$", c)
        if m:
            top = max(top, int(m.group(1)))
    out = [base] + [upper if n == 1 else [trans] * len(slots) for n in range(1, top + 1)]
    return out, bad


def unmapped_note(fw, bad):
    if bad:
        print(f"{fw}: 키코드로 못 바꾼 글자 {len(bad)}개 → {'&none' if fw == 'ZMK' else 'KC_NO'}: "
              + ", ".join(repr(b) for b in bad))
