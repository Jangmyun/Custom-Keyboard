"""MCU 프리셋. 각 프리셋은 패드 목록 [(번호, x, y, 기능)] — 모듈 부품면에서 본 좌표(mm), USB 쪽이 -y.

리버서블: PCB를 뒤집어 모듈을 B 면에 꽂으면, 위치 (x, y) 구멍에는 원래 (-x, y) 에 있던 핀이 온다.
그래서 풋프린트 패드 = 프리셋 패드 ∪ 거울 위치 패드 이고, 패드마다 F 면 기능·B 면 기능을 가진다
(2열 헤더는 거울 위치가 반대 열과 겹치므로 패드가 늘지 않는다). 기능 None = 그 면에서는 핀 없음.
"""
import re


def header(n, left, right, pitch=2.54, spacing=15.24):
    """2열 헤더. 왼열 위→아래 1..n, 오른열 아래→위 n+1..2n (Pro Micro 번호 방식)."""
    pads = []
    for i in range(n):
        y = round(-(n - 1) / 2 * pitch + pitch * i, 3)
        pads.append((str(i + 1), -spacing / 2, y, left[i]))
        pads.append((str(2 * n - i), spacing / 2, y, right[i]))
    return pads


PRO_MICRO_L = ["D3", "D2", "GND", "GND", "D1", "D0", "D4", "C6", "D7", "E6", "B4", "B5"]
PRO_MICRO_R = ["RAW", "GND", "RST", "VCC", "F4", "F5", "F6", "F7", "B1", "B3", "B2", "B6"]

