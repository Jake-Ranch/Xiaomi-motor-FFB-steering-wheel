# Troubleshooting

Work down the stack: **power → firmware boot → CAN → peripherals → serial link → host app → game**.
Most "the wheel doesn't work" reports are one of the first three.

- [Fast triage](#fast-triage)
- [Firmware boot and memory](#firmware-boot-and-memory)
- [CAN / motor](#can--motor)
- [Buttons](#buttons)
- [Pedals](#pedals)
- [Serial link to the PC](#serial-link-to-the-pc)
- [GUI and host app](#gui-and-host-app)
- [Packaging the exe](#packaging-the-exe)
- [Motor protection trips](#motor-protection-trips)
- [Still stuck?](#still-stuck)

## Fast triage

| Symptom | Go to |
|---|---|
| Nothing on the REPL at all | [Firmware boot](#firmware-boot-and-memory) |
| `MemoryError` | [Firmware boot](#firmware-boot-and-memory) |
| Boots, but no torque | [CAN / motor](#can--motor) |
| Boots and torque works, PC sees nothing | [Serial link](#serial-link-to-the-pc) |
| PC sees frames, no pad appears | [GUI and host app](#gui-and-host-app) |
| Pad appears, wheel does not shake | [GUI and host app](#gui-and-host-app) |
| Everything works, then goes limp after a lock | [Motor protection](#motor-protection-trips) |

## Firmware boot and memory

### `MemoryError` during boot

The ESP32-WROOM has ~100 KB of free heap at a clean boot and a single module compile can peak at
80 KB. A memory error almost always means **the wrong files are on the board**.

1. Connect to the REPL and read the boot log. Every import prints a `[内存] …` line.
2. Compare against a healthy boot:
   ```
   [内存] main.py 编译完之后可用堆: 75856 字节(74.1KB)
   [内存] import foot_pedal 之后: 可用 52800 字节(51.6KB)   ← healthy ≈ 50 KB
   [内存] import status_led 之后: 可用 45800 字节(44.7KB)
   ```
3. If `import foot_pedal 之后` drops to ~12 KB, the `foot_pedal.py` on the board is not this
   project's version — re-upload it.
4. Delete anything stale: `pedal_init.py`, `pedal_cal.py`, old copies of the runtime files.
5. Soft reset with **Ctrl-D**. `Ctrl-C` does not free compiled code, so a "stop and run again" loop
   eats the heap.

Estimating cost when writing new firmware: compile peak ≈ statements × 110 bytes, resident ≈
statements × 35 bytes.

### The board refuses to start a second copy

Working as designed. `pinconfig._MAIN_RUNNING` blocks a second instance, which would otherwise double
memory use, fight for the CAN bus and fight for UART2. If you see this after a crash: soft reset.

### `uart_link.py 是旧版（FRAME_API 太旧）`

`main.py` and `uart_link.py` on the board are from different versions. Upload the current
`uart_link.py`, soft reset. This exists because a half-updated board used to crash with a bare
`TypeError` inside `build_frame()`.

### LED never lights

`LED_ACTIVE_LOW = 0` assumes active-high. Many WROOM boards are wired the other way. Set it to `1`
and reset. (This is a single-colour LED: `red`, `green` and `blue` all just mean "on".)

## CAN / motor

### `OSError: [Errno 116] ETIMEDOUT`

The ESP32 sent a CAN frame and nobody answered. In order of likelihood:

1. Motor not powered (24 V missing) — check before anything else.
2. `CAN_H` / `CAN_L` swapped.
3. No 120 Ω termination, or only one end terminated.
4. `MOTOR_ID` does not match the motor's node ID.
5. Common ground missing between the ESP32 and the motor supply.

### Boots fine, angle reads, but no torque

- Did you power the motor **after** the ESP32? Reverse order means the enable/config sequence ran
  against an unpowered motor. Power cycle correctly.
- `USE_MODE = 0`? That deliberately disables torque.
- `MAX_CURRENT` at 0, or `DIR_SIGN` interacting with a wrong zero.
- Motor in an error state: press **🔧 电机服务** (or send `<SERVICE>`), then read the error bits from
  the REPL log.

### Angle sign is wrong

Steer right, angle decreases → set `DIR_SIGN = -1`. If only the *game* is inverted, use
`angle_invert` in `btn_map.txt` instead — they are independent settings.

### Speed reads zero

The firmware reads speed with command `0x0D` and falls back to differencing position after ten
consecutive failures. If speed stays 0, the fallback is active, which is fine but slightly noisier
for damping. Check the wiring if you care.

## Buttons

### All 16 buttons read `1` (or `scan()` returns `[]`)

This is the single most common wiring fault, and it fails silently.

1. **Swap SDA and SCL.** It does not raise an error; the expander simply never answers.
2. Check common ground.
3. Check the expander is on **3V3**, not 5 V.
4. Long dupont wiring: drop `PCF_FREQ` to `100000`.
5. `!!! 地址不稳` or "address changed from 0x?? to 0x??" → an address pin (A0/A1/A2) is floating;
   re-solder the module.

`Errno 19 ENODEV` means "the slave did not ACK" — that is a wiring/address problem, not an illegal
address.

### Some buttons work, one does not

Swap the switch with a known-good one. If the fault follows the switch, it is the switch; if it
stays on the same pin, it is the expander pad or that wire. Also check the name in `pcf_dict` matches
the name used in `btn_map.txt` — an unmapped name is silently ignored by the host.

## Pedals

### Reading pinned at 0 or 65535

In order of what actually caused it here:

1. **Cold joint on the signal wire.** The classic signature is a slow sawtooth: 0 → full → 0 over
   roughly 8 seconds. Re-solder.
2. Floating input (no ground, or wiper not connected).
3. `PEDAL_*_INVERT` set on a pedal that does not need it.
4. ADC ghost reading — the firmware already discards the first conversion after a channel switch;
   if you modified `foot_pedal.py`, keep that.

### Pedal direction is inverted

`PEDAL_OIL_INVERT = 1` / `PEDAL_BRAKE_INVERT = 1`. Do not rewire.

### Pedal shows 0 until it is almost fully pressed

Calibration window too wide, or the pedal was calibrated with a foot resting on it. Re-run the
wizard (see [`calibration.md`](calibration.md#2-pedals)).

## Serial link to the PC

Use `host/serial_monitor.py` to bisect this quickly:

```powershell
cd host
python serial_monitor.py --scan
```

| What you see | Meaning |
|---|---|
| `0 bytes` on every port | Physical layer: wrong port, TX/RX not crossed, no common ground |
| Bytes but no `<…>` | You connected to the ESP32's **REPL** port instead of UART2 |
| Frames containing `<…>` | Link is healthy — the problem is in the host app |
| Cyclic garbage | Baud rate mismatch (must be 115200 both ends) |
| Frames only at boot | The firmware crashed after boot; read the REPL |

### `PermissionError` / "access denied"

The port is exclusive. Close Thonny, any running `gamepad_mapper.py`, and the GUI's other mode. The
GUI log usually names the culprit.

### Telemetry stuck at `-`

You did not press **🔌 连接串口** or **▶ 启动 Gamepad**. Also normal for the first few seconds after
power-up: the firmware is doing the CAN self-test, motor bring-up and 20-sample zero capture.

## GUI and host app

### Chinese text renders as boxes

Matplotlib defaults to `DejaVu Sans`, which has no CJK glyphs. The app auto-selects a system CJK font
and prints its name at start-up (e.g. `中文字体 : Microsoft YaHei`). If no CJK font exists, install
one (Windows: "Optional features → Chinese language support").

### Window flashes and closes

Use `run_gui.bat`, not a hand-made shortcut into a Chinese path. `cmd.exe` parses batch files as
ANSI/GBK, so a UTF-8 `.bat` containing non-ASCII gets mangled. `run_gui.bat` is ASCII-only and calls
`launcher.py`.

### `UnicodeEncodeError` when redirecting output

Old code printed emoji to a GBK console. Current scripts call `sys.stdout.reconfigure(encoding="utf-8",
errors="replace")`, so redirection works. If you add a script, do the same.

### No virtual pad appears in `joy.cpl`

- ViGEmBus not installed, or installed but not rebooted.
- Port already owned by another process.
- Check **▶ 启动 Gamepad** is actually running (the button toggles to ■ 停止).

### Pad appears, rumble does nothing

1. Test the feedback path without the game: **📳 测试震动**. No kick → problem is ESP32 side
   (`VIB_*`, `MAX_CURRENT`, `<V>` frames arriving — watch the log).
2. Kick works but the game does nothing → the game is not sending XInput rumble (many titles only
   rumble on impacts, and some disable it for third-party pads).
3. Kick is very weak under load → the spring is already at `MAX_CURRENT`; the clamp eats the
   vibration. Raise `MAX_CURRENT` or lower `K_SPRING`.
4. Wheel shakes forever after the game crashes → you should not see this; `VIB_TIMEOUT_MS = 200`
   stops it. If you do, that value was changed.

### `keyboard` needs administrator rights

The `keyboard` package hooks global keys. In keyboard-fallback mode (`--no-serial`), `F8` may not
register unless the terminal is elevated.

## Packaging the exe

| Problem | Fix |
|---|---|
| Build fails with a recursion error | The excludes list in `build_exe.py` handles torch/tensorflow/pandas; if you added another heavy library, exclude it too |
| `matplotlib` missing at runtime | `--collect-all matplotlib` is already passed; make sure the spec was regenerated by `build_exe.py`, not hand-edited |
| Exe starts, no pad | The mapper is bundled as a data file and loaded by path; check `gamepad_mapper.py` sits next to the exe if you replaced it manually |
| `dist/` missing `btn_map.txt` | `build_exe.py` copies it after a successful build; a failed build skips the copy |

## Motor protection trips

**Symptom:** the rim is strong, you steer into a mechanical lock (or flick it fast), and torque
disappears until you power cycle.

**Cause:** a directly-driven rim back-drives the motor, which regenerates into the 24 V rail. Bus
over-voltage (bit 30) or over-current (bit 20) trips the driver's protection. This is physics, not a
firmware bug.

Mitigations, in order of usefulness:

1. **Add supply headroom** — a bigger PSU and/or a brake resistor if your driver supports one.
2. **Lower `MAX_CURRENT`** so there is less energy to dump when you slam the lock.
3. **Press `<SERVICE>`** (🔧 电机服务) to reset and re-enable without a power cycle.
4. Check `MOTOR_CURRENT_LIMIT` is ≥ `MAX_CURRENT`; that second clamp limits how much current the
   motor can be driven with, but cannot stop regeneration.

If resets keep failing, suspect the supply: under-voltage (bit 29) is the most common cause of
"reset worked, then tripped again immediately".

## Still stuck?

Open an issue with:

- What you expected vs what happened
- The **complete** REPL boot log (it is short and contains the memory, config and CAN diagnostics)
- The host-side log from the GUI (or the output of `serial_monitor.py --seconds 10`)
- Your `pinconfig.py` **section 1–6 values only** and the motor model / supply rating
- A photo of the wiring if it is a CAN or I²C problem

Please do not paste API keys, serial numbers or personal paths — none of those help diagnose this
project.
