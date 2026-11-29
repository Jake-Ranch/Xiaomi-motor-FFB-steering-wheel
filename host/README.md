# `host/` — Windows side

The PC application: a Tk configuration GUI and a serial → Xbox 360 gamepad mapper.

```powershell
python -m pip install -r requirements.txt      # vgamepad, pyserial, keyboard, matplotlib, numpy
# install ViGEmBus once for force feedback: https://github.com/nefarius/ViGEmBus/releases
python launcher.py                              # or double-click run_gui.bat
```

| File | Role |
|---|---|
| `config_gui.py` | **Main app.** Spline + force-curve canvases, 26 sliders, telemetry, pedal wizard, packaging helpers |
| `gamepad_mapper.py` | Serial → Xbox 360 pad, rumble → `<V,…>`, hot-reloaded config. Also runnable standalone |
| `serial_monitor.py` | Raw byte monitor — the fastest way to find out whether the board is talking |
| `btn_map.txt` | **The only config file.** Serial, steering, pedals, button map, motor parameters |
| `build_exe.py` | PyInstaller packager (`--bump`, `--clean`); regenerates the `.spec` each run |
| `launcher.py` | ASCII trampoline so `run_gui.bat` can reach a UTF-8 path |
| `run_gui.bat` | Double-click entry point (ASCII only, by design) |
| `requirements.txt` | Runtime dependencies |
| `force_curve.json` | Angle → current curve, editable in the GUI |
| `steering_profile.json` | Full profile snapshot (load/save from the GUI) |
| `VERSION` | Semantic version, bumped by `build_exe.py --bump` |
| `assets/` | Original icon (`.ico` + `.png`) used by the window and the exe |

Read [`../docs/host-software.md`](../docs/host-software.md) for the GUI tour, the complete
`btn_map.txt` reference, the CLI options and the Windows encoding traps (UTF-8 BOM, ASCII-only
`.bat`, forced UTF-8 console output).

Two things that surprise people:

- **The serial port is exclusive.** Do not run the GUI's gamepad mode, `gamepad_mapper.py` and Thonny
  at the same time.
- **`*.spec` files are generated, not committed.** `build_exe.py` writes one with paths from your own
  machine; keeping them out of git avoids leaking absolute paths.
