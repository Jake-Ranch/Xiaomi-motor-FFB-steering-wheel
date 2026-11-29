# Host software guide (Windows)

The PC side turns the serial stream into an Xbox 360 pad and gives you a control panel for
everything that happens on the other end of the cable.

> **Language note:** all GUI labels and log messages are Chinese in this release. Buttons are
> referenced below by their icon + Chinese label so you can find them on screen.

- [Requirements](#requirements)
- [Install](#install)
- [Two operating modes](#two-operating-modes)
- [The GUI at a glance](#the-gui-at-a-glance)
- [btn_map.txt reference](#btn_maptxt-reference)
- [Profiles and JSON files](#profiles-and-json-files)
- [Command-line tools](#command-line-tools)
- [Packaging a standalone exe](#packaging-a-standalone-exe)
- [Encoding notes (why BOM matters)](#encoding-notes-why-bom-matters)

## Requirements

| Item | Requirement |
|---|---|
| OS | Windows 10/11 (the force-feedback path needs ViGEmBus, a Windows kernel driver) |
| Python | 3.10 – 3.14 (verified on 3.12 and 3.14) |
| Driver | [ViGEmBus 1.22.0+](https://github.com/nefarius/ViGEmBus/releases) — install once, reboot |
| Packages | `vgamepad`, `pyserial`, `keyboard`, `matplotlib`, `numpy` (see `host/requirements.txt`) |
| Tk | Ships with the python.org installer. The Microsoft Store build also has it |

Tkinter is the only GUI dependency that is not on PyPI — if `import tkinter` fails, reinstall Python
from python.org with the default options.

> **Package vs driver.** `vgamepad` (the Python package) is required even for serial-only mode: the
> GUI checks for it at start-up and exits with a clear message if it is missing. The **ViGEmBus
> driver** is only needed when you actually create a virtual pad (gamepad mode). So you can install
> the package, use the GUI for telemetry and tuning, and skip the driver until you want to play.

## Install

```powershell
cd host
python -m pip install -r requirements.txt
```

Then either double-click `run_gui.bat` or:

```powershell
python launcher.py
```

`run_gui.bat` is deliberately ASCII-only and uses `launcher.py` as a trampoline: `cmd.exe` parses
batch files as ANSI/GBK, so a batch file containing a UTF-8 Chinese path gets mangled and the window
"flashes and quits". The trampoline lets Python read the UTF-8 path correctly.

## Two operating modes

| Mode | How | What it gives you | Needs ViGEmBus? |
|---|---|---|---|
| Serial only | **🔌 连接串口** | Telemetry, pedal calibration, live tuning, force-curve sending | No |
| Gamepad | **▶ 启动 Gamepad** | Everything above **plus** a virtual Xbox 360 pad and rumble → force feedback | Yes |

The serial port is **exclusive**. Starting the gamepad mode inside the GUI, running
`gamepad_mapper.py` separately, or having Thonny open the port are mutually exclusive — the loser
gets "access denied". Close the other program first.

Both modes coexist with the ESP32's own USB port (REPL), because that is a different COM port.

## The GUI at a glance

```
┌ toolbar ───────────────────────────────────────────────────────────────────────┐
│ 📂 load   💾 save   📄 open btn_map   🔌 connect   ▶ gamepad   ■ stop          │
│ 🎯 pedal wizard   ☑ auto-apply   📤 apply now   🗑 clear ESP32   📳 test rumble │
│ 🔧 motor service                                          COM port ▾  baud ▾   │
├───────────────────────────┬───────────────────────────────────────────────────┤
│ steering sensitivity      │  parameter sliders (8 groups, 26 values)          │
│ (Catmull-Rom spline)      │  ★ spring/damper  ★ limits/filter                 │
│                           │  ★ safety/vibration/direction  ★ vibration       │
│ force curve               │  ★ target angle                                   │
│ (angle° → current A)      │  - PC-side: steering, pedal, rumble forward       │
├───────────────────────────┴───────────────────────────────────────────────────┤
│ telemetry: port · frames · angle · pad · torque · measured · speed · buttons   │
│ pedals:  bar + normalised + raw + calibration window                          │
│ verify:  slider value vs frame echo  ✅ / ⚠️                                   │
│ log:     timestamped, last 500 lines, auto-scroll                             │
└───────────────────────────────────────────────────────────────────────────────┘
```

**Steering spline (top left).** Drag control points, right-click to add/remove. The green dot and
vertical line track the live wheel angle; the yellow band is the dead zone. Saved as
`spline_curve.json`.

**Force curve (bottom left).** Horizontal axis is angle in degrees, vertical is force in amps
(clamped at 5 A on the canvas). Default is a 7-point line; the last segment is extrapolated so you
can push the end-stop feel up. Send with **📤 立即下发** or automatically when auto-apply is ticked.
Saved as `force_curve.json`.

**Sliders (right).** Anything marked ★ is sent to the ESP32 as `<CFG,…>` and persisted there;
unmarked values live on the PC only (steering, pedals, rumble forwarding). The **verify** row
compares what you asked for with what the telemetry frame echoes back:

- ✅ green — the board is running your value
- ⚠️ red — the board is not (wrong port, old firmware, `<CFG>` disabled)

**Toolbar actions**

| Button | Effect |
|---|---|
| 📂 载入配置 / 💾 另存配置 | Load/save a full profile (`steering_profile.json`) |
| 📄 打开 btn_map.txt | Open the config file in the default editor |
| 🔌 连接串口 | Open the port, start telemetry (no gamepad) |
| ▶ 启动 Gamepad | Stop serial-only mode, start the embedded mapper |
| ■ 停止 | Stop whichever mode is running |
| 🎯 踏板标定 | Pedal calibration wizard (see [`calibration.md`](calibration.md)) |
| ☑ 改动立即下发 | Auto-send `<CFG,…>` on slider release |
| 📤 立即下发 | Send everything now |
| 🗑 清除ESP32固化 | Send `<RESET>` — board returns to `pinconfig.py` on next boot |
| 📳 测试震动 | Send a rumble burst to sanity-check the feedback path |
| 🔧 电机服务 | Send `<SERVICE>` — clear motor errors, re-enable, re-apply limits |

## btn_map.txt reference

One file holds everything the PC side needs. It is re-read on save (hot reload, ~0.5 s), and only
keys that are actually present are sent to the board — a fully commented-out parameter block means
"leave the ESP32 alone", which is why the fancy parameters ship commented out.

### Serial

| Key | Default | Meaning |
|---|---|---|
| `port` | `COM5` | Serial port. `AUTO` scans for a device whose name contains `CH340` and skips Bluetooth |
| `baudrate` | `115200` | Must equal `pinconfig.UART_BAUD` |
| `auto_port` | `1` | Fall back to scanning if the fixed port disappears |

### Steering (PC-side)

| Key | Default | Meaning |
|---|---|---|
| `zero_angle_range` | `0` | Ignore small angles around centre |
| `angle_max` | `45` | Degrees that map to full stick deflection |
| `angle_sensitivity` | `1` | Extra multiplier on top of `angle_max` |
| `angle_invert` | `0` | Flip the stick direction |

### Pedals

| Key | Meaning |
|---|---|
| `PEDAL_OIL_MIN_RAW` / `PEDAL_OIL_MAX_RAW` | Throttle calibration window, written by the wizard |
| `PEDAL_BRAKE_MIN_RAW` / `PEDAL_BRAKE_MAX_RAW` | Brake calibration window |
| `PEDAL_OIL_INVERT` / `PEDAL_BRAKE_INVERT` | Invert a pedal whose rest position is high |
| `foot_min` / `foot_max` | **Deprecated and inert** — legacy design where the ESP32 normalised. Do not use them to fix a pedal |

### Rumble forwarding (PC-side)

| Key | Default | Meaning |
|---|---|---|
| `vib_send_interval` | `0.01` | Minimum seconds between `<V,…>` frames (rate limit, newest wins) |
| `vib_intensity` | `1` | Global scale on the normalised rumble before sending |
| `shoulder_threshold` | `0.1` | Trigger level above which the shoulder button is also pressed |

### Axes

| Key | Default | Meaning |
|---|---|---|
| `angle` | `LEFT_JOYSTICK_X` | Axis for steering |
| `oil` | `RIGHT_SHOULDER` | Axis/button used when throttle is treated as a button |
| `brake` | `LEFT_SHOULDER` | Same for brake |

Throttle also drives `right_trigger`, brake drives `left_trigger`; the shoulder entries are the
secondary binding used above `shoulder_threshold`.

### Buttons

Left side = the name from `pinconfig.pcf_dict`; right side = one of `A B X Y START BACK
LEFT_THUMB RIGHT_THUMB LEFT_SHOULDER RIGHT_SHOULDER DPAD_UP DPAD_DOWN DPAD_LEFT DPAD_RIGHT NONE`.

The shipped mapping (16 physical → 14 XUSB, so two pairs share a button):

| Physical | Xbox | Physical | Xbox |
|---|---|---|---|
| `RY` | `X` | `LY` | `LEFT_THUMB` |
| `RW` | `Y` | `LW` | `RIGHT_THUMB` |
| `RB` | `A` | `LB` | `LEFT_SHOULDER` |
| `RR` | `B` | `LR` | `RIGHT_SHOULDER` |
| `RTOP` | `START` | `LTOP` | `BACK` |
| `RTUP` | `DPAD_RIGHT` | `LTUP` | `DPAD_UP` |
| `RTDO` | `DPAD_DOWN` | `LTDO` | `DPAD_LEFT` |
| `RTUPOUT` | `RIGHT_THUMB` | `LTUPOUT` | `LEFT_THUMB` |

### Motor feel (optional, sent as `<CFG,…>`)

`K_SPRING`, `K_DAMPER`, `K_INT`, `INT_LIMIT`, `DEAD_ZONE_DEG`, `MAX_CURRENT`, `EMA_ALPHA`,
`FRICTION_COMP`, `MAX_WHEEL_SPEED_DPS`, `SPEED_DAMP_GAIN`, `DIR_SIGN`, `VIB_GAIN`, `VIB_MAX`,
`TARGET_ANGLE_DEG`. The file ships with these commented out; the GUI writes live ones back into the
file as you tune.

## Profiles and JSON files

| File | Written by | Contents |
|---|---|---|
| `btn_map.txt` | you + the GUI | Primary configuration (all of the above) |
| `steering_profile.json` | 💾 另存配置 | Full snapshot: `version`, `target`, `angle_max`, 26 params, spline points |
| `force_curve.json` | force-curve canvas | `{"force_points": [[angle, amps], …]}` |
| `spline_curve.json` | spline canvas (optional) | Catmull-Rom control points for sensitivity |

Profiles are plain JSON — diff them, version them, share them in an issue.

## Command-line tools

### gamepad_mapper.py

```powershell
python gamepad_mapper.py                     # use btn_map.txt next to the script
python gamepad_mapper.py --port COM7         # override the port
python gamepad_mapper.py --list-ports        # what does Windows see?
python gamepad_mapper.py --no-serial         # keyboard-only fallback
```

Keyboard fallback (no wheel attached): `i` throttle, `k` brake, `j`/`l` steer left/right, `a b x y`
buttons, `v` = LB, `r` = RB, `s` = Start, **F8** to quit.

### serial_monitor.py

```powershell
python serial_monitor.py --scan              # try every port, report which one speaks
python serial_monitor.py --port COM7 --seconds 10
python serial_monitor.py --port COM7 --baud-scan
python serial_monitor.py --port COM7 --hex   # raw bytes
```

It distinguishes "no bytes at all" (wiring), "bytes but not `<…>`" (you are on the REPL port) and
"real frames" (the link is fine, look at the mapper) by the ratio of printable characters.

## Packaging a standalone exe

```powershell
python -m pip install pyinstaller
python build_exe.py --bump --clean
```

Output: `host/dist/XiaomiWheelConfig_vX.Y.Z.exe` (~45 MB, single file, no console window), with
`btn_map.txt`, `force_curve.json` and the icon copied next to it. `--bump` increments `VERSION`
first, `--clean` removes `build/` and `dist/` first.

Ship the exe together with those config files and a link to ViGEmBus. Note that `*.spec` files are
**not** committed: `build_exe.py` regenerates one each run, which keeps absolute paths out of the
repository.

## Encoding notes (why BOM matters)

Three separate encoding traps shaped this code base — worth knowing before you "fix" one of them:

1. **`btn_map.txt` is UTF-8 *with* BOM.** Chinese Windows Notepad guesses GBK for BOM-less files and
   mangles the comments. It is read with `encoding="utf-8-sig"`, so the BOM is harmless and the file
   opens correctly in any editor.
2. **`.bat` files stay ASCII-only**, because `cmd.exe` parses batch files in the OEM code page. The
   Chinese-named Python script is reached through `launcher.py`.
3. **Console output is forced to UTF-8** via `sys.stdout.reconfigure(...)`. Redirecting output to a
   file on a GBK console would otherwise raise `UnicodeEncodeError` and kill the mapper mid-race.

Matplotlib also needs an explicit CJK font (`Microsoft YaHei` is picked at start-up) or every Chinese
label renders as boxes.
