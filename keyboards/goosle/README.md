# Goosle KiCad Draft

Initial KiCad project for the RP2040 unibody split trackball keyboard described in `tmp/goosle_plan.md`.

## Placed Schematic Blocks

- `U1`: Raspberry Pi Pico Type-C RP2040 board, using `ScottoKeebs:MCU_Raspberry_Pi_Pico`
- `K1`-`K63`: 63 key switches
  - `K1`-`K24`: left 4x6 main matrix
  - `K25`-`K29`: left thumb cluster
  - `K30`-`K53`: right 4x6 main matrix
  - `K54`-`K58`: right thumb cluster
  - `K59`-`K63`: center trackball mouse buttons in cross layout
- `D1`-`D63`: one diode per switch, using SOD-123 footprint
- `U2`: PMW3360DM-T2QU bare sensor reference symbol/footprint
- `J1`: 8-pin PMW3360 module header for a complete PMW3360 + LM19-LSI module
- `C1`, `C2`: local 3.3 V decoupling for the PMW3360 module
- `R1`: optional PMW3360 reset pull-up

## Intended QMK Net Names

- Matrix rows: `ROW0`-`ROW5`
- Left columns: `LCOL0`-`LCOL5`
- Right columns: `RCOL0`-`RCOL5`
- PMW3360 SPI: `PMW_SCK`, `PMW_MOSI`, `PMW_MISO`, `PMW_CS`
- Optional PMW3360 pins: `PMW_MOTION`, `PMW_RESET_OPTION`, `PMW_LED_P_OPTION`
- Optional encoder pins reserved on Pico: `ENC_A_OPTION`, `ENC_B_OPTION`

## Notes

The schematic currently focuses on project setup and component placement. Matrix and switch diode wiring should be completed in the next pass before ERC is expected to pass.

For the AliExpress complete PMW3360 + LM19-LSI module, prefer routing the main PCB to `J1` unless the actual module proves to expose the raw PMW3360 package pins. In that module case, `U2` should be treated as a reference/check symbol rather than an assembled part.
