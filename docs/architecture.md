# Architecture & design notes

This document explains *why* the code is shaped the way it is. If you are about to change the
firmware, read [The memory budget](#the-memory-budget) first — it is the constraint that dictates
almost every other decision in this repository.

- [System split](#system-split)
- [The memory budget](#the-memory-budget)
- [Import order is load-bearing](#import-order-is-load-bearing)
- [The control loop](#the-control-loop)
- [Wire protocol design](#wire-protocol-design)
- [Safety layers](#safety-layers)
- [Why calibration lives on the PC](#why-calibration-lives-on-the-pc)
- [File responsibilities](#file-responsibilities)

## System split

```
┌──────────────────────────── firmware (real time) ────────────────────────────┐
│  CAN I/O  ·  torque loop  ·  button scan  ·  ADC sampling  ·  50 Hz framing   │
└───────────────────────────────────┬──────────────────────────────────────────┘
                                    │ UART2, line-oriented ASCII
┌───────────────────────────────────▼──────────────────────────────────────────┐
│  host (everything else): normalisation, calibration, curves, virtual pad,    │
│  rumble routing, persistence of PC-side config, UI, packaging               │
└──────────────────────────────────────────────────────────────────────────────┘
```

The rule is simple: **anything that can be slow, allocate, or print belongs on the PC**. The ESP32
knows how to do four things — read CAN, run the torque equation, scan buttons, emit a frame — and
nothing else. When a feature is requested, the first question is "can the PC do it?".

Two consequences worth knowing:

- A **pedal calibration** feature used to live in the firmware (roughly 719 statements). Moving it to
  the PC cut about 25 KB of resident memory and up to 70 KB of compile peak. That single change is
  what made the firmware fit comfortably.
- The firmware still *persists* tuning values (`wheel_cfg.txt`), because the whole point of
  persistence is to survive the PC not being there.

## The memory budget

Measured on the reference board: **ESP32-WROOM-32, MicroPython v1.19.1, clean boot ≈ 99.9 KB free
heap**.

| Stage | Free heap | Notes |
|---|---:|---|
| Clean boot, nothing uploaded running | ~99.9 KB | The ceiling you are working within |
| After `main.py` compiles | ~74.1 KB | Compiling `main.py` itself costs ~26 KB |
| After `import foot_pedal` | ~51.6 KB | ~50 KB is the healthy figure; ~12.8 KB means a stale file on the board |
| After `import status_led` | ~44.7 KB | After all imports |
| Resident after boot | ~69 KB used | Measured start-up path is ~2024 statements |
| Worst single module compile peak | 54–80 KB | `foot_pedal` alone peaks at 53–80 KB; it fails with `MemoryError` when only 53.4 KB is free |

Practical rules that follow:

1. **Do not add statements to the boot path** without removing some. The budget is spent.
2. **Import the biggest module while the heap is emptiest.** `main.py` imports
   `foot_pedal → status_led → xiaomi_motor → wheel_buttons(+pcf8575) → uart_link → cfg_store`
   deliberately; changing that order can turn a working build into a `MemoryError`.
3. **`Ctrl-C` does not free memory, `Ctrl-D` does.** Stopping a runaway script and re-running it
   leaves the previous compile in RAM. When in doubt: soft reset.
4. Long-term escape hatches: freeze modules into the firmware image, or pre-compile to `.mpy` with
   `mpy-cross`.

`memcheck.py` prints the whole picture (free heap, per-import cost, on-device file sizes) — run it
before and after any firmware change.

## Import order is load-bearing

Besides memory, order also determines *whether a second copy of the program can start*. `main.py`
sets `pinconfig._MAIN_RUNNING` **before** the expensive imports; a second instance (auto-run at boot
plus someone pressing Run in Thonny) is detected and refused there. Without that guard the second
copy doubles memory usage, fights for the CAN bus (`ETIMEDOUT`) and tries to grab UART2 at the same
time.

## The control loop

Per iteration (`SpringDamper.update` in `main.py`):

```text
pos_deg  = (pos_rad - zero_rad) * 57.29578 * DIR_SIGN
spd_dps  = spd_rad * 57.29578 * DIR_SIGN
err      = TARGET_ANGLE_DEG - pos_deg

spring   = 0                     if |err| <= DEAD_ZONE          # dead zone kills the spring term
         = K_SPRING * err        otherwise, with a linear ramp back to full force
integral = clamp(integral + K_INT * err * dt, ±INT_LIMIT)
torque   = spring + integral - K_DAMPER * spd_dps
torque  += FRICTION_COMP * sign(torque)
ema     += EMA_ALPHA * (torque - ema)
current  = clamp(ema, ±MAX_CURRENT)          # plus over-speed damping
```

Design notes:

- **The dead zone only suppresses the position term.** Damping keeps working inside it, so a fast
  sweep through centre is still damped, and there is no static oscillation at centre.
- **Damping is a velocity term, not a derivative of the error.** Reading speed straight from the
  motor (`0x0D`) is quieter than differencing position; if the motor stops answering, the firmware
  falls back to position differencing after ten consecutive failures rather than failing hard.
- **Force curve overrides the spring** entirely: `torque = curve(|err|)·sign(err) - K_DAMPER·spd`.
  While a curve is active, `K_SPRING`, `K_INT` and `FRICTION_COMP` have no effect — that surprises
  people, so the GUI greys nothing out but the docs say it loudly.
- **Read failures zero the torque immediately** and reset the integral. Never drive a motor on stale
  position data.

## Wire protocol design

Three decisions keep the link robust on a hobby-grade USB-TTL adapter:

1. **One line per message, terminated by `\n`.** No binary framing, no length prefixes — you can
   debug the whole protocol with a serial monitor.
2. **Resynchronise by discarding junk.** The receiver throws away everything before the first `<`
   and caps a line at 256 bytes, so the gibberish emitted while the PC reboots cannot poison the
   next frame.
3. **Version the frame, not the firmware.** `uart_link.FRAME_API` is bumped whenever the telemetry
   frame changes shape. `main.py` checks it at boot and, on a mismatch, disables PC comms with a
   human-readable message instead of dying inside `build_frame()` with
   `function takes 9 positional arguments but 11 were given`.

Field order in the telemetry frame deliberately keeps the **first six fields identical to the
predecessor project**, so older host builds can still parse the stream (they simply ignore the extra
fields).

## Safety layers

| Layer | Mechanism |
|---|---|
| Torque ceiling | `MAX_CURRENT` clamps the commanded current every iteration |
| Motor-level ceiling | `MOTOR_CURRENT_LIMIT` is written to motor parameter 20 at boot (must be ≥ `MAX_CURRENT`) |
| Over-speed | Above `MAX_WHEEL_SPEED_DPS`, extra counter-damping is added |
| Soft start | For `SOFT_START_MS` (1.5 s) after boot, torque ramps from 0 to full |
| Stale PC | Rumble expires after `VIB_TIMEOUT_MS` (200 ms) of silence |
| Motor faults | Status is polled every second; a non-zero error triggers reset → enable → mode → apply |
| Lost position | A failed read commands zero current and clears the integrator |
| Exit path | `finally:` zeroes torque and disables the motor on `Ctrl-C` or an exception |
| Double run | `_MAIN_RUNNING` flag refuses a second copy before it allocates anything |

## Why calibration lives on the PC

Beyond memory, moving calibration to the PC buys three things:

- **You can recalibrate without reflashing.** Pedal min/max are written into `host/btn_map.txt`.
- **The raw values survive.** The ESP32 reports `0–65535`; the PC decides what "pressed" means. If
  you later change pedals, you only re-run the wizard.
- **The thresholds are inspectable.** The 10 % end-stop margins are in the source, not in an opaque
  blob on the board.

The legacy `foot_min` / `foot_max` keys in `btn_map.txt` are from the opposite design (the ESP32
sending normalised values). They are **deprecated and inert**; leave them alone and do not try to
fix a pedal problem by editing them.

## File responsibilities

| File | Owns | Must not do |
|---|---|---|
| `pinconfig.py` | Every hardware constant and default | Contain logic |
| `main.py` | Boot order, zero capture, loop, command dispatch | Contain pin numbers |
| `xiaomi_motor.py` | CAN command codes, parameter table, error decoding | Know about the PC |
| `uart_link.py` | Frame build/parse, `FRAME_API` | Know about torque |
| `cfg_store.py` | `wheel_cfg.txt` load/merge/clear | Validate semantics |
| `wheel_buttons.py` | Debounce, name resolution | Talk I²C directly (that is `pcf8575.py`) |
| `foot_pedal.py` | Read raw ADC, filter, report | Normalise or calibrate |
| `status_led.py` | Boot/blink semantics | Decide control flow |
| `memcheck.py` | Diagnostics | Be imported by `main.py` |
