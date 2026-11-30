<div align="center">
  <img src="docs/images/banner.png" alt="Xiaomi FFB Wheel" width="100%">
</div>

<h1 align="center">Xiaomi FFB Wheel</h1>

<p align="center">
  <b>A DIY force-feedback steering wheel driven by a Xiaomi robot joint motor over CAN.</b><br>
  ESP32-WROOM + MicroPython firmware · Windows configuration app · spring + damping self-centring ·
  real rumble feedback from games.
</p>

<p align="center">
  <a href="LICENSE"><img alt="Software licence: MIT" src="https://img.shields.io/badge/software-MIT-22c55e.svg"></a>
  <a href="LICENSES/CERN-OHL-W-2.0.txt"><img alt="Hardware licence: CERN-OHL-W-2.0" src="https://img.shields.io/badge/hardware-CERN--OHL--W--2.0-e11d48.svg"></a>
  <a href="LICENSES/CC-BY-4.0.txt"><img alt="Docs licence: CC BY 4.0" src="https://img.shields.io/badge/docs-CC%20BY%204.0-db2777.svg"></a>
  <img alt="Python 3.10+" src="https://img.shields.io/badge/python-3.10%2B-3776ab.svg">
  <img alt="MicroPython" src="https://img.shields.io/badge/firmware-MicroPython-2f8f6f.svg">
  <img alt="Platform: Windows 10/11" src="https://img.shields.io/badge/host-Windows%2010%2F11-0078d6.svg">
  <a href="https://github.com/Jake-Ranch/Xiaomi-motor-FFB-steering-wheel/commits"><img alt="Last commit" src="https://img.shields.io/github/last-commit/Jake-Ranch/Xiaomi-motor-FFB-steering-wheel.svg"></a>
</p>

<p align="center">
  <b>English</b> · <a href="README.zh-CN.md">简体中文</a>
</p>

---

