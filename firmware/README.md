# `firmware/` — ESP32 side

MicroPython sources that run on the ESP32-WROOM. Upload them to the board; nothing here runs on the
PC.

| File | Needed? | Role |
|---|---|---|
| `pinconfig.py` | ✅ | **The only file you normally edit** — pins, feel defaults, button names, pedal pins, LED |
| `main.py` | ✅ | Boot sequence, zero capture, torque loop, PC command dispatch |
| `xiaomi_motor.py` | ✅ | CAN driver: command codes, parameter table, error decoding |
| `wheel_buttons.py` | ✅ | Debounce and name resolution for 16 buttons |
| `pcf8575.py` | ✅ | I²C expander driver and address scan |
| `uart_link.py` | ✅ | Telemetry frames, command parsing, `FRAME_API` |
| `cfg_store.py` | ✅ | `wheel_cfg.txt` persistence |
| `foot_pedal.py` | ✅ | Raw ADC reads for two pedals |
| `status_led.py` | ✅ | Status LED (plain GPIO or WS2812) |
| `memcheck.py` | ✅ diagnostic | Heap report — **run** it, do not import it |
| `uart_selftest.py` | ✅ diagnostic | UART2 loopback/transmit self-test |
| `pedal_test.py` | optional | Prints raw ADC values only |
| `tools.py` | optional | Broader MIT-mode CAN controller reference |

```bash
python -m pip install mpremote
mpremote connect COM5 fs cp pinconfig.py :pinconfig.py     # repeat per file
mpremote connect COM5 reset                                # soft reset (Ctrl-D)
```

Then read [`../docs/firmware.md`](../docs/firmware.md) for the boot sequence, every `pinconfig.py`
key, the diagnostics and the **memory budget** — this board has ~100 KB of heap and the start-up path
already uses most of it. Do not add a file to the import path casually.

`wheel_cfg.txt` is written on the board at runtime (tuning values persisted by `<CFG,…>`). It is
ignored by git and must never be committed.
