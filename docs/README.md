# Documentation

Start with the [root README](../README.md) for the overview and quick start; these pages go deeper.

| Document | Read it when you want to… |
|---|---|
| [architecture.md](architecture.md) | understand the split between ESP32 and PC, the memory budget, or why the code is shaped this way |
| [hardware.md](../hardware/README.md) | order parts, wire the motor/buttons/pedals, or check the power-up order |
| [firmware.md](firmware.md) | flash MicroPython, upload files, understand the boot sequence, or look up a `pinconfig.py` key |
| [host-software.md](host-software.md) | install the Windows app, learn the GUI, or look up a `btn_map.txt` key |
| [protocol.md](protocol.md) | implement your own host, extend the frame format, or understand the CAN command set |
| [calibration.md](calibration.md) | zero the wheel, calibrate pedals, or build a force curve |
| [tuning.md](tuning.md) | make the rim feel right, or diagnose an oscillation |
| [troubleshooting.md](troubleshooting.md) | something does not work |

## Suggested reading order for a new build

1. [`../hardware/README.md`](../hardware/README.md) — buy and wire.
2. [`firmware.md`](firmware.md) — flash and boot, watch the log.
3. [`calibration.md`](calibration.md) — zero and pedals.
4. [`host-software.md`](host-software.md) — GUI tour, gamepad mode.
5. [`tuning.md`](tuning.md) — make it feel good.
6. [`architecture.md`](architecture.md) — only if you plan to change the code.

## Conventions used in these docs

- Parameter names in `code font` are the literal keys you type — `K_SPRING`, `PEDAL_OIL_MIN_RAW`.
- GUI buttons are shown as **🎯 踏板标定** (icon + Chinese label as it appears on screen).
- "Board" always means the ESP32-WROOM; "host" or "PC" always means the Windows application.
- Pin numbers are ESP32 GPIO numbers, not physical pin positions on the header.

## Licence

Documentation and the images in `docs/images/` are **CC BY 4.0**
([`../LICENSES/CC-BY-4.0.txt`](../LICENSES/CC-BY-4.0.txt)). Reuse with attribution.
