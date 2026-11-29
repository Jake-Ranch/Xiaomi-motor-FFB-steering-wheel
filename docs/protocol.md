# Protocol reference

Two protocols meet in this project: an **ASCII line protocol** between the ESP32 and the PC, and the
motor's **CAN command protocol** between the ESP32 and the joint motor. Both are documented here
from the implementation, so you do not need the vendor PDF to work on this code.

- [1. PC ⇄ ESP32 over UART2](#1-pc--esp32-over-uart2)
  - [Telemetry frame (ESP32 → PC)](#telemetry-frame-esp32--pc)
  - [Command frames (PC → ESP32)](#command-frames-pc--esp32)
  - [Parsing rules and failure behaviour](#parsing-rules-and-failure-behaviour)
  - [Frame versioning: FRAME_API](#frame-versioning-frame_api)
  - [Parameter persistence: wheel_cfg.txt](#parameter-persistence-wheel_cfgtxt)
- [2. ESP32 ⇄ motor over CAN](#2-esp32--motor-over-can)
  - [Framing](#framing)
  - [Command codes used](#command-codes-used)
  - [Parameter indices used](#parameter-indices-used)
  - [Motor error bits](#motor-error-bits)
- [3. Worked example](#3-worked-example)
- [4. Extending the protocol](#4-extending-the-protocol)

---

## 1. PC ⇄ ESP32 over UART2

| Property | Value |
|---|---|
| UART | UART2 (`UART_ID = 2`) |
| Pins | TX = GPIO17, RX = GPIO16 (`pinconfig.UART_TX` / `UART_RX`) |
| Format | 115200 8N1, no flow control |
| Framing | One message per line, `<` … `>`, terminated with `\n` |
| Rate | Telemetry every `PC_SEND_INTERVAL_MS = 20` ms (50 Hz) |
| Ground | **Must be common** between the ESP32 and the USB-TTL adapter |

GPIO17 → adapter **RX**, GPIO16 ← adapter **TX**. Keep the ESP32's native USB port free for the
REPL and boot logs.

### Telemetry frame (ESP32 → PC)

Built by `uart_link.build_frame()` with the format
`"<%.1f,%.2f,%.2f,%.0f,%.3f,%.3f,%d,%d,%.4f,%.2f,%s>\n"` — **11 comma-separated fields**:

| # | Field | Format | Meaning |
|---:|---|---|---|
| 1 | `angle` | `%.1f` | Wheel angle in degrees, already zeroed and sign-corrected |
| 2 | `torque` | `%.2f` | Commanded torque as current, amps |
| 3 | `iact` | `%.2f` | Measured motor current, amps (0 if `PRINT_CURRENT = 0`) |
| 4 | `speed` | `%.0f` | Wheel speed, degrees/second |
| 5 | `oil` | `%.3f` | **Always `0.000`** — reserved; normalisation happens on the PC |
| 6 | `brake` | `%.3f` | **Always `0.000`** — same |
| 7 | `oil_raw` | `%d` | Raw throttle ADC, `0–65535` |
| 8 | `brake_raw` | `%d` | Raw brake ADC, `0–65535` |
| 9 | `k_spring` | `%.4f` | `K_SPRING` **currently in effect** — read-back for verification |
| 10 | `max_current` | `%.2f` | `MAX_CURRENT` **currently in effect** — read-back |
| 11 | `buttons` | list literal | Python-style list of pressed button names, e.g. `['RY','LB']`, or `[]` |

Fields 5 and 6 exist only for compatibility with the predecessor project's frame. Fields 9 and 10
are what make `<CFG,…>` verifiable: the GUI compares the slider value against this echo and shows a
✅/⚠️ indicator.

Example:

```
<12.3,0.12,0.11,45,0.000,0.000,1375,1412,0.0100,3.00,['RY','LB']>
```

A typical frame is ~48 bytes ≈ 21 % of the link budget at 50 Hz. Pushing to 100 Hz at 115200 baud
would consume ~84 % and starve the main loop — if you need it, raise both sides to 460800 **and**
change `PC_SEND_INTERVAL_MS`.

### Command frames (PC → ESP32)

Parsed by `uart_link.parse_line()`. Anything unrecognised returns `None` and is counted in
`rx_bad`.

| Frame | Grammar | Effect |
|---|---|---|
| Rumble | `<V,left,right>` | Floats `0.0–1.0`. `kick` mode uses `max(l,r)`; `offset` mode uses `(l−r)`. Expires after `VIB_TIMEOUT_MS` (200 ms) |
| Tune | `<CFG,KEY=value[,KEY=value…]>` | Applies immediately, then persists the keys in `PC_CFG_TUNABLE` to `wheel_cfg.txt` |
| Target angle | `<T,deg>` | Sets `TARGET_ANGLE_DEG` (0 = self-centre). Unlocks real per-game FFB once something drives it |
| Force curve | `<FCURVE,a1:f1,a2:f2,…>` | Up to 12 ascending points, angle ≥ 0, force ≥ 0. `<FCURVE,>` clears it and restores the linear spring |
| Motor service | `<SERVICE>` | Error reset → enable → force current mode → re-apply current limit → zero current |
| Clear persisted | `<RESET>` | Deletes `wheel_cfg.txt`; next boot returns to `pinconfig.py` values |

Examples:

```
<V,0.85,0.20>
<CFG,K_SPRING=0.02,K_DAMPER=0.0015,MAX_CURRENT=4.0>
<T,-7.5>
<FCURVE,0:0,15.4:1.38,23.2:2.01,32.5:2.72,120:4.06>
<SERVICE>
<RESET>
```

Notes:

- `<V,…>` values are **normalised** by the host. XInput reports `0–65535`; sending that raw (an old
  bug in the predecessor) saturates the current clamp permanently.
- `<CFG,…>` keys not in the whitelist are applied to globals but **not** persisted, and unknown keys
  are ignored rather than treated as errors.
- `<RESET>` takes effect on the next boot; it does not clear values already loaded in RAM.

### Parsing rules and failure behaviour

The receiver is deliberately forgiving in a way that is safe to reason about:

1. **Resynchronise on `<`.** Any bytes before the first `<` are discarded and counted in `rx_bad`.
   This is what makes the ESP32 survive the garbage a USB-TTL adapter emits while the PC reboots.
2. **Split on `\n`.** Partial lines stay in a buffer until complete.
3. **Cap the line at `MAX_LINE = 256` bytes.** An over-long partial line is dropped instead of
   growing the buffer without bound.
4. **Never raise.** Unparseable integers/floats are skipped per field; a `<CFG>` line with one bad
   pair still applies the rest.

### Frame versioning: FRAME_API

```python
# uart_link.py
FRAME_API = 3
```

`main.py` compares its expected version with the imported module's value at boot. On a mismatch it
prints a human-readable message, e.g.

```
[PC] !!! uart_link.py 是旧版（FRAME_API 太旧），PC 通讯已停用
```

instead of crashing later with `TypeError: function takes 9 positional arguments but 11 were given`.
This existed because a half-updated board (new `main.py`, old `uart_link.py`) was a recurring
mistake while the frame grew from 6 to 11 fields.

**Bump `FRAME_API` whenever the telemetry frame changes shape** — field count, order or meaning.
Adding new *commands* does not require a bump.

### Parameter persistence: wheel_cfg.txt

| Property | Value |
|---|---|
| File | `wheel_cfg.txt` in the board's root, name from `PC_CFG_FILE` |
| Format | `KEY=value` one per line, ASCII-only (so any editor can open it) |
| Written | On `<CFG,…>` when `PC_CFG_PERSIST = 1` |
| Merge semantics | Existing keys are updated in place; unrelated keys survive |
| Whitelist | `PC_CFG_TUNABLE` — 17 keys |
| Priority | `pinconfig.py` < `wheel_cfg.txt` (loaded at boot) < runtime `<CFG>` |

The whitelisted keys:

```
K_SPRING  K_DAMPER  K_INT  INT_LIMIT  DEAD_ZONE_DEG  MAX_CURRENT  EMA_ALPHA
FRICTION_COMP  TARGET_ANGLE_DEG  MAX_WHEEL_SPEED_DPS  SPEED_DAMP_GAIN  DIR_SIGN
VIB_GAIN  VIB_MAX  VIB_FORCE  VIB_THRESHOLD  VIB_SIGN
```

Two things that are deliberately **not** persisted: the force curve (`<FCURVE>` — the GUI re-sends
it on connect) and anything hardware-related (pins, CAN ID) — changing those requires a re-upload of
`pinconfig.py` anyway.

---

## 2. ESP32 ⇄ motor over CAN

### Framing

| Property | Value |
|---|---|
| Controller | ESP32 built-in TWAI (`machine.CAN` / `esp32.CAN`) |
| Transceiver | external 3.3 V CAN transceiver |
| Bitrate | 1 Mbit/s (`pinconfig.CAN_BAUD`) |
| Mode | `CAN.NORMAL` |
| Frame type | standard 11-bit identifiers |
| Termination | 120 Ω at **both** physical ends |
| Node ID | 0–15, `pinconfig.MOTOR_ID` (default `1`) |

Arbitration ID encoding:

```python
arb_id = (command << 4) | motor_id
```

so with `MOTOR_ID = 1`, "get position" (`0x0C`) goes out with ID `0x0C1`.

### Command codes used

| Code | Name | Direction | Used for |
|---:|---|---|---|
| `0x00` | motor stop | → motor | Disabling torque on exit |
| `0x01` | motor enable | → motor | Boot sequence, after error reset |
| `0x03` | error reset | → motor | Fault recovery |
| `0x04` | get state | ⇄ | Polled ~1 Hz: temperature, error flags, mode |
| `0x08` | synchronous control | → motor | Optional (`USE_SYNC = 1`) — extra sync after a current command |
| `0x0B` | set current | → motor | **The main control path**: torque as current (float, amps) |
| `0x0C` | get position | ⇄ | Absolute position, radians — the wheel angle source |
| `0x0D` | get speed | ⇄ | Radians/second — used for damping; falls back to differencing position |
| `0x0E` | get current | ⇄ | Measured current for telemetry |
| `0x11` | set config | → motor | Writing parameters (mode, current limit) |
| `0x13` | apply config | → motor | Committing parameters written with `0x11` |

The boot sequence is, in order: enable (`0x01`) → set control mode = 0, open-loop current (`0x11`
param 10) → apply (`0x13`) → set current limit (`0x11` param 20) → apply (`0x13`) → current = 0.

### Parameter indices used

The full parameter table is defined in `xiaomi_motor.py` (`P_*` constants). The ones this project
writes:

| Index | Constant | Meaning | Value used |
|---:|---|---|---|
| 10 | `P_CONTROL_MODE` | 0 = open-loop current, 1 = current limit, 2/3 = speed loops, 4/5 = position loops | `0` |
| 20 | `P_CURRENT_LIMIT` | Motor-level current ceiling, amps | `MOTOR_CURRENT_LIMIT` (10.0) |

Everything else (pole pairs, encoder offset, loop gains, protection voltages, node ID) is left at
the factory values; `tools.py` contains a broader reference implementation if you need to change
them.

### Motor error bits

Decoded by `xiaomi_motor.error_names()`. A non-zero error word triggers the automatic reset path.

| Bit | Meaning |
|---:|---|
| 30 | DC bus over-voltage |
| 29 | DC bus under-voltage |
| 28 | Motor over-speed |
| 21 | Driver general fault |
| 20 | VDS over-current |
| 19 | Gate driver fault |
| 18 | Under-voltage lockout |
| 17 | Over-temperature shutdown |
| 10 | Phase A over-current |
| 9 | Phase B over-current |
| 8 | Phase C over-current |
| 7 | Over-temperature warning |

Bits 30/29/20 dominate in practice **when you back-drive the wheel into a lock** — the motor
regenerates into the supply. That is exactly why `MOTOR_CURRENT_LIMIT` is written at boot and why
`<SERVICE>` exists.

---

## 3. Worked example

A minimal session, with commentary:

```
# boot (REPL)
[PC] UART2 就绪: TX=GPIO17 RX=GPIO16 115200 bps
[状态] angle=0.0 torque=0.00 ...
```

```
PC →  <CFG,K_SPRING=0.02,MAX_CURRENT=4.0>       # tune, persisted
ESP ← <0.4,0.00,0.00,0,0.000,0.000,1375,1412,0.0200,4.00,[]>
                                                  # echo proves K_SPRING took
PC →  <V,0.9,0.0>                                 # game rumble
ESP ← <0.5,1.18,1.16,12,0.000,0.000,1375,1412,0.0200,4.00,['RY']>
                                                  # torque jumps, button pressed
PC →  <FCURVE,0:0,15.4:1.38,32.5:2.72,120:4.06>   # switch to a force curve
PC →  <SERVICE>                                   # clear a bus over-voltage fault
```

---

## 4. Extending the protocol

If you add telemetry fields:

1. Append them at the **end**, before the button list if you can — the host parses positionally.
2. Update `uart_link.build_frame()` **and** bump `FRAME_API`.
3. Update the PC parsers (`host/gamepad_mapper.py`, `host/config_gui.py`,
   `host/serial_monitor.py`) in the same commit, or the GUI will show garbage.
4. Document the change here and in [`CHANGELOG.md`](../CHANGELOG.md).

If you add a command:

1. Add a branch in `parse_line()` returning a tuple.
2. Handle the tuple in `main.py`'s dispatch loop.
3. Keep the "unknown → `None`, never raise" contract, and keep the 256-byte line cap.
