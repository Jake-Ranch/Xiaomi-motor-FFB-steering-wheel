# Hardware

> **Licence:** everything in this directory — the bill of materials, the wiring diagram and any
> mechanical files added later — is released under **CERN-OHL-W-2.0**
> ([`../LICENSES/CERN-OHL-W-2.0.txt`](../LICENSES/CERN-OHL-W-2.0.txt)). In plain words: build it,
> sell it, change it — but if you distribute a modified hardware design, publish that design under
> the same licence. Source code is separate and MIT-licensed.

![Wiring diagram](wiring.png)

## Bill of materials

| # | Part | Spec | Notes |
|---:|---|---|---|
| 1 | ESP32-WROOM-32 dev board | 30-pin or 38-pin, 3.3 V logic | **Not** an S3/C3: this design needs the classic WROOM pinout and its TWAI controller |
| 2 | CAN transceiver module | 3.3 V, SN65HVD230 / TJA1050-style | Must be 3.3 V logic. 5 V-only transceivers need level shifting |
| 3 | Joint motor | Xiaomi/CyberGear-class, 24 V, CAN, node ID 1–15 | Vendor data: ~13 A, ~32 N·m, up to 220 rpm, reduction ratio varies by variant |
| 4 | Motor supply | 24 V, ≥10 A, fused | Bench supply or a proper PSU with current limiting |
| 5 | Logic supply | 5 V / USB for the ESP32 | Power this **before** the motor |
| 6 | PCF8575 I²C expander | 16 I/O, address 0x20–0x27 | Buttons are wired to GND, active low |
| 7 | Push buttons | 16× momentary | Names are defined in `firmware/pinconfig.py` (`pcf_dict`) |
| 8 | Pedals | 2× potentiometer or Hall, 3.3 V | Throttle → GPIO34, brake → GPIO35. **Never 5 V** |
| 9 | USB-UART adapter | 3.3 V logic, e.g. CP2102/CH340 | Bridges ESP32 UART2 to the PC |
| 10 | Terminations | 2× 120 Ω resistors | One at each physical end of the CAN bus |
| 11 | Passives | 2× 100 nF (pedal filtering), 2× 4.7 kΩ (I²C pull-ups if the expander board lacks them) | Optional but recommended |

## Connections

### Motor (CAN)

| ESP32 | Transceiver | Motor |
|---|---|---|
| GPIO15 (`CAN_TX`) | TXD | — |
| GPIO13 (`CAN_RX`) | RXD | — |
| 3V3 | VCC (3.3 V type) | — |
| GND | GND | GND |
| — | CAN_H | CAN_H |
| — | CAN_L | CAN_L |

- **120 Ω across CAN_H/CAN_L at both ends.** Short bench wires often work without it and then fail
  intermittently at temperature or length changes; fit the resistors.
- Common ground between ESP32, transceiver and the motor's supply reference.
- Set the motor's node ID with the vendor tool if it is not `1`, then set `MOTOR_ID` to match.

### Buttons (I²C)

| ESP32 | PCF8575 |
|---|---|
| GPIO22 | SDA |
| GPIO23 | SCL |
| 3V3 | VCC |
| GND | GND |

Each switch connects one expander I/O to **GND** (the expander's pull-ups make idle = 1). If all 16
buttons read `1`, swap SDA/SCL first — it fails silently and is by far the most common mistake.
Expander address is auto-scanned `0x20–0x27`.

### Pedals (ADC)

| Pedal | ESP32 |
|---|---|
| VCC | 3V3 |
| GND | GND |
| wiper | GPIO34 (throttle) / GPIO35 (brake) |

GPIO34/35 are input-only and 3.3 V maximum. Fit a 100 nF capacitor from wiper to GND if the reading
jitters; keep pedal wiring away from motor phase cables.

### PC link (UART2)

| ESP32 | USB-UART |
|---|---|
| GPIO17 (`UART2_TX`) | RXD |
| GPIO16 (`UART2_RX`) | TXD |
| GND | GND |

Leave the ESP32's own USB socket connected to the PC as well if you want REPL logs — that port is
independent of UART2.

## Power-up order

1. **ESP32 first** (5 V / USB). Wait until the firmware prints its boot log / the status LED shows
   the ready pattern.
2. **Then** the 24 V motor supply.

Doing it the other way around gives the classic symptom *"the angle reads fine but the motor
produces no torque"*: the firmware enabled and configured the motor before it was actually powered
and the configuration never took.

## Safety

- Fuse the 24 V line and put a physical switch or e-stop in it.
- Keep `MOTOR_CURRENT_LIMIT` (motor parameter 20) ≥ `MAX_CURRENT`.
- Never reach through the rim while the motor is energised; test on a stand.
- Back-driving into a mechanical lock regenerates into the supply and can trip bus over-voltage —
  that is a design limitation of a directly-driven rim, not a bug. See
  [`../docs/troubleshooting.md`](../docs/troubleshooting.md).

## Missing / future hardware files

There is no enclosure CAD or PCB in this repository yet — the reference build is a 3D-printed rim
and off-the-shelf modules. When an enclosure is finalised, STEP and source files will be added here
under the same CERN-OHL-W-2.0 terms.