> **TL;DR** — An ESP32-WROOM drives a 24 V CAN robot joint motor in torque (current) mode and
> runs a *spring + damper* loop so the wheel self-centres with adjustable weight. It streams
> angle, pedal and 16 button states to a PC at 50 Hz; a Windows app maps that to an **Xbox 360
> gamepad**, and the game's rumble is sent back to the motor as force feedback.
>
> **Status:** v1.3.0, verified on one physical build. The firmware and host app are stable enough
> to drive in a sim daily, but there is exactly one reference build — expect to tune values for
> your own motor, gearing and rim. UI strings and firmware logs are currently **Chinese only**
> (see [Limitations](#limitations--roadmap); English localisation is a great first PR).

<div align="center">
  <img src="docs/images/build-front.jpg"
       alt="The reference build: a printed rim with a CNC-cut button plate, paddles, and the CAN joint motor mounted behind it"
       width="88%">
  <br>
  <sub><b>The reference build.</b> CNC-cut button plate with eight metal buttons and two encoders,
  3D-printed grips, paddles behind the rim, motor on a machined mount.
  <em>Photo: the author, CC BY 4.0.</em></sub>
</div>

<details>
<summary><b>Table of contents</b></summary>

- [Why this exists](#why-this-exists)
- [What you get](#what-you-get)
- [How it works](#how-it-works)
- [The reference build](#the-reference-build)
- [Hardware you need](#hardware-you-need)
- [Pin map](#pin-map)
- [Quick start](#quick-start)
  - [1. Flash MicroPython with CAN support](#1-flash-micropython-with-can-support)
  - [2. Upload the firmware](#2-upload-the-firmware)
  - [3. Wire it up](#3-wire-it-up)
  - [4. Install the host app](#4-install-the-host-app)
  - [5. First power-up and calibration](#5-first-power-up-and-calibration)
- [Repository layout](#repository-layout)
- [The serial protocol in 30 seconds](#the-serial-protocol-in-30-seconds)
- [Tuning cheat sheet](#tuning-cheat-sheet)
- [Packaging a standalone .exe](#packaging-a-standalone-exe)
- [Troubleshooting](#troubleshooting)
- [Limitations & roadmap](#limitations--roadmap)
- [Contributing](#contributing)
- [Licensing](#licensing)
- [Credits & third-party work](#credits--third-party-work)
- [Safety](#safety)

</details>

---

## Why this exists

Commercial direct-drive wheels cost more than a used car. The cheap path is a stepper motor on a
belt — but a stepper has no torque mode, so the "feel" is a stack of position-error hacks.

A **robot joint motor** (the Xiaomi/CyberGear-class actuator used in quadruped robots) fixes that:
it is a real servo with a built-in encoder, a CAN interface and — crucially — **direct current
(torque) control**. Feed it a current and the rim pushes your hands with a proportional force.
That makes a proper spring-and-damper wheel possible with ~200 lines of control code, no belt, no
driver, no gearbox of your own.

This project is the whole stack for that idea: firmware, host app, protocol, calibration flow, and
the hard-won troubleshooting notes (memory limits, CAN quirks, ADC ghost readings) that turn a
bench prototype into something you can actually race with.

**Compared with its predecessor** (a closed-loop *stepper* FFB wheel, not published as part of this
repository): three-segment PID on a stepper → spring + damper on a native torque motor, with the
parameter names, frame layout and tuning workflow changed along with it.

## What you get

| | Feature | Notes |
|---|---|---|
| 🎯 | **Real torque feedback** | Motor runs in current mode; force is proportional to error, not to a fake position target |
| 🌀 | **Spring + damper self-centring** | Adjustable stiffness `K_SPRING`, damping `K_DAMPER`, optional integral term and friction compensation |
| 📐 | **Force curve editor** | Up to 12 points of *angle → current*, so the rim gets heavy near the locks like a real car |
| 🕹️ | **Xbox 360 virtual gamepad** | `vgamepad` + ViGEmBus; any XInput game sees a normal controller |
| 📳 | **Rumble → force feedback** | Game rumble arrives as an XInput notification and is forwarded to the motor (`<V,left,right>`) |
| 🎛️ | **16 physical buttons** | PCF8575 I²C expander, remappable to 14 XUSB buttons via one text file |
| 🦶 | **Two analogue pedals** | Throttle GPIO34 / brake GPIO35, raw ADC streamed to the PC, normalised and calibrated on the PC |
| 🔥 | **Hot reload** | Edit `host/btn_map.txt`, save, and the running app picks it up — no restart |
| 💾 | **Settings survive power loss** | `<CFG,…>` writes a whitelist of parameters to `wheel_cfg.txt` on the ESP32 |
| 🧠 | **Read-back verification** | Telemetry echoes the live `K_SPRING`/`MAX_CURRENT` so the GUI can prove a value took effect |
| 🛡️ | **Safety rails** | Current clamp, over-speed damping, 1.5 s soft start, motor error auto-reset, rumble timeout when the PC dies |
| 🖥️ | **Serial-only mode** | Use the GUI for telemetry/tuning without ViGEmBus and without creating a gamepad |

## How it works

```mermaid
flowchart LR
    subgraph RIG["Steering wheel"]
        MOT["Xiaomi joint motor<br/>24 V · CAN 1 Mbit/s"]
        BTN["16 buttons<br/>PCF8575 · I²C"]
        PED["Throttle / brake<br/>GPIO34 / GPIO35"]
        LED["Status LED<br/>GPIO2"]
    end

    ESP["ESP32-WROOM<br/>MicroPython firmware"]
    PC["Windows PC<br/>host/config_gui.py"]
    GAME["Game / simulator"]

    BTN -- "I²C" --> ESP
    PED -- "ADC" --> ESP
    LED --> ESP
    MOT <-- "CAN: enable, mode, current, position" --> ESP
    ESP -- "UART2 · 115200 8N1<br/>&lt;angle,torque,iact,speed,oil,brake,...&gt; @ 50 Hz" --> PC
    PC -- "&lt;V,L,R&gt; · &lt;CFG,...&gt; · &lt;T,deg&gt; · &lt;FCURVE,...&gt;" --> ESP
    PC -- "Xbox 360 pad" --> GAME
    GAME -- "rumble" --> PC
```

1. **Read the rim.** `xiaomi_motor.py` asks the motor for absolute position (command `0x0C`) and
   speed (`0x0D`), converts radians to degrees and applies `DIR_SIGN`.
2. **Close the loop.** Every iteration computes `err = TARGET_ANGLE − pos`, then
   `torque = K_SPRING·err − K_DAMPER·spd`, with a dead zone, EMA filter, friction compensation and
   a hard `MAX_CURRENT` clamp. The motor is commanded with `0x0B` (set current).
3. **Stream state.** At 50 Hz a single line is built — angle, torque, measured current, speed,
   pedal values, raw ADC, the live tuning values and the list of pressed buttons.
4. **Become a gamepad.** The host maps angle → left stick, pedals → triggers, buttons → XUSB
   buttons, and creates a virtual Xbox 360 pad.
5. **Feel the road.** When the game requests rumble, the host normalises the XInput values to
   `0.0–1.0` and sends `<V,left,right>`; the firmware adds a short current kick (or an offset),
   self-expiring after 200 ms so a crashed PC can never leave the wheel vibrating.

The interesting design decision is that **the ESP32 does only real-time work**. Calibration,
normalisation, curves and all UI live on the PC, because an ESP32-WROOM running MicroPython has
about **100 KB of free heap on a clean boot** — and this firmware's start-up path already accounts
for roughly 56 KB of it, with a single module compile peaking at up to 80 KB. See
[`docs/architecture.md`](docs/architecture.md#the-memory-budget) for the measured budget and the
rules that follow from it.

## The reference build

<p align="center">
  <img src="docs/images/build-motor.jpg"
       alt="Joint motor on a machined aluminium cradle with a hand-crimped loom into JST connectors"
       width="70%">
  <br>
  <sub>The motor side: machined aluminium cradle, brass standoffs carrying the button plate, and a
  hand-crimped loom into JST connectors. <em>Photo: the author, CC BY 4.0.</em></sub>
</p>

There is no belt, no gearbox and no separate driver between the rim and the motor — that is the
whole point of using a joint motor. The reference build consists of:

| Layer | What it is | Notes |
|---|---|---|
| Rim | 3D-printed grips on a CNC-cut button plate | Eight metal push-buttons, rotary encoders, paddles behind the rim |
| Buttons | 16 logical buttons | Scanned through a PCF8575 I²C expander, named in `pinconfig.pcf_dict` |
| Mount | Machined aluminium cradle | Holds the motor and bolts to the rig; brass standoffs carry the plate |
| Drive | Joint motor, direct | The motor shaft *is* the wheel axis |
| Loom | Hand-crimped, JST-terminated | Buttons, pedals and the USB-TTL link; a braided sleeve keeps it tidy |
| Pedals | Two analogue pedals | Visible below the wheel, wired to GPIO34/35 |

Because the rim is direct-driven, the motor feels every knock you give the wheel — read
[Safety](#safety) before letting anyone else drive it, and keep `MOTOR_CURRENT_LIMIT` at or above
`MAX_CURRENT`.

There is no published CAD yet. When the enclosure is finalised it will be added under the hardware
licence (see [`LICENSING.md`](LICENSING.md)).

## Hardware you need

| Part | Requirement | Notes |
|---|---|---|
| MCU board | **ESP32-WROOM-32** dev board | Do **not** use an ESP32-S3 guide: this project uses the WROOM's built-in TWAI CAN controller and a plain GPIO status LED |
| Motor | Xiaomi/CyberGear-class **CAN joint motor**, 24 V | Rated ~13 A / 32 N·m in the vendor manual; any motor speaking the same command set works |
| CAN transceiver | 3.3 V, e.g. SN65HVD230 / TJA1050 (with level care) | ESP32 has the CAN controller, *not* the physical layer |
| Power | 24 V supply for the motor (≥10 A), 5 V for the ESP32 | Power the ESP32 **first**, then the motor — see calibration notes |
| Buttons | 16 momentary switches | Wired to ground through a PCF8575 I²C expander |
| Pedals | 2 potentiometer/Hall pedals, **3.3 V** supply | Never 5 V: GPIO34/35 are 3.3 V-only inputs |
| USB-UART | Any 3.3 V USB-TTL adapter | Bridges ESP32 UART2 to the PC; keep the ESP32 USB port for the REPL |
| PC | Windows 10/11, Python 3.10+ | Force feedback needs the ViGEmBus driver |

Optional: 120 Ω terminators at **both** ends of the CAN bus (short bench wires often work without
them, then fail intermittently — fit them).

A machine-readable BOM and the wiring diagram live in [`hardware/`](hardware/README.md).

## Pin map

Everything is defined in one file — [`firmware/pinconfig.py`](firmware/pinconfig.py). Change a pin
there, upload that single file, done.

| GPIO | Function | Direction | Notes |
|---:|---|---|---|
| 15 | CAN TX | out | → transceiver TXD |
| 13 | CAN RX | in | ← transceiver RXD |
| 23 | I²C SCL | out | PCF8575, 400 kHz (drop to 100 kHz for long wires) |
| 22 | I²C SDA | bidir | If every button reads `1`, swap SCL/SDA — the single most common wiring error |
| 17 | UART2 TX | out | → USB-TTL **RX** |
| 16 | UART2 RX | in | ← USB-TTL **TX** |
| 34 | Throttle ADC | in | ADC1_CH6, input-only pin |
| 35 | Brake ADC | in | ADC1_CH7, input-only pin |
| 2 | Status LED | out | Onboard LED; flip `LED_ACTIVE_LOW` if it never lights |

Avoid GPIO 6–11 (SPI flash), 0/2/12/15 (strapping), and 4/14/25/26/27 (ADC2 — unusable once Wi-Fi
is on).

## Quick start

### 1. Flash MicroPython with CAN support

The firmware needs a MicroPython build that exposes CAN on ESP32. Recent official builds provide
`machine.CAN` (≥ 1.20); older 2022-era custom builds only have `esp32.CAN`. Both work — the imports
in `main.py` / `xiaomi_motor.py` try `machine.CAN` first, then fall back.

```bash
python -m pip install esptool
# download an ESP32 (not S3/C3) MicroPython .bin first, then:
esptool.py --chip esp32 --port COM5 erase_flash
esptool.py --chip esp32 --port COM5 --baud 460800 write_flash -z \
    0x1000  bootloader.bin \
    0x8000  partition-table.bin \
    0x10000 micropython.bin
```

> The three `0x…` offsets are the standard ESP32 layout. If you flash a single combined image with
> `--flash_mode dio --flash_freq 40m`, use the offsets printed by that release's instructions.

### 2. Upload the firmware

Only this directory matters; `pinconfig.py` is the file you will edit most.

```bash
cd firmware
python -m pip install mpremote
mpremote connect COM5 fs cp pinconfig.py :pinconfig.py
```

Repeat that `fs cp <file> :<file>` line for the other ten runtime files, or drag them onto the board
with Thonny's file panel (see below). `mpremote connect COM5 repl` gives you the REPL if you want to
watch the boot log.

The eleven runtime files are `pinconfig.py`, `main.py`, `xiaomi_motor.py`, `wheel_buttons.py`,
`pcf8575.py`, `uart_link.py`, `cfg_store.py`, `foot_pedal.py`, `status_led.py`,
`memcheck.py`, `uart_selftest.py`. The remaining scripts (`pedal_test.py`, `tools.py`) are
optional diagnostics/reference.

### 3. Wire it up

Follow [`hardware/README.md`](hardware/README.md) — the short version:

- CAN: ESP32 TX(15)/RX(13) → transceiver → `CAN_H`/`CAN_L` → motor, **120 Ω at both ends**,
  common ground, and set the motor's node ID to match `MOTOR_ID` (default `1`).
- Buttons: PCF8575 on SDA 22 / SCL 23, each switch between an expander pin and GND. The address is
  auto-scanned (`0x20`–`0x27`).
- Pedals: wiper → GPIO34/35, 3V3 and GND shared with the ESP32, 100 nF from wiper to GND if noisy.
- PC link: UART2 (17/16) → USB-TTL → PC. **Share ground**, and remember TX→RX crossing.

### 4. Install the host app

```powershell
# once, on Windows:
#   install the ViGEmBus driver (required for force feedback / virtual pad)
#   https://github.com/nefarius/ViGEmBus/releases

cd host
python -m pip install -r requirements.txt
python launcher.py            # or double-click run_gui.bat
```

The GUI opens in **serial-only mode** first: pick the port, press **🔌 连接串口** and you should see
telemetry (`angle / torque / current / speed / buttons`) ticking at 50 Hz. Only press
**▶ 启动 Gamepad** when you are ready to hand the wheel to a game — the serial port is exclusive, so
the two modes cannot run at the same time.

> The command-line mapper (`python gamepad_mapper.py`) does the same job without the GUI, and
> `python serial_monitor.py --scan` is the fastest way to prove which COM port is actually speaking.

### 5. First power-up and calibration

1. **Centre the rim by hand and let go.** On boot the firmware samples 20 readings (LED on) and
   stores them as the zero point. To skip this dance forever, paste the printed `zero=… rad` into
   `pinconfig.ZERO_RAD_MANUAL`.
2. **Power order:** 5 V to the ESP32 first, wait for the green LED / `[状态]` output, *then* apply
   24 V to the motor. Applying motor power first is the documented way to get "angle reads fine but
   there is no torque".
3. **Calibrate the pedals** (~30 s): GUI → **🎯 踏板标定** → feet off, *start capture* → press to
   the floor, *start capture* → *save*. The result is written into `host/btn_map.txt`; it is never
   sent to the ESP32 (normalisation happens on the PC).
4. **Start gentle:** `MAX_CURRENT = 3 A` and `USE_MODE = 1`. Raise `K_SPRING` and `MAX_CURRENT`
   together — see the [tuning cheat sheet](#tuning-cheat-sheet).

Full walkthroughs: [`docs/calibration.md`](docs/calibration.md) and
[`docs/tuning.md`](docs/tuning.md).

## Repository layout

```
Xiaomi-motor-FFB-steering-wheel/
├── firmware/                   ESP32 side (MicroPython) — upload these to the board
│   ├── pinconfig.py            ★ the only file you normally edit: pins, feel, buttons, pedals
│   ├── main.py                 boot sequence, zero capture, control loop, PC command dispatch
│   ├── xiaomi_motor.py         CAN driver: command codes, parameter table, error-bit decoding
│   ├── uart_link.py            frame builder/parser + FRAME_API version
│   ├── cfg_store.py            wheel_cfg.txt persistence (whitelisted keys)
│   ├── wheel_buttons.py        button debounce/scan → names
│   ├── pcf8575.py              I²C expander driver + address scan
│   ├── foot_pedal.py           dual ADC read (raw, no calibration)
│   ├── status_led.py           plain GPIO or WS2812 status LED
│   ├── memcheck.py             heap report (run when you see MemoryError)
│   ├── uart_selftest.py        UART2 loopback / transmit self-test
│   ├── pedal_test.py           raw ADC diagnostic
│   └── tools.py                extra MIT-mode CAN controller reference
├── host/                       Windows side — configuration GUI + gamepad mapper
│   ├── config_gui.py           ★ Tk GUI: spline, force curve, 26 sliders, telemetry, calibration
│   ├── gamepad_mapper.py       serial → Xbox 360 pad, rumble → <V,...>, hot reload
│   ├── serial_monitor.py       raw byte monitor for "why is there no data?"
│   ├── btn_map.txt             ★ the only config file on the PC side
│   ├── build_exe.py            PyInstaller packager (--bump / --clean)
│   ├── launcher.py             ASCII launcher shell (avoids the GBK .bat trap)
│   ├── run_gui.bat             double-click entry point
│   ├── requirements.txt        host dependencies
│   ├── force_curve.json        force curve (angle → current)
│   └── steering_profile.json   full profile snapshot
├── hardware/                   BOM + wiring diagram (CERN-OHL-W-2.0)
├── docs/                       protocol, tuning, calibration, troubleshooting, architecture
└── LICENSES/                   CERN-OHL-W-2.0 and CC BY 4.0 texts
```

## The serial protocol in 30 seconds

One line per message, `<…>\n`, 115200 8N1. Full specification in
[`docs/protocol.md`](docs/protocol.md).

**ESP32 → PC, 50 Hz, 11 comma-separated fields:**

```
<angle_deg,torque_A,measured_A,speed_dps,oil,brake,oil_raw,brake_raw,K_SPRING,MAX_CURRENT,['RY','LB']>
```

`oil`/`brake` are always `0.0` (the PC normalises), `oil_raw`/`brake_raw` are the raw 0–65535 ADC
values, and the two tuning values are echoed back so the GUI can verify a `<CFG,…>` actually landed.

**PC → ESP32:**

| Frame | Meaning |
|---|---|
| `<V,left,right>` | Rumble, both values `0.0–1.0`, self-expires after 200 ms |
| `<CFG,K_SPRING=0.02,MAX_CURRENT=4.0>` | Live tuning; applied *and* persisted to `wheel_cfg.txt` |
| `<T,12.5>` | Target angle in degrees (0 = self-centre) |
| `<FCURVE,0:0,15.4:1.38,32.5:2.72,120:4.05>` | Force curve, ≤12 ascending points; `<FCURVE,>` clears it |
| `<SERVICE>` | Reset motor errors → enable → force current mode → re-apply current limit → zero current |
| `<RESET>` | Delete `wheel_cfg.txt` so the next boot returns to `pinconfig.py` values |

The parser is defensive by design: it discards everything before the first `<`, caps a line at 256
bytes, and `uart_link.FRAME_API` refuses to run against a mismatched (older) firmware instead of
dying with a confusing `TypeError`.

## Tuning cheat sheet

Start from these and change one thing at a time. Values are for the reference build (motor directly
coupled to the rim).

| Parameter | Default | Range | What it does |
|---|---:|---|---|
| `MAX_CURRENT` | 3.0 A | 0.1–20 | Hard torque ceiling — your safety knob. Raise it together with `K_SPRING` |
| `K_SPRING` | 0.010 A/° | 0–0.30 | Stiffness. 10° off-centre ≈ 0.10 A. Trying 0.03/0.05/0.08 with 4/5/8 A is a good ladder |
| `K_DAMPER` | 0.0010 A/(°/s) | 0–0.02 | Damps oscillation. When you multiply spring by N, multiply damping by √N |
| `DEAD_ZONE_DEG` | 1.0° | 0–10 | No spring force near centre, kills the idle buzz. Damping still applies inside it |
| `K_INT` | 0.0 | 0–0.05 | Integral term for constant loads; keep off unless you need it |
| `EMA_ALPHA` | 0.5 | 0.05–1.0 | Current low-pass. Lower = smoother and mushier |
| `FRICTION_COMP` | 0.0 | 0–1 | Breakaway force; helps tiny errors move, can buzz at centre |
| `MAX_WHEEL_SPEED_DPS` | 600 | 0–3000 | Above this, extra counter-damping (protects the rim and your fingers) |
| `DIR_SIGN` | +1 | ±1 | Flip if the wheel pushes the same way you steer |
| `VIB_FORCE` | 1.2 A | — | `kick` mode rumble amplitude |
| `VIB_GAIN` / `VIB_MAX` | 1.5 / 2.0 A | — | `offset` mode (proportional rumble) |

Rule of thumb: **the wheel must return to centre without oscillating**. If it bounces, raise
`K_DAMPER` or lower `K_SPRING`. If it feels rubbery, raise `K_SPRING` and `MAX_CURRENT` and check
`EMA_ALPHA`. If it buzzes at centre, increase `DEAD_ZONE_DEG` or lower `FRICTION_COMP`.

## Packaging a standalone .exe

```powershell
cd host
python -m pip install pyinstaller
python build_exe.py --bump --clean
# -> host/dist/XiaomiWheelConfig_vX.Y.Z.exe  (single file, ~45 MB, no console)
```

Ship the exe together with `btn_map.txt` / `force_curve.json` (the packager copies them next to the
binary) and tell users to install ViGEmBus once.

## Troubleshooting

| Symptom | First thing to check |
|---|---|
| `MemoryError` on boot | Wrong/leftover files on the board. Check the `[内存]` lines; delete stray `pedal_*.py`; **Ctrl-D** (not Ctrl-C) to reset |
| `OSError: [Errno 116] ETIMEDOUT` | CAN: motor unpowered, `CAN_H`/`CAN_L` swapped, missing 120 Ω, wrong `MOTOR_ID` |
| All 16 buttons read `1` | SCL/SDA swapped (silent failure), no common ground, expander not on 3V3 |
| Brake pinned at 0 or 65535 | ADC channel ghost reading, or a cold joint on the signal wire (this was a real bug) |
| No data on the PC | `0 bytes` = wiring; text but no `<…>` = you connected to the REPL port; `<…>` arriving = the link is fine, look at the host app |
| Telemetry stuck at `-` | Port already open (Thonny, another script), or you never pressed *connect* |
| GUI shows boxes instead of Chinese | Missing CJK font — the GUI auto-selects one at start-up; install a Chinese font pack |
| `.bat` flashes and closes | Historic GBK/UTF-8 trap — use `run_gui.bat` (kept ASCII-only) |
| Wheel suddenly goes limp after hitting a lock | Motor protection (bus over-voltage / over-current from back-driving). Press `<SERVICE>` to reset, check the supply |

Full list with root-cause notes: [`docs/troubleshooting.md`](docs/troubleshooting.md).

## Limitations & roadmap

Honest list — these are known, not hypothetical:

- **One reference build.** No enclosure CAD, no PCB, no formal BOM beyond the table above. Your
  motor's gear ratio will need your own tuning.
- **Chinese-only UI.** All GUI labels and firmware logs are Chinese. An English string table is a
  well-scoped first contribution.
- **No closed-loop game force feedback yet.** Games today can only shake the wheel (`<V,…>`); the
  `<T,deg>` frame exists and is the hook for real per-game FFB, but no game-side implementation
  ships here.
- **ESP32 memory is at the ceiling** (~99.9 KB of ~100 KB used after boot). New firmware features
  must be paid for by moving logic to the PC, freezing modules into the build, or shipping
  `mpy-cross` `.mpy` files.
- **Force curve is not persisted on the ESP32** — the GUI re-sends it when it connects.
- **16 buttons → 14 XUSB buttons.** Two pairs have to share a mapping.
- **Windows only** on the host side (ViGEmBus). A Linux port would need `uinput`/`evdev` and is not
  started.

Roadmap: English UI, per-game FFB adapter (telemetry → `<T>`), CAN auto-detect of motor ID, and a
proper hardware package (STEP + wiring diagram) once the enclosure is final.

## Contributing

Issues and pull requests are welcome — especially:

- English localisation of `host/config_gui.py` and the firmware log strings
- Photos of your build (a gallery in the README would help everyone)
- Tuning presets for other motors (with the motor model and gear ratio)

Please read [`CONTRIBUTING.md`](CONTRIBUTING.md) first, and keep the memory budget in
[`docs/architecture.md`](docs/architecture.md#the-memory-budget) in mind for firmware changes.
Security issues: [`SECURITY.md`](SECURITY.md).

## Licensing

This repository is **tri-licensed** so that each kind of work gets an appropriate licence — see
[`LICENSING.md`](LICENSING.md) for the full explanation and the compliance obligations of each:

| Path | Content | Licence |
|---|---|---|
| `firmware/`, `host/` | Source code | **MIT** — [`LICENSE`](LICENSE) |
| `hardware/` | Wiring diagram, BOM, mechanical design files | **CERN-OHL-W-2.0** — [`LICENSES/CERN-OHL-W-2.0.txt`](LICENSES/CERN-OHL-W-2.0.txt) |
| `docs/`, `README*`, `docs/images/` | Documentation and original artwork | **CC BY 4.0** — [`LICENSES/CC-BY-4.0.txt`](LICENSES/CC-BY-4.0.txt) |

Third-party dependencies keep their own licences; see
[`THIRD_PARTY_NOTICES.md`](THIRD_PARTY_NOTICES.md). In short: MIT for the code you embed, CERN-OHL-W
if you build or sell hardware (derivative designs must be shared under the same licence), CC BY if
you reuse the docs or images with attribution.

## Credits & third-party work

- **MicroPython** (MIT) — the runtime, plus the ESP32 port's CAN support (`machine.CAN` /
  `esp32.CAN`).
- **vgamepad** (MIT) and **ViGEmBus** (BSD-3-Clause, Nefarius) — the virtual Xbox 360 pad that makes
  games see a normal controller.
- **pyserial** (BSD-3), **numpy** (BSD-3), **matplotlib** (PSF-style), **keyboard** (MIT).
- The **motor's CAN protocol** follows the vendor's CyberGear/MIT-mode documentation. The vendor PDF
  is *not* redistributed here (it is not ours to relicense); the command codes this firmware uses are
  documented from scratch in [`docs/protocol.md`](docs/protocol.md).
- The project icon and README banner are original artwork drawn by `_build/make_assets.py` in the
  maintenance repository, released under MIT (see [`docs/images/`](docs/images)).
- Thanks to the sim-racing DIY community whose public FFB projects made the control loop approachable.

## Safety

⚠️ **A joint motor with 30 N·m of torque can break fingers, and 24 V at 13 A will happily weld a
spanner to a terminal.**

- Start with `MAX_CURRENT = 3 A`, `USE_MODE = 1`, and the rim **disconnected** from any game until
  the self-centring behaviour is predictable.
- Never put your hand through the rim while the motor is powered; use a clamp or a test stand.
- Keep `MOTOR_CURRENT_LIMIT` (motor parameter 20, default 10 A) ≥ `MAX_CURRENT`; it is the second
  line of defence when you back-drive the rim into a lock.
- Prefer a fused 24 V supply and a physical emergency stop/switch on the motor power line.
- This is a hobby project without certification. Build, power and use it at your own risk.

---

<p align="center">
  <a href="README.zh-CN.md">简体中文 README</a> ·
  <a href="docs/protocol.md">Protocol</a> ·
  <a href="docs/troubleshooting.md">Troubleshooting</a> ·
  <a href="CONTRIBUTING.md">Contributing</a>
</p>
