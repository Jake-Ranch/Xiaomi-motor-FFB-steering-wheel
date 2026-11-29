# Firmware guide (ESP32 / MicroPython)

Everything here runs on the ESP32-WROOM. If you are looking for the PC application, see
[`host-software.md`](host-software.md).

- [What runs on the board](#what-runs-on-the-board)
- [Flash MicroPython](#flash-micropython)
- [Upload the files](#upload-the-files)
- [Boot sequence](#boot-sequence)
- [pinconfig.py reference](#pinconfigpy-reference)
- [Persisted settings and precedence](#persisted-settings-and-precedence)
- [Diagnostics](#diagnostics)
- [Day-to-day workflow](#day-to-day-workflow)
- [Memory discipline](#memory-discipline)

## What runs on the board

| File | Role | Upload? |
|---|---|---|
| `pinconfig.py` | All pins, feel defaults, button names, pedal pins, LED mode. **The file you edit.** | ✅ |
| `main.py` | Boot sequence, zero capture, torque loop, PC command dispatch | ✅ |
| `xiaomi_motor.py` | CAN driver: command codes, parameter table, error decoding | ✅ |
| `wheel_buttons.py` | Debounce and name resolution for 16 buttons | ✅ |
| `pcf8575.py` | I²C expander driver, address scan | ✅ |
| `uart_link.py` | Frame build/parse, `FRAME_API` | ✅ |
| `cfg_store.py` | `wheel_cfg.txt` load/merge/clear | ✅ |
| `foot_pedal.py` | Raw ADC reads for two pedals | ✅ |
| `status_led.py` | Status LED (plain GPIO or WS2812) | ✅ |
| `memcheck.py` | Heap report — run it, do not import it | ✅ (diagnostic) |
| `uart_selftest.py` | UART2 loopback/transmit self-test | ✅ (diagnostic) |
| `pedal_test.py` | Prints raw ADC values only | optional |
| `tools.py` | Broader MIT-mode CAN controller reference | optional |

Only the first nine are needed for normal operation; the diagnostics are cheap (a few KB on the
board's filesystem, not in RAM) and worth carrying.

## Flash MicroPython

The firmware requires an ESP32 MicroPython build **with CAN support**. Both generations work:

| Build | Import name | Note |
|---|---|---|
| Official MicroPython ≥ 1.20 | `machine.CAN` | Recommended |
| 2022-era ESP32 builds with `esp32.CAN` | `esp32.CAN` | The original reference build (v1.19.1-529) |

`main.py` and `xiaomi_motor.py` try `machine` first and fall back to `esp32`, so no edit is needed.

```bash
python -m pip install esptool
esptool.py --chip esp32 --port COM5 erase_flash
esptool.py --chip esp32 --port COM5 --baud 460800 write_flash -z \
    0x1000  bootloader.bin \
    0x8000  partition-table.bin \
    0x10000 micropython.bin
```

Those offsets are the standard ESP32 layout for a three-file image. Recent MicroPython releases also
publish a single combined `.bin`; if you use one, follow **that release's** command line instead —
do not reuse the offsets above with a combined image.

Verify: `mpremote connect COM5 repl` then `import machine; print(machine.freq())`. On a board with
CAN support, `import machine; machine.CAN` (or `import esp32; esp32.CAN`) must not raise.

## Upload the files

```bash
python -m pip install mpremote
cd firmware
mpremote connect COM5 fs cp pinconfig.py :pinconfig.py
# repeat for every other runtime file
```

Or drag the files onto the board in Thonny. After uploading, **soft reset** (`Ctrl-D`, or
`mpremote connect COM5 reset`) so the new code is compiled.

Keep the board's file system tidy: a stale `pedal_init.py` / `pedal_cal.py` from an older layout is a
classic source of `MemoryError`, because anything importable may get imported.

## Boot sequence

```
1. memory line: "[内存] 所有 import 之后可用堆: ..."        (heap after imports)
2. CAN self-test        →  motor answers on 0x0C?
3. PCF8575 scan         →  0x20–0x27, prints the address
4. pedal init           →  ADC channels configured
5. load wheel_cfg.txt   →  persisted overrides applied
6. motor bring-up       →  enable → current mode → current limit → clear errors
7. zero capture         →  LED on, 20 samples (keep the rim centred and still!)
8. UART2 start          →  PC link live, 50 Hz telemetry
9. main loop            →  LED on (ready)
```

LED semantics on a WROOM (single-colour LED, so colour names all mean "on"):

| Moment | LED |
|---|---|
| Boot/self-test | on during zero capture |
| Running normally | on |
| Exiting (Ctrl-C/exception) | off |

If the LED never lights at all, set `LED_ACTIVE_LOW = 1` — that is the single most common report.

**Power order matters:** 5 V to the ESP32 first, then 24 V to the motor. Reversing it produces the
"angle reads fine, no torque" symptom, because the motor was configured while unpowered.

## pinconfig.py reference

### Motor / CAN

| Key | Default | Meaning |
|---|---:|---|
| `CAN_ID` | 0 | TWAI controller index |
| `CAN_TX` / `CAN_RX` | 15 / 13 | Transceiver pins |
| `CAN_BAUD` | 1000000 | 1 Mbit/s |
| `MOTOR_ID` | 1 | Motor node ID (0–15). Must match the motor's own setting |
| `MOTOR_CURRENT_LIMIT` | 10.0 | Written to motor parameter 20 at boot; keep ≥ `MAX_CURRENT` |

### Buttons (I²C)

| Key | Default | Meaning |
|---|---|---|
| `I2C_SCL` / `I2C_SDA` | 23 / 22 | Swap if all buttons read `1` |
| `PCF_ADDR` | `None` | `None` = auto-scan 0x20–0x27; set a number when using several expanders |
| `PCF_FREQ` | 400000 | Drop to 100000 for long/dupont wiring |
| `pcf_dict` | 16 names | Bit → button name sent to the PC |
| `pc_button_rename` | `{}` | Optional name overrides |

### Feel (the part you tune)

| Key | Default | Meaning |
|---|---:|---|
| `TARGET_ANGLE_DEG` | 0.0 | 0 = self-centre |
| `DIR_SIGN` | 1 | Flip if the wheel pushes the wrong way |
| `K_SPRING` | 0.010 | A/degree |
| `K_DAMPER` | 0.0010 | A/(degree/second) |
| `K_INT` | 0.0 | Integral term, off by default |
| `INT_LIMIT` | 200.0 | Anti-windup clamp |
| `DEAD_ZONE_DEG` | 1.0 | No spring force inside this band |
| `MAX_CURRENT` | 3.0 | Torque ceiling — your safety knob |
| `EMA_ALPHA` | 0.5 | Current low-pass (1.0 = off) |
| `FRICTION_COMP` | 0.0 | Breakaway compensation |

### Safety

| Key | Default | Meaning |
|---|---:|---|
| `MAX_WHEEL_SPEED_DPS` | 600 | Above this, extra counter-damping |
| `SPEED_DAMP_GAIN` | 0.010 | Strength of that damping |
| `SOFT_START_MS` | 1500 | Torque ramp after boot |

### Zero / comms / printing

| Key | Default | Meaning |
|---|---:|---|
| `ZERO_RAD_MANUAL` | `None` | Paste a measured zero to skip capture every boot |
| `ZERO_SAMPLE_N` | 20 | Samples during capture |
| `READ_TIMEOUT_MS` | 20 | Per-CAN-read timeout |
| `PRINT_INTERVAL_MS` | 100 | REPL print interval |
| `PC_ENABLE` | 1 | 0 = local-only, no UART2 |
| `UART_ID` / `UART_TX` / `UART_RX` | 2 / 17 / 16 | PC link |
| `UART_BAUD` | 115200 | Must match `btn_map.txt` |
| `PC_SEND_INTERVAL_MS` | 20 | 50 Hz telemetry |
| `REPL_PRINT` | 1 | Human-readable logs on the USB port |
| `BUTTON_POLL_MS` | 5 | 200 Hz button scan |

### Vibration mapping

| Key | Default | Meaning |
|---|---:|---|
| `VIB_MODE` | `"kick"` | `kick` = impulse; `offset` = proportional |
| `VIB_FORCE` | 1.2 | Kick amplitude, A |
| `VIB_THRESHOLD` | 0.05 | Below this, treat as "not vibrating" |
| `VIB_RAMP_MS` | 0 | Rise time of a kick |
| `VIB_SIGN` | 1 | Flip vibration direction |
| `VIB_GAIN` / `VIB_MAX` | 1.5 / 2.0 | `offset` mode gain and per-side clamp |
| `VIB_TIMEOUT_MS` | 200 | Stop vibrating if the PC goes silent |

### PC-side persistence and pedals

| Key | Default | Meaning |
|---|---:|---|
| `PC_CFG_ACCEPT` | 1 | 0 = ignore `<CFG,…>` entirely |
| `PC_CFG_PERSIST` | 1 | 1 = write `wheel_cfg.txt`; 0 = RAM only |
| `PC_CFG_FILE` | `"wheel_cfg.txt"` | Persistence file name |
| `PC_TARGET_TIMEOUT_MS` | 0 | 0 = never auto-recentre; e.g. 300 = recentre after PC silence |
| `PEDAL_ENABLE` | 1 | 0 = do not read ADC, report raw `0` |
| `PEDAL_OIL_PIN` / `PEDAL_BRAKE_PIN` | 34 / 35 | `None` disables one side |

### LED and optional ADC

| Key | Default | Meaning |
|---|---|---|
| `LED_ENABLE` | 1 | 0 = all LED calls become no-ops |
| `LED_MODE` | `"gpio"` | `gpio` / `ws2812` / `off` |
| `LED_PIN` | 2 | Onboard LED on most WROOM boards |
| `LED_ACTIVE_LOW` | 0 | Set to 1 if it never lights |
| `ADS_ENABLE` | 0 | ADS1015 external ADC — not used by this build |

`ws2812` mode is kept in `status_led.py` for people who wire their own LED strip, but the driver
module (`ws2812.py`) is **not** shipped; selecting that mode without it prints a clear error and
falls back safely.

## Persisted settings and precedence

```
pinconfig.py            (static, needs a re-upload)
      ↓ overridden by
wheel_cfg.txt           (written by <CFG,…>, survives power cycles)
      ↓ overridden at runtime by
<CFG,…>                 (live values from the GUI)
```

Clear the middle layer with `<RESET>` (or the GUI's **🗑 清除ESP32固化** button); the board returns to
`pinconfig.py` values on the next boot.

## Diagnostics

| Tool | Command | Purpose |
|---|---|---|
| `memcheck.py` | `mpremote connect COM5 run memcheck.py` | Free heap, per-import cost, on-device file sizes |
| `uart_selftest.py` | `mpremote connect COM5 run uart_selftest.py` | UART2 loopback / transmit check |
| `pedal_test.py` | `mpremote connect COM5 run pedal_test.py` | Raw ADC values only |

These must be **run**, not imported by `main.py` — they allocate for printing and would eat the
budget.

## Day-to-day workflow

1. Change a pin or a default in `pinconfig.py`.
2. Upload **only that file**.
3. Soft reset (`Ctrl-D`).
4. Watch the boot log to confirm the new value: `[配置] 生效值: MOTOR_ID=... K_SPRING=...`.

For feel tuning you generally should **not** edit `pinconfig.py`: use the GUI sliders, which send
`<CFG,…>` and persist to `wheel_cfg.txt`.

## Memory discipline

Read [`architecture.md#the-memory-budget`](architecture.md#the-memory-budget) before adding features.
Short version:

- ~100 KB free heap at clean boot; the start-up path already accounts for ~56 KB.
- A single module's compile peak can reach 80 KB — that is what `MemoryError` looks like.
- `Ctrl-C` does not free memory; `Ctrl-D` does.
- Prefer moving logic to the PC over adding statements to the board.