PRESETS = {
    # nice!nano v2 / SuperMini nRF52840 (무선, 배터리 B+)
    "supermini_nrf52840": dict(
        footprint="SuperMini_nRF52840_Reversible", symbol="SuperMini_nRF52840", value="SuperMini_nRF52840",
        description="nice!nano v2 compatible nRF52840", wireless=True,
        pads=header(12, ["P0.06", "P0.08", "GND", "GND", "P0.17", "P0.20", "P0.22", "P0.24", "P1.00", "P0.11", "P1.04", "P1.06"],
                    ["B+", "GND", "RST", "3V3", "P0.31", "P0.29", "P0.02", "P1.15", "P1.13", "P1.11", "P0.10", "P0.09"]),
        gpio=r"P\d\.\d\d$", silk=(-9, -16.2, 9, 16.5), bat="B+", gnd="GND", rst="RST", vcc="3V3"),
    # Pro Micro ATmega32U4 (유선). TRRS 전원은 VCC(5 V)
    "pro_micro": dict(
        footprint="ProMicro", symbol="ProMicro_ATmega32U4", value="ProMicro",
        description="Pro Micro ATmega32U4 (also Elite-C left/right rows)", wireless=False,
        pads=header(12, PRO_MICRO_L, PRO_MICRO_R),
        gpio=r"[BCDEF]\d$", silk=(-9, -16.2, 9, 16.5), bat=None, gnd="GND", rst="RST", vcc="VCC",
        i2c={"sda": "D1", "scl": "D0"}),                 # ATmega32U4 하드웨어 I2C
    # Pro Micro 배열 RP2040 (SparkFun Pro Micro RP2040, Elite-Pi, 0xCB Helios 등). TRRS 전원은 RAW(USB 5 V)
    "rp2040_pro_micro": dict(
        footprint="ProMicro_RP2040", symbol="ProMicro_RP2040", value="ProMicro_RP2040",
        description="Pro Micro footprint RP2040 (SparkFun / Elite-Pi pinout)", wireless=False,
        pads=header(12, ["GP0", "GP1", "GND", "GND", "GP2", "GP3", "GP4", "GP5", "GP6", "GP7", "GP8", "GP9"],
                    ["RAW", "GND", "RST", "3V3", "GP29", "GP28", "GP27", "GP26", "GP22", "GP20", "GP23", "GP21"]),
        gpio=r"GP\d+$", silk=(-9, -16.2, 9, 16.5), bat=None, gnd="GND", rst="RST", vcc="RAW"),
    # Seeed XIAO nRF52840 (BLE). 뒷면 배터리·리셋 패드는 모듈 아래 스루홀로 받는다 (TOTEM 과 같은 위치)
    "xiao_ble": dict(
        footprint="XIAO_nRF52840", symbol="XIAO_nRF52840", value="XIAO_nRF52840",
        description="Seeed XIAO nRF52840 (BLE); back pads BAT+/BAT-/RST via holes", wireless=True,
        pads=header(7, ["P0.02", "P0.03", "P0.28", "P0.29", "P0.04", "P0.05", "P1.11"],
                    ["5V", "GND", "3V3", "P1.15", "P1.14", "P1.13", "P1.12"])
        + [("15", -4.45, -0.32, "BAT+"), ("16", -4.45, -2.22, "GND"), ("17", -1.27, -6.03, "RST"), ("18", 1.27, -6.03, "GND")],
        inner_pad=(1.4, 0.8), gpio=r"P\d\.\d\d$", silk=(-9, -10.5, 9, 10.5), bat="BAT+", gnd="GND", rst="RST", vcc="3V3"),
    # Seeed XIAO RP2040 (유선)
    "xiao_rp2040": dict(
        footprint="XIAO_RP2040", symbol="XIAO_RP2040", value="XIAO_RP2040",
        description="Seeed XIAO RP2040", wireless=False,
        pads=header(7, ["GP26", "GP27", "GP28", "GP29", "GP6", "GP7", "GP0"], ["5V", "GND", "3V3", "GP3", "GP4", "GP2", "GP1"]),
        gpio=r"GP\d+$", silk=(-9, -10.5, 9, 10.5), bat=None, gnd="GND", rst=None, vcc="5V"),
    # Raspberry Pi Pico (유선). 리셋 = RUN 을 GND로
    "pico": dict(
        footprint="RPi_Pico", symbol="RPi_Pico", value="RPi_Pico",
        description="Raspberry Pi Pico (RP2040)", wireless=False,
        pads=header(20, ["GP0", "GP1", "GND", "GP2", "GP3", "GP4", "GP5", "GND", "GP6", "GP7", "GP8", "GP9", "GND",
                         "GP10", "GP11", "GP12", "GP13", "GND", "GP14", "GP15"],
                    ["VBUS", "VSYS", "GND", "3V3_EN", "3V3", "ADC_VREF", "GP28", "GND", "GP27", "GP26", "RUN", "GP22", "GND",
                     "GP21", "GP20", "GP19", "GP18", "GND", "GP17", "GP16"], spacing=17.78),
        gpio=r"GP\d+$", silk=(-10.5, -25.5, 10.5, 25.5), bat=None, gnd="GND", rst="RUN", vcc="VSYS"),
    # Waveshare RP2040-Zero (유선). 양옆 9핀 + 아래 5핀, 번호 = GPIO 번호 (Cheapino 와 같음)
    "rp2040_zero": dict(
        footprint="RP2040_Zero", symbol="RP2040_Zero", value="RP2040_Zero",
        description="Waveshare RP2040-Zero", wireless=False,
        pads=[(str(i), 7.62, -10.16 + 2.54 * i, f"GP{i}") for i in range(9)]
        + [(str(9 + i), 5.08 - 2.54 * i, 10.16, f"GP{9 + i}") for i in range(5)]
        + [(n, -7.62, 10.16 - 2.54 * i, f) for i, (n, f) in enumerate(
            [("14", "GP14"), ("15", "GP15"), ("26", "GP26"), ("27", "GP27"), ("28", "GP28"), ("29", "GP29"),
             ("30", "3V3"), ("31", "GND"), ("32", "5V")])],
        gpio=r"GP\d+$", silk=(-9, -11.75, 9, 11.75), bat=None, gnd="GND", rst=None, vcc="5V"),
    # WeAct BlackPill STM32F401/F411 (유선). USB D-/D+ (PA11/PA12) 는 쓰지 않음
    "blackpill": dict(
        footprint="WeAct_BlackPill", symbol="WeAct_BlackPill", value="BlackPill_STM32F4",
        description="WeAct BlackPill STM32F401/F411", wireless=False,
        pads=header(20, ["PB12", "PB13", "PB14", "PB15", "PA8", "PA9", "PA10", "PA11", "PA12", "PA15", "PB3", "PB4",
                         "PB5", "PB6", "PB7", "PB8", "PB9", "5V", "GND", "3V3"],
                    ["5V", "GND", "3V3", "PB10", "PB2", "PB1", "PB0", "PA7", "PA6", "PA5", "PA4", "PA3", "PA2", "PA1",
                     "PA0", "NRST", "PC15", "PC14", "PC13", "VBat"]),
        gpio=r"P[ABC]\d+$", reserved=("PA11", "PA12"), silk=(-10.5, -27, 10.5, 27), bat=None, gnd="GND", rst="NRST", vcc="5V"),
}
PRESETS["nice_nano_v2"] = PRESETS["supermini_nrf52840"]


def is_gpio(p, f):
    return f is not None and re.match(p["gpio"], f) is not None and f not in p.get("reserved", ())


def footprint_pads(p, reversible):
    """[(번호, x, y, F 기능, B 기능)]. 리버서블이면 거울 위치에 패드가 없을 때 '번호M' 패드를 더한다."""
    at = {(round(x, 2), round(y, 2)): (num, f) for num, x, y, f in p["pads"]}
    out = []
    for num, x, y, f in p["pads"]:
        mf = at.get((round(-x, 2), round(y, 2)), (None, None))[1]
        out.append((num, x, y, f, mf if reversible else None))
    if reversible:
        for num, x, y, f in p["pads"]:
            if (round(-x, 2), round(y, 2)) not in at:
                out.append((f"{num}M", -x, y, None, f))
    return out
